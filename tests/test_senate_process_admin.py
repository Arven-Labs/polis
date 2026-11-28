"""Admin só de leitura dos processos do Senado (ADR 0036). Dados sintéticos.

Só rotas do admin, por caminho literal: sem o admin registrado, cada rota dá 404 (e não erro de
importação), então a falha vem da asserção. A ementa entra na busca (decisão do dono, 2026-11-28).
O dado só está no banco de desenvolvimento do dono (os conjuntos seguem desabilitados em
produção); o admin em si roda em produção também (`Caddyfile`, `handle /admin/*`), atrás de senha
e TOTP (ADR 0019).

O que a lista mostra é lido das células da tabela (`<td class="field-...">`), e não do HTML todo:
a barra lateral do `list_filter` repete o tipo do documento e passaria por engano.
"""

import re
from datetime import date

import pytest
from django.contrib import admin
from django.utils import formats, timezone

from apps.legislature.models import SenateProcess
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

LISTA = "/admin/legislature/senateprocess/"
ADICIONAR = f"{LISTA}add/"

EMENTA_PESCA = "Dispõe sobre a pesca artesanal no rio Tocantins."
EMENTA_HERANCA = "Altera o sistema tributário para tratar da herança digital."
EMENTA_SANEAMENTO = "Institui programa de saneamento básico rural."

TIPO_LEI = "Projeto de Lei"
TIPO_PEC = "Proposta de Emenda à Constituição"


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
    """Três processos: dois do mesmo tipo (para o filtro separar) e um de outro."""
    pesca = SenateProcess.objects.create(
        process_id=9001,
        matter_id=7001,
        identification="PL 1234/2024",
        summary=EMENTA_PESCA,
        document_type=TIPO_LEI,
        presented_on=date(2024, 3, 5),
        situation="Aguardando designação do relator",
        ingestion_run=run,
    )
    SenateProcess.objects.create(
        process_id=9002,
        matter_id=7002,
        identification="PEC 7/2023",
        summary=EMENTA_HERANCA,
        document_type=TIPO_PEC,
        presented_on=date(2023, 8, 10),
        situation="Em tramitação",
        ingestion_run=run,
    )
    SenateProcess.objects.create(
        process_id=9003,
        matter_id=7003,
        identification="PL 55/2022",
        summary=EMENTA_SANEAMENTO,
        document_type=TIPO_LEI,
        presented_on=date(2022, 11, 30),
        situation="Arquivada",
        ingestion_run=run,
    )
    return pesca


def _celulas(html, campo):
    """Texto de cada célula da coluna `campo` da tabela da lista (o link da 1ª coluna incluído)."""
    # `field-{campo}` termina na aspa ou num espaço (classe `nowrap`): `situation` não casa
    # `field-situation_on`.
    return re.findall(rf'<t[dh] class="field-{campo}(?: [^"]*)?">(?:<a [^>]*>)?([^<]*)<', html)


def _resposta_da_lista(admin_client, **consulta):
    resposta = admin_client.get(LISTA, consulta)
    assert resposta.status_code == 200, "controle: a lista do admin precisa abrir"
    return resposta


def _lista(admin_client, **consulta):
    return _resposta_da_lista(admin_client, **consulta).content.decode()


def _identificacoes(admin_client, **consulta):
    return set(_celulas(_lista(admin_client, **consulta), "identification"))


def test_a_lista_mostra_cada_coluna_na_linha_do_processo(admin_client, processos):
    html = _lista(admin_client)

    colunas = {
        campo: _celulas(html, campo)
        for campo in ("identification", "process_id", "document_type", "situation", "presented_on")
    }
    for campo, celulas in colunas.items():
        assert len(celulas) == 3, f"a coluna {campo!r} deveria ter 3 células, tem {celulas!r}"
    linhas = set(zip(*colunas.values(), strict=True))
    # A data é a que o admin calcula (`formats.localize`, com o `DATE_FORMAT` do pt-br), e não uma
    # string do catálogo de tradução copiada para cá.
    assert linhas == {
        (
            "PL 1234/2024",
            "9001",
            TIPO_LEI,
            "Aguardando designação do relator",
            formats.localize(date(2024, 3, 5)),
        ),
        ("PEC 7/2023", "9002", TIPO_PEC, "Em tramitação", formats.localize(date(2023, 8, 10))),
        ("PL 55/2022", "9003", TIPO_LEI, "Arquivada", formats.localize(date(2022, 11, 30))),
    }


def test_a_lista_nao_mostra_a_ementa(admin_client, processos):
    html = _lista(admin_client)

    for ementa in (EMENTA_PESCA, EMENTA_HERANCA, EMENTA_SANEAMENTO):
        assert ementa not in html


def test_a_busca_por_palavra_da_ementa_acha_so_o_processo_certo(admin_client, processos):
    assert _identificacoes(admin_client, q="pesca") == {"PL 1234/2024"}
    assert _identificacoes(admin_client, q="herança") == {"PEC 7/2023"}
    # Palavra do meio da ementa, em caixa diferente da gravada.
    assert _identificacoes(admin_client, q="TOCANTINS") == {"PL 1234/2024"}
    assert _identificacoes(admin_client, q="saneamento") == {"PL 55/2022"}


def test_a_busca_com_varias_palavras_exige_todas_mas_nao_em_sequencia(admin_client, processos):
    # O Django separa o termo por espaço e faz AND entre as palavras (não é substring contínua).
    # "pesca" e "tocantins" estão na ementa, mas não lado a lado.
    assert _identificacoes(admin_client, q="pesca tocantins") == {"PL 1234/2024"}
    # Uma palavra na identificação e outra na ementa: a busca cobre os dois campos.
    assert _identificacoes(admin_client, q="PEC herança") == {"PEC 7/2023"}
    # Cada palavra acha um processo diferente: com AND, nenhum; com OR, os dois.
    assert _identificacoes(admin_client, q="pesca herança") == set()


def test_a_busca_pela_identificacao_funciona_e_texto_que_nenhum_tem_nao_acha_nada(
    admin_client, processos
):
    assert _identificacoes(admin_client, q="PEC 7/2023") == {"PEC 7/2023"}
    assert _identificacoes(admin_client, q="astronomia") == set()


def test_o_filtro_por_tipo_do_documento_separa_os_processos(admin_client, processos):
    assert _identificacoes(admin_client, document_type=TIPO_LEI) == {"PL 1234/2024", "PL 55/2022"}
    assert _identificacoes(admin_client, document_type=TIPO_PEC) == {"PEC 7/2023"}


def test_o_filtro_por_tipo_do_documento_existe_na_barra_lateral(admin_client, processos):
    # Sem `list_filter`, o Django ainda aplica `?document_type=` como igualdade de campo local, e
    # o teste acima passaria. Aqui se afirma a barra lateral: o filtro da lista é só o do tipo.
    # `filter_specs` é a lista de filtros que o `ChangeList` monta a partir do `list_filter`.
    cl = _resposta_da_lista(admin_client).context["cl"]

    assert cl.has_filters
    assert [spec.field_path for spec in cl.filter_specs] == ["document_type"]


def test_a_configuracao_do_admin_documenta_o_escopo_da_busca_e_da_lista():
    """Teste de configuração (lê o registro do admin, não faz requisição).

    O escopo da busca é parte da decisão do dono sobre a ementa (P-16, 2026-11-28): a ementa e a
    identificação, e mais nada. O comportamento está nos outros testes; este só impede que o
    escopo mude sem alguém notar. `search_fields` e `list_display` são conferidos exatos.
    """
    registro = admin.site._registry[SenateProcess]

    assert registro.search_fields == ["identification", "summary"]
    assert registro.list_display == [
        "process_id",
        "identification",
        "document_type",
        "situation",
        "presented_on",
    ]


def test_a_pagina_de_detalhe_abre_e_mostra_a_ementa(admin_client, processos):
    resposta = admin_client.get(f"{LISTA}{processos.pk}/change/")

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
    resposta = admin_client.post(
        f"{LISTA}{processos.pk}/change/", {"identification": "PL 9999/2030", "summary": "Trocada."}
    )

    assert resposta.status_code == 403
    processos.refresh_from_db()
    assert processos.identification == "PL 1234/2024"
    assert processos.summary == EMENTA_PESCA


def test_apagar_e_negado_pela_pagina_e_a_acao_em_lote_nem_e_oferecida(admin_client, processos):
    url_de_apagar = f"{LISTA}{processos.pk}/delete/"

    assert admin_client.get(url_de_apagar).status_code == 403
    assert admin_client.post(url_de_apagar, {"post": "yes"}).status_code == 403
    assert "delete_selected" not in _lista(admin_client)
    admin_client.post(
        LISTA,
        {"action": "delete_selected", "_selected_action": [processos.pk], "post": "yes"},
    )

    assert SenateProcess.objects.count() == 3
