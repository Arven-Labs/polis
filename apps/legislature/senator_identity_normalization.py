"""Normaliza `senado/senadores-identidade` nos campos internos de `Senator` (ADR 0047).

Regras (fatia 1c do ADR 0047):
- Lê a carga íntegra mais recente (bem-sucedida com linhas; o pulo de "arquivo igual" reaproveita a
  última carga com linhas do mesmo SHA); não faz requisição de rede.
- Linhas idênticas viram uma; o mesmo `CodigoParlamentar` com dados diferentes é conflito: falha
  fechada.
- Falha fechada: linha inválida ou conflito não gravam nada. A gravação é uma só transação.
- Idempotente e reaplicada a cada coleta bem-sucedida do conjunto: não pula a carga já normalizada,
  então o senador que chegou ao `Senator` depois da carga recebe os campos na chamada seguinte (como
  em `deputy_identity_normalization.py`).
- Só toca em `civil_name`, `birth_date` e `birth_state`; não cria nem apaga `Senator` e não mexe
  em `name`, `party_acronym`, `state`, `ingestion_run`, `in_office` ou `left_list_at`.
- Não há retirada/lápide no Senado (decisão do dono em 2026-12-24): o detalhe só cobre os códigos
  da lista em exercício, e sumir dela é sair do exercício, não retirada pela fonte (ADR
  0022/0026/0027). Senador ausente numa carga seguinte mantém os campos que já tinha.
- Código sem `Senator` é ignorado e contado em `unmatched` (não é recusa).
- As mensagens de erro citam só nomes de coluna e contagens, nunca valores.

Atenção: normalizações simultâneas do mesmo conjunto são serializadas pelo lock da linha do
`Dataset`; a que recebe uma carga que já não é a mais recente é recusada. Duas da mesma carga são
idempotentes.
"""

from collections import Counter
from dataclasses import dataclass

from django.db import transaction

from apps.sources.models import Dataset, IngestionRun, RawRecord
from apps.sources.normalization import NormalizationRefused as SharedRefused

from .models import Senator
from .senator_identity_parsing import RowError, parse_row

SOURCE_SLUG = "senado"
DATASET_SLUG = "senadores-identidade"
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
            f"(senadores-identidade: {count}). Nada foi gravado."
        )


class StaleRunError(NormalizationRefused):
    def __init__(self):
        super().__init__(
            "Normalização recusada: a carga já não é a mais recente do conjunto. Nada foi gravado."
        )


@dataclass(frozen=True)
class Result:
    """`rows_read`, `created` e `existing` seguem o contrato do agendador (ADR 0023).

    `unique` são os códigos distintos no bruto; `existing` são esses códigos com um `Senator` no
    banco; `updated` são linhas de `Senator` cujo conteúdo mudou nesta chamada; `unmatched` são
    códigos do bruto sem `Senator`.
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
    """A execução que o comando deve normalizar (uma carga íntegra).

    - A mais recente bem-sucedida com linhas é a carga íntegra mais nova.
    - Se a mais recente bem-sucedida tem 0 linhas e o SHA é igual ao da última carga com linhas,
      foi o pulo de "arquivo igual": devolve a última com linhas (reaplicação idempotente).
    - Sem nenhuma execução bem-sucedida, devolve `None`. Execução com falha nunca é escolhida.
    """
    succeeded = IngestionRun.objects.filter(dataset=dataset, state=IngestionRun.State.SUCCEEDED)
    latest = succeeded.order_by("-started_at", "-pk").first()
    if latest is None:
        return None
    if latest.rows_loaded > 0:
        return latest
    prior = succeeded.filter(rows_loaded__gt=0).order_by("-started_at", "-pk").first()
    if prior is not None and prior.sha256_original == latest.sha256_original:
        return prior
    return latest


def normalize(run):
    rows_read, identities = _collect(run)
    return _apply(run, rows_read, identities)


def normalize_latest(dataset):
    """O passo que o agendador encadeia depois de cada coleta bem-sucedida do conjunto.

    Devolve `None` sem carga bem-sucedida. Não pula a carga já normalizada (idempotente), então um
    `Senator` criado depois da carga recebe os campos na coleta seguinte.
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
        senate_id = row.pop("senate_id")
        if senate_id not in identities:
            identities[senate_id] = row
        elif identities[senate_id] != row:
            conflicts += 1
    if invalid:
        raise InvalidRowsError(invalid)
    if conflicts:
        raise ConflictError(conflicts)
    return rows_read, identities


def _apply(run, rows_read, identities):
    with transaction.atomic():
        # Serializa normalizações do mesmo conjunto e recusa a carga que já não é a mais recente.
        Dataset.objects.select_for_update().get(pk=run.dataset_id)
        current = latest_run(run.dataset)
        if current is None or current.pk != run.pk:
            raise StaleRunError()
        senators = list(
            Senator.objects.filter(senate_id__in=list(identities)).only(
                "id", "senate_id", *IDENTITY_FIELDS
            )
        )
        changed = []
        matched = set()
        for senator in senators:
            row = identities[senator.senate_id]
            matched.add(senator.senate_id)
            if any(getattr(senator, field) != row[field] for field in IDENTITY_FIELDS):
                for field in IDENTITY_FIELDS:
                    setattr(senator, field, row[field])
                changed.append(senator)
        if changed:
            Senator.objects.bulk_update(changed, IDENTITY_FIELDS, batch_size=BATCH_SIZE)
    unique = len(identities)
    return Result(
        rows_read=rows_read,
        unique=unique,
        created=0,
        existing=len(matched),
        updated=len(changed),
        unmatched=unique - len(matched),
    )
