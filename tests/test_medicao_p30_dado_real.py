"""Medição descartável (PR mut/medicao-p30-real, NÃO MESCLAR): cadeia do P-30 com dado real.

Roda uma vez no job `tests` do CI (PostgreSQL efêmero, sem o banco do dono): cadastra e habilita
as fontes, coleta TSE, Câmara e Senado reais, normaliza as identidades internas, propõe as
ligações parlamentar × pessoa e repete a proposta para conferir a idempotência. A saída é só de
contagens e tempos agregados (nenhum nome, data ou UF individual): o log do CI é público. O
teste se pula nos outros jobs (o contêiner do `Compose` não recebe `GITHUB_JOB`). Se algo vazar
no log, fechar o PR sem merge e apagar o run (`gh run delete <run-id> -R Arven-Labs/polis`).
"""

import os
import re
import time
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import F, Q

pytestmark = pytest.mark.django_db(transaction=True)

FONTES = ("tse", "camara", "senado")
CONJUNTOS = (
    ("tse", "consulta-cand-2026"),
    ("camara", "deputados"),
    ("camara", "deputados-identidade"),
    ("senado", "senadores"),
    ("senado", "senadores-identidade"),
)
PASSOS = (
    ("ingest_dataset", "tse/consulta-cand-2026"),
    ("normalize_tse",),
    ("ingest_dataset", "camara/deputados"),
    ("normalize_camara",),
    ("ingest_dataset", "camara/deputados-identidade"),
    ("normalize_camara_identidade",),
    ("ingest_dataset", "senado/senadores"),
    ("normalize_senado",),
    ("ingest_dataset", "senado/senadores-identidade"),
    ("normalize_senado_identidade",),
    ("propose_person_links",),
)
CONTAGEM_PROPOSTA = re.compile(
    r"com identidade (\d+), pessoas (\d+); propostas (\d+), já existentes (\d+), "
    r"sem par (\d+), ambíguos (\d+)\."
)


def _habilitar():
    from apps.sources.models import Dataset, Source

    Source.objects.filter(slug__in=FONTES).update(status=Source.Status.INTEGRATING)
    for source_slug, slug in CONJUNTOS:
        conjunto = Dataset.objects.get(source__slug=source_slug, slug=slug)
        conjunto.enabled = True
        if conjunto.license_basis == Dataset.LicenseBasis.OWNER_DECISION:
            conjunto.license_justification = (
                "Medição descartável em CI (banco efêmero), PR mut/medicao-p30-real."
            )
        conjunto.save()


def _rodar(comando, *args):
    saida, erro = StringIO(), StringIO()
    rotulo = comando + (f" {args[0]}" if args else "")
    inicio = time.monotonic()
    try:
        call_command(comando, *args, stdout=saida, stderr=erro)
    except CommandError as error:
        raise AssertionError(f"{rotulo}: CommandError: {error}") from None
    except Exception as error:
        # A mensagem de uma exceção inesperada pode citar valores da linha; só a classe sai.
        raise AssertionError(f"{rotulo}: {type(error).__name__}") from None
    return saida.getvalue().strip(), time.monotonic() - inicio


def _contagens():
    from apps.elections.models import Person
    from apps.legislature.models import Deputy, ParliamentarianPersonLink, Senator

    ligacoes = ParliamentarianPersonLink.objects
    com_uf = ligacoes.exclude(Q(parliamentarian_birth_state="") | Q(person_birth_state=""))
    return {
        "pessoas": Person.objects.count(),
        "deputados": Deputy.objects.count(),
        "deputados_com_identidade": Deputy.objects.exclude(civil_name="").count(),
        "senadores": Senator.objects.count(),
        "senadores_com_identidade": Senator.objects.exclude(civil_name="").count(),
        "ligacoes": ligacoes.count(),
        "ligacoes_deputado": ligacoes.filter(deputy__isnull=False).count(),
        "ligacoes_senador": ligacoes.filter(senator__isnull=False).count(),
        "uf_igual": com_uf.filter(parliamentarian_birth_state=F("person_birth_state")).count(),
        "uf_diferente": com_uf.exclude(parliamentarian_birth_state=F("person_birth_state")).count(),
    }


def test_medicao_p30_cadeia_dado_real(capsys):
    if os.environ.get("GITHUB_JOB") != "tests":
        pytest.skip("medição descartável: só roda no job `tests` do CI")

    saida, tempo = _rodar("seed_sources")
    with capsys.disabled():
        print(f"MEDICAO_P30 seed_sources: {saida} [{tempo:.1f}s]")
    _habilitar()
    for comando, *args in PASSOS:
        saida, tempo = _rodar(comando, *args)
        rotulo = comando + (f" {args[0]}" if args else "")
        with capsys.disabled():
            print(f"MEDICAO_P30 {rotulo}: {saida} [{tempo:.1f}s]")
        if comando == "propose_person_links":
            primeira = CONTAGEM_PROPOSTA.search(saida)
            assert primeira is not None, "saída inesperada de propose_person_links"

    c = _contagens()
    c["uf_ausente"] = c["ligacoes"] - c["uf_igual"] - c["uf_diferente"]
    with capsys.disabled():
        print(f"MEDICAO_P30 totais: {c}")
    saida, tempo = _rodar("propose_person_links")
    with capsys.disabled():
        print(f"MEDICAO_P30 proposta_repetida: {saida} [{tempo:.1f}s]")
    segunda = CONTAGEM_PROPOSTA.search(saida)
    assert segunda is not None, "saída inesperada de propose_person_links"
    com_identidade, pessoas_usaveis, propostas, existentes, sem_par, ambiguos = (
        int(valor) for valor in primeira.groups()
    )
    assert int(segunda.group(3)) == 0 and int(segunda.group(4)) == c["ligacoes"]
    c["ligacoes_depois"] = _contagens()["ligacoes"]
    with capsys.disabled():
        print(f"MEDICAO_P30 depois_da_repetida: {c}")

    assert c["pessoas"] > 20000 and pessoas_usaveis > 20000
    assert c["deputados"] >= 500 and c["deputados_com_identidade"] >= 500
    assert c["senadores"] >= 80 and c["senadores_com_identidade"] >= 80
    assert com_identidade >= 550
    assert propostas == c["ligacoes"] > 0 and existentes == 0
    assert c["ligacoes_deputado"] >= 400 and c["ligacoes_senador"] >= 40
    assert c["uf_igual"] > 0
    assert com_identidade == propostas + existentes + sem_par + ambiguos
    assert c["ligacoes_depois"] == c["ligacoes"]
