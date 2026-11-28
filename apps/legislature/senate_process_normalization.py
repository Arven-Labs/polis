"""Normaliza o bruto de `senado/processos` em `SenateProcess` (ADR 0005 e 0036). Esqueleto."""

from dataclasses import dataclass

from apps.sources.models import Dataset, IngestionRun
from apps.sources.normalization import NormalizationRefused as SharedRefused

SOURCE_SLUG = "senado"
DATASET_SLUG = "processos"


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
    raise NotImplementedError


def normalize_latest(dataset):
    raise NotImplementedError
