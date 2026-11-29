"""Normaliza o bruto de `senado/informes` em `SenateProcessStep` (ADR 0005 e 0037)."""

from dataclasses import dataclass

from apps.sources.normalization import NormalizationRefused as SharedRefused

SOURCE_SLUG = "senado"
DATASET_SLUG = "informes"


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
    rows_read: int
    unique: int
    created: int
    existing: int
    updated: int
    missing: int


def find_dataset():
    return None


def latest_run(dataset):
    return None


def normalize(run):
    return Result(0, 0, 0, 0, 0, 0)


def normalize_latest(dataset):
    return None
