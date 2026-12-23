"""Semeia parlamentares SINTÉTICOS para a medição de carga da página `/busca/` (ADR 0046).

Uso (no CI, ver `.github/workflows/carga-busca.yml`), depois de `semear.py`:
`python scripts/carga_busca/semear_parlamentares.py`.
Cria 513 deputados e 81 senadores em exercício (o tamanho das duas casas), com nomes das listas de
`semear.py`: as consultas de nomes comuns acham vários, as de palavras raras não acham nenhum. A
rota percorre os 594 nos dois casos. Nenhum dado real.
"""

import random
import sys

# Importar `semear` também faz o `django.setup()`.
from semear import NOMES, PARTIDOS, SOBRENOMES, UFS

from apps.legislature.models import Deputy, Senator
from apps.sources.models import Dataset, IngestionRun, Source

DEPUTADOS = 513
SENADORES = 81


def _execucao(slug, nome):
    fonte = Source.objects.create(
        slug=f"carga-{slug}",
        name=nome,
        institution="Teste de carga",
        official_url="https://example.org",
        access_type=Source.AccessType.DOWNLOAD,
    )
    conjunto = Dataset.objects.create(
        source=fonte,
        slug=f"carga-{slug}",
        name=nome,
        url=f"https://example.org/{slug}.zip",
        format=Dataset.Format.ZIP_CSV,
        license_basis=Dataset.LicenseBasis.DECLARED,
        license_id="cc-by",
        license_url="https://example.org/licencas/cc-by",
    )
    return IngestionRun.objects.create(dataset=conjunto, source_url=conjunto.url)


def main():
    # O script vai na imagem de produção: não mistura falsos com parlamentares já carregados. Não
    # protege um banco que ainda não os tem.
    if Deputy.objects.exists() or Senator.objects.exists():
        sys.exit("recusado: o banco já tem parlamentares; use um banco descartável e vazio")
    rnd = random.Random(42)  # noqa: S311

    def comum(i):
        return {
            "name": f"{rnd.choice(NOMES)} {rnd.choice(SOBRENOMES)}",
            "party_acronym": PARTIDOS[i % len(PARTIDOS)],
            "state": UFS[i % len(UFS)],
        }

    deputados = _execucao("deputados", "Deputados sintéticos")
    Deputy.objects.bulk_create(
        Deputy(legislature_id=57, camara_id=i + 1, ingestion_run=deputados, **comum(i))
        for i in range(DEPUTADOS)
    )
    senadores = _execucao("senadores", "Senadores sintéticos")
    Senator.objects.bulk_create(
        Senator(senate_id=i + 1, ingestion_run=senadores, **comum(i)) for i in range(SENADORES)
    )
    print(
        f"semeados {Deputy.objects.filter(in_office=True).count()} deputados e "
        f"{Senator.objects.filter(in_office=True).count()} senadores em exercício"
    )


if __name__ == "__main__":
    main()
