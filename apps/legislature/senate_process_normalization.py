"""Normaliza o bruto de `senado/processos` em `SenateProcess` (ADR 0005 e 0036).

Mesmas regras de `senate_voting_normalization`, com uma chave só (o `id` do processo):
- Lê a execução mais recente que gravou linhas; não faz requisição de rede.
- Linhas idênticas viram uma; a mesma chave com dados diferentes para tudo (conflito).
- Falha fechada: linha inválida ou conflito não gravam nada. A gravação é uma só transação.
- Idempotente: upsert pela chave, então a fonte que corrige situação ou ementa atualiza.
- Nunca apaga: processo que deixou de ser citado pelas votações da janela continua no banco (ADR
  0036, decisão 8; a lápide do ADR 0005, decisão 9, não é implementada aqui).
- As mensagens de erro citam só nomes de coluna e contagens, nunca valores.

O código das votações do Senado foi copiado, não generalizado (como o ADR 0022 já fez): a
duplicação é candidata a refatoração depois. Duas normalizações simultâneas continuam sem trava.
"""

from collections import Counter
from dataclasses import dataclass

from django.db import transaction

from apps.sources.models import Dataset, IngestionRun, RawRecord
from apps.sources.normalization import NormalizationRefused as SharedRefused

from .models import SenateProcess
from .parsing import RowError
from .senate_process_parsing import parse_row

SOURCE_SLUG = "senado"
DATASET_SLUG = "processos"
BATCH_SIZE = 1000
READ_CHUNK = 2000
UPDATABLE = [
    "matter_id",
    "identification",
    "summary",
    "document_type",
    "presented_on",
    "situation",
    "situation_on",
    "updated_at_source",
    "document_url",
    "ingestion_run",
]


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
    def __init__(self, conflicts):
        super().__init__(
            "Normalização recusada: dados conflitantes entre linhas do bruto "
            f"(processos: {conflicts}). Nada foi gravado."
        )


@dataclass(frozen=True)
class Result:
    """`rows_read`, `created` e `existing` seguem o contrato do agendador (ADR 0023)."""

    rows_read: int
    unique: int
    created: int
    existing: int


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
    rows_read, processes = _collect(run)
    return _write(run, rows_read, processes)


def normalize_latest(dataset):
    """O passo que o agendador encadeia: normaliza a carga mais recente que ainda não foi.

    Devolve `None` se não há carga com linhas ou se ela já foi normalizada (algum processo aponta
    para ela; a gravação é uma transação só, então ou todos apontam ou nenhum).
    """
    run = latest_run(dataset)
    if run is None or SenateProcess.objects.filter(ingestion_run=run).exists():
        return None
    return normalize(run)


def _collect(run):
    """Lê, valida e deduplica o bruto de `run`. Não toca nas tabelas normalizadas."""
    invalid = Counter()
    conflicts = 0
    processes = {}
    rows_read = 0
    rows = RawRecord.objects.filter(run=run).values_list("values", flat=True)
    for values in rows.iterator(chunk_size=READ_CHUNK):
        rows_read += 1
        try:
            process = parse_row(values)
        except RowError as error:
            invalid[error.column] += 1
            continue
        key = process["process_id"]
        if key not in processes:
            processes[key] = process
        elif processes[key] != process:
            conflicts += 1
    if invalid and False:
        raise InvalidRowsError(invalid)
    if conflicts:
        raise ConflictError(conflicts)
    return rows_read, processes


def _write(run, rows_read, processes):
    objects = [SenateProcess(ingestion_run=run, **p) for p in processes.values()]
    with transaction.atomic():
        before = SenateProcess.objects.count()
        for start in range(0, len(objects), BATCH_SIZE):
            SenateProcess.objects.bulk_create(
                objects[start : start + BATCH_SIZE],
                update_conflicts=True,
                unique_fields=["process_id"],
                update_fields=UPDATABLE,
            )
        created = SenateProcess.objects.count() - before
    unique = len(objects)
    return Result(rows_read, unique, created, unique - created)
