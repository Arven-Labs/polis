"""Admin só de leitura dos processos do Senado (ADR 0036). Dados sintéticos.

Só rotas do admin, por caminho literal: sem o admin registrado, cada rota dá 404 (e não erro de
importação), então a falha vem da asserção. A ementa entra na busca (decisão do dono, 2026-11-28);
o admin é local, nada público.
"""

from datetime import date

import pytest
from django.utils import timezone

from apps.legislature.models import SenateProcess
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

LISTA = "/admin/legislature/senateprocess/"
ADICIONAR = f"{LISTA}add/"

EMENTA_PESCA = "Dispõe sobre a pesca artesanal no rio Tocantins."
EMENTA_HERANCA = "Altera o sistema tributário para tratar da herança digital."


@pytest.fixture
def run():
    fonte = Source.objects.create(
        slug="senado",
        name="Senado",
        institution="Senado Federal",
        official_url="https://example.org",
        access_type=Source.AccessType.API,
    )
    dataset = Dataset.objects.create(
        source=fonte,
        slug="processos",
        name="Processos do Senado",
        url="https://example.org/processo",
        format=Dataset.Format.JSON,
    )
    return IngestionRun.objects.create(
        dataset=dataset,
        source_url=dataset.url,
        state=IngestionRun.State.SUCCEEDED,
        finished_at=timezone.now(),
        sha256_original="a" * 64,
    )


@pytest.fixture
def processos(run):
    pesca = SenateProcess.objects.create(
        process_id=9001,
        matter_id=7001,
        identification="PL 1234/2024",
        summary=EMENTA_PESCA,
        document_type="Projeto de Lei",
        presented_on=date(2024, 3, 5),
        situation="Aguardando designação do relator",
        ingestion_run=run,
    )
    heranca = SenateProcess.objects.create(
        process_id=9002,
        matter_id=7002,
        identification="PEC 7/2023",
        summary=EMENTA_HERANCA,
        document_type="Proposta de Emenda à Constituição",
        presented_on=date(2023, 8, 10),
        situation="Em tramitação",
        ingestion_run=run,
    )
    return pesca, heranca


def _identificacoes_da_busca(admin_client, termo):
    resposta = admin_client.get(LISTA, {"q": termo})
    assert resposta.status_code == 200, "controle: a lista do admin precisa abrir"
    return {p.identification for p in resposta.context["cl"].result_list}


def test_a_lista_abre_e_mostra_a_identificacao_de_cada_processo(admin_client, processos):
    resposta = admin_client.get(LISTA)

    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "PL 1234/2024" in html
    assert "PEC 7/2023" in html
    assert "Projeto de Lei" in html
    assert "Em tramitação" in html


def test_a_busca_por_trecho_da_ementa_acha_so_o_processo_certo(admin_client, processos):
    assert _identificacoes_da_busca(admin_client, "pesca artesanal") == {"PL 1234/2024"}
    assert _identificacoes_da_busca(admin_client, "herança digital") == {"PEC 7/2023"}
    # Trecho do meio da ementa e caixa diferente da gravada.
    assert _identificacoes_da_busca(admin_client, "RIO TOCANTINS") == {"PL 1234/2024"}


def test_a_busca_pelo_outro_processo_nao_traz_o_primeiro(admin_client, processos):
    resposta = admin_client.get(LISTA, {"q": "herança digital"})

    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "PEC 7/2023" in html
    assert "PL 1234/2024" not in html


def test_a_busca_pela_identificacao_funciona_e_texto_que_nenhum_tem_nao_acha_nada(
    admin_client, processos
):
    assert _identificacoes_da_busca(admin_client, "PEC 7/2023") == {"PEC 7/2023"}
    assert _identificacoes_da_busca(admin_client, "astronomia") == set()


def test_a_pagina_de_detalhe_abre_e_mostra_a_ementa(admin_client, processos):
    pesca, _ = processos

    resposta = admin_client.get(f"{LISTA}{pesca.pk}/change/")

    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert EMENTA_PESCA in html
    assert "PL 1234/2024" in html


def test_adicionar_e_negado(admin_client, run):
    assert admin_client.get(ADICIONAR).status_code == 403
    resposta = admin_client.post(ADICIONAR, {"process_id": 1})
    assert resposta.status_code == 403
    assert SenateProcess.objects.count() == 0


def test_alterar_e_negado_e_o_processo_fica_como_estava(admin_client, processos):
    pesca, _ = processos

    resposta = admin_client.post(
        f"{LISTA}{pesca.pk}/change/", {"identification": "PL 9999/2030", "summary": "Trocada."}
    )

    assert resposta.status_code == 403
    pesca.refresh_from_db()
    assert pesca.identification == "PL 1234/2024"
    assert pesca.summary == EMENTA_PESCA


def test_apagar_e_negado_pela_pagina_e_pela_acao_da_lista(admin_client, processos):
    pesca, _ = processos
    url_de_apagar = f"{LISTA}{pesca.pk}/delete/"

    assert admin_client.get(url_de_apagar).status_code == 403
    assert admin_client.post(url_de_apagar, {"post": "yes"}).status_code == 403
    admin_client.post(
        LISTA,
        {"action": "delete_selected", "_selected_action": [pesca.pk], "post": "yes"},
    )

    assert SenateProcess.objects.count() == 2
