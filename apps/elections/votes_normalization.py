"""Normaliza os votos do TSE (`votacao-candidato-munzona-2026`) em CandidacyVotes (ADR 0039).

ESQUELETO (Sessão 149): só a interface, para os testes falharem por asserção. A lógica vem depois.
"""

from dataclasses import dataclass

from apps.sources.models import Dataset
from apps.sources.normalization import NormalizationRefused as SharedRefused

SOURCE_SLUG = "tse"
DATASET_SLUG = "votacao-candidato-munzona-2026"


class NormalizationRefused(SharedRefused):
    """A normalização parou antes de gravar. A mensagem é segura: sem valores de linha."""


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
    return None


def normalize(run):
    return Result(0, 0, 0, 0, 0)


def normalize_latest(dataset):
    return None
