"""Normaliza `camara/deputados-identidade` nos campos internos de `Deputy` (ADR 0047).

Regras (fatia 1b do ADR 0047):
- Lê a carga íntegra mais recente (bem-sucedida, inclusive vazia/só-cabeçalho); não faz requisição
  de rede.
- Linhas idênticas viram uma; o mesmo `camara_id` com dados diferentes é conflito: falha fechada.
- Falha fechada: linha inválida ou conflito não gravam nada. A gravação é uma só transação.
- Idempotente e reaplicada a cada coleta bem-sucedida do conjunto: não pula a carga já normalizada,
  então o deputado que chegou ao `Deputy` depois da carga recebe os campos na coleta seguinte, sem
  esperar o CSV mudar (como em `elections/votes_normalization.py`).
- Chave preenchida que some de uma carga íntegra é retirada pela fonte: campos internos limpos,
  ligações parlamentar × pessoa dos `Deputy` do id apagadas, bruto apagado e lápide (ADR 0005,
  decisão 9; `deputy_identity_retirement.py`), com disjuntor.
- Só toca em `civil_name`, `birth_date` e `birth_state` de `Deputy` (e, na retirada, apaga as
  `ParliamentarianPersonLink` dos deputados retirados via `deputy_identity_retirement.erase`);
  não cria `Deputy` nem mexe em `name`, `party_acronym`, `state`, `ingestion_run`, `in_office`
  ou `left_list_at`.
- O arquivo cobre todas as legislaturas (7.891 linhas) e `Deputy` só tem quem passou pela lista em
  exercício: id sem deputado é ignorado e contado em `unmatched` (não é recusa).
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

from . import deputy_identity_retirement as retirement
from .deputy_identity_parsing import RowError, parse_row
from .deputy_identity_retirement import RetirementsHeld  # noqa: F401  (reexportada)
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


class StaleRunError(NormalizationRefused):
    def __init__(self):
        super().__init__(
            "Normalização recusada: a carga já não é a mais recente do conjunto. Nada foi gravado."
        )


@dataclass(frozen=True)
class Result:
    """`rows_read`, `created` e `existing` seguem o contrato do agendador (ADR 0023).

    `unique` são os ids de deputado distintos no CSV; `existing` são esses ids com pelo menos um
    `Deputy` no banco; `updated` são linhas de `Deputy` cujo conteúdo mudou nesta chamada;
    `unmatched` são ids do CSV sem `Deputy` (`unique - existing`); `retired` são chaves retiradas
    pela fonte (campos limpos e lápide).
    """

    rows_read: int
    unique: int
    created: int
    existing: int
    updated: int
    unmatched: int
    retired: int = 0


def find_dataset():
    return Dataset.objects.filter(source__slug=SOURCE_SLUG, slug=DATASET_SLUG).first()


def latest_run(dataset):
    """A execução que o comando deve normalizar (uma carga íntegra, mesmo vazia).

    - A mais recente bem-sucedida com linhas é a carga íntegra mais nova.
    - Se a mais recente bem-sucedida tem 0 linhas e o SHA é igual ao da última carga com linhas,
      foi o pulo de "arquivo igual": devolve a última com linhas (reaplicação idempotente).
    - Se o SHA é diferente (ou não há carga com linhas), é um arquivo íntegro novo e vazio (só
      cabeçalho): devolve essa execução, para a retirada de tudo valer (com disjuntor).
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


def normalize(run, accept_retirements=False):
    """Normaliza `run`; `accept_retirements` só o comando manual passa (o agendador nunca)."""
    rows_read, identities = _collect(run)
    return _apply(run, rows_read, identities, accept_retirements)


def normalize_latest(dataset):
    """O passo que o agendador encadeia depois de cada coleta bem-sucedida do conjunto.

    Devolve `None` sem carga bem-sucedida. Não pula a carga já normalizada (idempotente), então um
    `Deputy` criado depois da carga recebe os campos na coleta seguinte; e uma carga íntegra vazia
    retira tudo o que estava preenchido, com o disjuntor (nunca aceita retiradas acima do limite).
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


def _apply(run, rows_read, identities, accept_retirements):
    present = {retirement.make_key(camara_id) for camara_id in identities}
    with transaction.atomic():
        # Serializa normalizações do mesmo conjunto e recusa a carga que já não é a mais recente
        # (senão uma normalização manual antiga sobrescreveria a nova e reativaria lápide).
        Dataset.objects.select_for_update().get(pk=run.dataset_id)
        current = latest_run(run.dataset)
        if current is None or current.pk != run.pk:
            raise StaleRunError()
        # Antes de gravar qualquer coisa: se o disjuntor levantar, nada foi mexido.
        missing = retirement.plan(run.dataset, present, accept_retirements)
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
        retired = retirement.apply(run, missing, present)
    unique = len(identities)
    return Result(
        rows_read=rows_read,
        unique=unique,
        created=0,
        existing=len(matched),
        updated=len(changed),
        unmatched=unique - len(matched),
        retired=retired,
    )
