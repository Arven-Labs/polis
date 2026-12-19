"""Normaliza os votos do TSE (`votacao-candidato-munzona-2026`) em CandidacyVotes (ADR 0039).

Regras:
- Lê a execução mais recente que gravou linhas; não faz requisição de rede. O bruto já vem
  somado por candidato e turno (`apps/sources/zip_csv_sum.py`): 1 linha por `SQ_CANDIDATO` e turno.
- Liga cada linha à `Candidacy` por `CD_ELEICAO`, `NR_TURNO` e `SQ_CANDIDATO`. Essa chave é única:
  a eleição tem um ano só e a pessoa é do ciclo dela. Linha sem candidatura (órfã) é pulada e
  contada: uma candidatura retirada (lápide) não pode travar a carga de votos para sempre. Já a
  carga em que NENHUMA linha liga é recusada: é o sinal de `CD_ELEICAO` ou SQ divergentes entre
  os dois arquivos (a premissa de que coincidem ainda não foi medida com dado real).
- Sem nenhuma candidatura normalizada ainda, espera o consulta-cand (`NormalizationWaiting`).
- Falha fechada: linha inválida ou chave repetida no bruto não gravam nada (uma transação).
- Idempotente: upsert pela candidatura. Candidatura ausente da carga mantém os votos antigos; eles
  somem junto com a candidatura (`CASCADE`, `retirement.py`).
- As mensagens de erro citam só nomes de coluna e contagens, nunca valores.
"""

from collections import Counter
from dataclasses import dataclass

from django.db import transaction

from apps.sources.models import Dataset, IngestionRun, RawRecord
from apps.sources.normalization import NormalizationRefused as SharedRefused
from apps.sources.normalization import NormalizationWaiting

from . import normalization as candidacy_normalization
from .models import Candidacy, CandidacyVotes
from .tse import RowError, parse_votes_row

SOURCE_SLUG = "tse"
DATASET_SLUG = "votacao-candidato-munzona-2026"
BATCH_SIZE = 1000
READ_CHUNK = 2000
UPDATE_FIELDS = [
    "nominal_votes",
    "valid_votes",
    "destination",
    "rows_summed",
    "ingestion_run",
    "source_generated_at",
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


class RepeatedKeysError(NormalizationRefused):
    def __init__(self, count):
        super().__init__(
            f"Normalização recusada: {count} chaves repetidas no bruto (o leitor de soma emite "
            "uma linha por candidato e turno). Nada foi gravado."
        )


class NoneLinkedError(NormalizationRefused):
    def __init__(self, count):
        super().__init__(
            f"Normalização recusada: nenhuma das {count} linhas de votos liga a uma candidatura "
            "(CD_ELEICAO ou SQ_CANDIDATO divergem entre os arquivos do TSE?). Nada foi gravado."
        )


@dataclass(frozen=True)
class Result:
    rows_read: int
    unique: int
    created: int
    existing: int
    orphans: int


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
    collected, rows_read = _collect(run)
    if not Candidacy.objects.exists():
        raise NormalizationWaiting(
            waiting_for=f"{candidacy_normalization.SOURCE_SLUG}/{candidacy_normalization.DATASET_SLUG}"
        )
    return _write(run, collected, rows_read)


def normalize_latest(dataset):
    """O passo que o agendador encadeia: normaliza a carga mais recente com linhas.

    Devolve `None` se não há carga com linhas. Não pula a carga já normalizada: o upsert é
    idempotente, e assim a candidatura que chegou depois da carga recebe os votos sem esperar o
    TSE mudar o arquivo. Não vale para a reintegrada depois de uma retirada: a retirada apagou o
    bruto de votos dela, e eles só voltam com um ZIP de votos diferente do último (hash novo;
    ADR 0039, Atualização da Sessão 152, limite 1).
    """
    run = latest_run(dataset)
    if run is None:
        return None
    return normalize(run)


def _collect(run):
    """Lê e valida o bruto de `run`. Não toca nas tabelas normalizadas."""
    invalid, repeated = Counter(), 0
    parsed, rows_read = {}, 0
    rows = RawRecord.objects.filter(run=run).values_list("values", flat=True)
    for values in rows.iterator(chunk_size=READ_CHUNK):
        rows_read += 1
        try:
            row = parse_votes_row(values)
        except RowError as error:
            invalid[error.column] += 1
            continue
        key = (row.election_code, row.round, row.candidate_id)
        if key in parsed:
            repeated += 1
        parsed[key] = row
    if invalid:
        raise InvalidRowsError(invalid)
    if repeated:
        raise RepeatedKeysError(repeated)
    return parsed, rows_read


def _write(run, parsed, rows_read):
    with transaction.atomic():
        # Lido dentro da transação: uma retirada que apague a candidatura entre a leitura e a
        # gravação não deixa o `bulk_create` apontar para uma candidatura que sumiu.
        candidacies = {
            (code, round_, candidate_id): pk
            for pk, code, round_, candidate_id in Candidacy.objects.values_list(
                "pk", "election__tse_code", "election__round", "person__tse_candidate_id"
            )
        }
        objects = [
            CandidacyVotes(candidacy_id=candidacies[key], ingestion_run=run, **row.votes)
            for key, row in parsed.items()
            if key in candidacies
        ]
        if parsed and not objects:
            raise NoneLinkedError(len(parsed))
        before = CandidacyVotes.objects.count()
        for start in range(0, len(objects), BATCH_SIZE):
            CandidacyVotes.objects.bulk_create(
                objects[start : start + BATCH_SIZE],
                update_conflicts=True,
                unique_fields=["candidacy"],
                update_fields=UPDATE_FIELDS,
            )
        created = CandidacyVotes.objects.count() - before
    unique = len(objects)
    return Result(rows_read, unique, created, unique - created, len(parsed) - unique)
