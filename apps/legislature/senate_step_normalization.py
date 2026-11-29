"""Normaliza o bruto de `senado/informes` em `SenateProcessStep` (ADR 0005 e 0037).

Mesmas regras de `senate_process_normalization`, com a chave (`process_id`, `step_id`):
- Lê a execução mais recente que gravou linhas; não faz requisição de rede.
- Linhas idênticas viram uma; a mesma chave com dados diferentes para tudo (conflito, ADR 0037,
  decisão 8). A recusa vale só dentro da carga, nunca contra o que já está no banco.
- Falha fechada: linha inválida ou conflito não gravam nada. A gravação é uma só transação.
- Idempotente: upsert pela chave, então a fonte que corrige uma sigla atualiza a linha.
- Nunca apaga: informe que a fonte deixou de devolver continua no banco (ADR 0037, decisão 7).
- O resultado conta, além do contrato do agendador (`rows_read`, `created`, `existing`, ADR 0023),
  `updated` (já existia e mudou de conteúdo nesta carga) e `missing` (linhas que a carga anterior
  do mesmo processo trouxe e esta não traz, ver `_missing`): só contagens, sem valores. Os dois
  são calculados antes do upsert, na mesma transação.
- As mensagens de erro citam só nomes de coluna e contagens, nunca valores.

O código dos processos do Senado foi copiado, não generalizado: a duplicação é candidata a
refatoração depois. Duas normalizações simultâneas continuam sem trava.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC

from django.db import transaction

from apps.sources.models import Dataset, IngestionRun, RawRecord
from apps.sources.normalization import NormalizationRefused as SharedRefused

from .models import SenateProcessStep
from .parsing import RowError
from .senate_step_parsing import parse_row

SOURCE_SLUG = "senado"
DATASET_SLUG = "informes"
BATCH_SIZE = 1000
READ_CHUNK = 2000
CONTENT = ["occurred_at", "collegiate_acronym", "entity_acronym", "situation_acronym"]
UPDATABLE = [*CONTENT, "ingestion_run"]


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
            f"(informes: {conflicts}). Nada foi gravado."
        )


@dataclass(frozen=True)
class Result:
    """`rows_read`, `created` e `existing` seguem o contrato do agendador (ADR 0023)."""

    rows_read: int
    unique: int
    created: int
    existing: int
    updated: int
    missing: int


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
    rows_read, steps = _collect(run)
    return _write(run, rows_read, steps)


def normalize_latest(dataset):
    """O passo que o agendador encadeia: normaliza a carga mais recente que ainda não foi.

    Devolve `None` se não há carga com linhas ou se ela já foi normalizada (algum informe aponta
    para ela; a gravação é uma transação só, então ou todos apontam ou nenhum).
    """
    run = latest_run(dataset)
    if run is None or SenateProcessStep.objects.filter(ingestion_run=run).exists():
        return None
    return normalize(run)


def _collect(run):
    """Lê, valida e deduplica o bruto de `run`. Não toca nas tabelas normalizadas."""
    invalid = Counter()
    conflicts = 0
    steps = {}
    rows_read = 0
    rows = RawRecord.objects.filter(run=run).values_list("values", flat=True)
    for values in rows.iterator(chunk_size=READ_CHUNK):
        rows_read += 1
        try:
            step = parse_row(values)
        except RowError as error:
            invalid[error.column] += 1
            continue
        key = (step["process_id"], step["step_id"])
        if key not in steps:
            steps[key] = step
        elif steps[key] != step:
            conflicts += 1
    if invalid:
        raise InvalidRowsError(invalid)
    if conflicts:
        raise ConflictError(conflicts)
    return rows_read, steps


def _stored_before(steps):
    """Linhas do banco dos processos desta carga: `{(process_id, step_id): (conteúdo, run_id)}`.

    Uma consulta só: depende do teto de 300 processos por carga da coleta (ADR 0037, decisão 11),
    que esta normalização NÃO verifica. `occurred_at` volta em UTC.
    """
    processes = {process_id for process_id, _ in steps}
    rows = SenateProcessStep.objects.filter(process_id__in=processes).values_list(
        "process_id", "step_id", "ingestion_run_id", *CONTENT
    )
    return {
        (process_id, step_id): (run_id, content) for process_id, step_id, run_id, *content in rows
    }


def _changed(stored_content, incoming):
    """O conteúdo guardado difere do que chegou?

    `occurred_at` é comparado em UTC dos dois lados: entre fusos diferentes o `==` dá False num
    horário ambíguo ou inexistente (PEP 495, `fold`), o que contaria como atualizada uma linha
    que não mudou.
    """
    occurred_at, *acronyms = stored_content
    if occurred_at.astimezone(UTC) != incoming["occurred_at"].astimezone(UTC):
        return True
    return acronyms != [incoming[column] for column in CONTENT[1:]]


def _missing(stored, steps):
    """Linhas que a última carga de cada processo trouxe e esta não traz (ADR 0037, decisão 7).

    Só conta a linha do banco cujo `step_id` não está na carga E cuja execução é a mais recente
    entre as linhas do mesmo processo (a "carga anterior" daquele processo): o sumiço é contado
    uma vez, e não de novo a cada carga seguinte. Cenários (informes do mesmo processo por carga):

    - {1,2} -> {1} -> {1}: `missing` 1 e depois 0;
    - {1,2,3} -> {1,2} -> {1}: `missing` 1 e depois 1 (o 3 já foi contado; agora é o 2);
    - o processo volta com zero informes: não conta (limite a).

    Limites conhecidos, não garantias:
    a) Processo que volta com ZERO informes não é visto: não aparece em `steps`, então nada é
       contado (ADR 0037, decisão 9: chave ausente ou `[]` é legítimo, e o sinal some nesse caso).
    b) A "execução mais recente" é a de maior `pk`, não a de maior `started_at`. O fluxo normal as
       mantém na mesma ordem; com normalizações fora de ordem, um sumiço já contado pode ser
       contado de novo.
    c) `missing` NÃO é idempotente no comando manual: normalizar de novo a MESMA execução dá 0,
       porque as linhas já apontam para ela. O `normalize_latest` do agendador tem a guarda
       (só normaliza a carga que nenhum informe referencia).
    """
    latest = {}
    for (process_id, _), (run_id, _) in stored.items():
        latest[process_id] = max(latest.get(process_id, run_id), run_id)
    return sum(
        1
        for (process_id, step_id), (run_id, _) in stored.items()
        if (process_id, step_id) not in steps and run_id == latest[process_id]
    )


def _write(run, rows_read, steps):
    objects = [SenateProcessStep(ingestion_run=run, **step) for step in steps.values()]
    with transaction.atomic():
        stored = _stored_before(steps)
        existing_keys = steps.keys() & stored.keys()
        updated = sum(1 for key in existing_keys if _changed(stored[key][1], steps[key]))
        missing = _missing(stored, steps)
        for start in range(0, len(objects), BATCH_SIZE):
            SenateProcessStep.objects.bulk_create(
                objects[start : start + BATCH_SIZE],
                update_conflicts=True,
                unique_fields=["process_id", "step_id"],
                update_fields=UPDATABLE,
            )
    unique = len(objects)
    existing = len(existing_keys)
    return Result(rows_read, unique, unique - existing, existing, updated, missing)
