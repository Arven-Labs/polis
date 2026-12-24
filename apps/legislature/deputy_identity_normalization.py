"""Normaliza `camara/deputados-identidade` nos campos internos de `Deputy` (ADR 0047).

Regras (fatia 1b do ADR 0047):
- Lê a execução mais recente que gravou linhas; não faz requisição de rede.
- Linhas idênticas viram uma; o mesmo `camara_id` com dados diferentes é conflito: falha fechada.
- Falha fechada: linha inválida ou conflito não gravam nada. A gravação é uma só transação.
- Idempotente e reaplicada a cada coleta bem-sucedida do conjunto: não pula a carga já normalizada,
  então o deputado que chegou ao `Deputy` depois da carga recebe os campos na coleta seguinte, sem
  esperar o CSV mudar (como em `elections/votes_normalization.py`).
- Só toca em `civil_name`, `birth_date` e `birth_state`; não cria `Deputy` nem mexe em `name`,
  `party_acronym`, `state`, `ingestion_run`, `in_office` ou `left_list_at`.
- O arquivo cobre todas as legislaturas (7.891 linhas) e `Deputy` só tem quem passou pela lista em
  exercício: id sem deputado é ignorado e contado em `unmatched` (não é recusa).
- As mensagens de erro citam só nomes de coluna e contagens, nunca valores.

Atenção: duas normalizações simultâneas não são barradas (falta o agendador); o resultado seria o
mesmo conjunto de valores, mas a contagem de "atualizados" poderia sair errada.
"""

from collections import Counter
from dataclasses import dataclass

from django.db import transaction

from apps.sources.models import Dataset, IngestionRun, RawRecord
from apps.sources.normalization import NormalizationRefused as SharedRefused

from .deputy_identity_parsing import RowError, parse_row
from .models import Deputy

SOURCE_SLUG = "camara"
DATASET_SLUG = "deputados-identidade"
BATCH_SIZE = 1000
READ_CHUNK = 2000
IDENTITY_FIELDS = ["civil_name", "birth_date", "birth_state"]


class NormalizationRefused(SharedRefused):
    """A normalização parou antes de gravar. A mensagem é segura: sem valores de linha."""


class InvalidRowsError(NormalizationRefused):
    def __init__(self, invalid):
        columns = ", ".join(f"{column} ({n})" for column, n in sorted(invalid.items()))
        super().__init__(
            f"Normalização recusada: linhas inválidas: {sum(invalid.values())}; "
            f"colunas: {columns}. Nada foi gravado."
        )


class ConflictError(NormalizationRefused):
    def __init__(self, count):
        super().__init__(
            "Normalização recusada: dados conflitantes entre linhas do bruto "
            f"(deputados-identidade: {count}). Nada foi gravado."
        )


@dataclass(frozen=True)
class Result:
    """`rows_read`, `created` e `existing` seguem o contrato do agendador (ADR 0023).

    `unique` são os ids de deputado distintos no CSV; `existing` são esses ids com pelo menos um
    `Deputy` no banco; `updated` são linhas de `Deputy` cujo conteúdo mudou nesta chamada;
    `unmatched` são ids do CSV sem `Deputy` (`unique - existing`).
    """

    rows_read: int
    unique: int
    created: int
    existing: int
    updated: int
    unmatched: int


def find_dataset():
    return Dataset.objects.filter(source__slug=SOURCE_SLUG, slug=DATASET_SLUG).first()


def latest_run(dataset):
    """Execução bem-sucedida mais recente que gravou linhas (arquivo igual grava 0)."""
    return (
        IngestionRun.objects.filter(
            dataset=dataset, state=IngestionRun.State.SUCCEEDED, rows_loaded__gt=0
        )
        .order_by("-started_at", "-pk")
        .first()
    )


def normalize(run):
    rows_read, identities = _collect(run)
    return _apply(rows_read, identities)


def normalize_latest(dataset):
    """O passo que o agendador encadeia depois de cada coleta bem-sucedida do conjunto.

    Devolve `None` sem carga com linhas. Não pula a carga já normalizada: a aplicação é idempotente
    e assim um `Deputy` criado depois da carga recebe os campos na coleta seguinte, sem esperar o
    CSV mudar.
    """
    run = latest_run(dataset)
    if run is None:
        return None
    return normalize(run)


def _collect(run):
    invalid = Counter()
    conflicts = 0
    identities = {}
    rows_read = 0
    rows = RawRecord.objects.filter(run=run).values_list("values", flat=True)
    for values in rows.iterator(chunk_size=READ_CHUNK):
        rows_read += 1
        try:
            row = parse_row(values)
        except RowError as error:
            invalid[error.column] += 1
            continue
        camara_id = row.pop("camara_id")
        if camara_id not in identities:
            identities[camara_id] = row
        elif identities[camara_id] != row:
            conflicts += 1
    if invalid:
        raise InvalidRowsError(invalid)
    if conflicts:
        raise ConflictError(conflicts)
    return rows_read, identities


def _apply(rows_read, identities):
    with transaction.atomic():
        deputies = list(
            Deputy.objects.filter(camara_id__in=list(identities)).only(
                "id", "camara_id", *IDENTITY_FIELDS
            )
        )
        changed = []
        matched = set()
        for deputy in deputies:
            row = identities[deputy.camara_id]
            matched.add(deputy.camara_id)
            if any(getattr(deputy, field) != row[field] for field in IDENTITY_FIELDS):
                for field in IDENTITY_FIELDS:
                    setattr(deputy, field, row[field])
                changed.append(deputy)
        if changed:
            Deputy.objects.bulk_update(changed, IDENTITY_FIELDS, batch_size=BATCH_SIZE)
    unique = len(identities)
    return Result(
        rows_read=rows_read,
        unique=unique,
        created=0,
        existing=len(matched),
        updated=len(changed),
        unmatched=unique - len(matched),
    )
