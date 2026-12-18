"""Admin só de leitura dos informes dos processos do Senado (ADR 0037). Dados sintéticos.

Só rotas do admin, por caminho literal: sem o admin registrado, cada rota dá 404 (e não erro de
importação), então a falha vem da asserção. O informe não tem descrição no modelo (ADR 0037,
decisão 2): a lista mostra só as chaves, a data e as três siglas.

O que a lista mostra é lido das células da tabela (`<td class="field-...">`), e não do HTML todo:
a barra lateral do `list_filter` repete as siglas e passaria por engano.

A busca é pelo código exato do processo (decisão do dono, 2026-11-29): `process_id__exact`. Sem o
`__exact`, o Django usaria `icontains` e o PostgreSQL compararia o número como texto, e `810`
acharia 8101 e 8102. Com o `__exact` em campo inteiro, o Django converte o termo pelo campo de
formulário (`forms.IntegerField.to_python`): um termo que não converte (`abc`, ou número com mais
algarismos do que o `int()` aceita) não casa nada, sem gerar erro; número fora da faixa da coluna
também não casa nada (`IntegerFieldExact`, `EmptyResultSet`). Com vários termos (separados por
espaço) o resultado é a interseção, então um termo que não casa nada zera a busca inteira
(`django/contrib/admin/options.py`, `get_search_results`, e `django/db/models/lookups.py`, Django
6.1.3). Os testes de `abc` e dos números longos são guarda de regressão do Django (passam também
com `icontains`); quem fixa a escolha do `__exact` é o teste de configuração.
"""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from django.contrib import admin
from django.utils import formats, timezone

from apps.legislature.models import SenateProcessStep
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

LISTA = "/admin/legislature/senateprocessstep/"
ADICIONAR = f"{LISTA}add/"

BRASILIA = ZoneInfo("America/Sao_Paulo")
QUANDO_A = datetime(2024, 3, 5, 14, 30, tzinfo=BRASILIA)
QUANDO_B = datetime(2024, 4, 10, 10, 0, tzinfo=BRASILIA)
QUANDO_C = datetime(2023, 8, 10, 9, 15, tzinfo=BRASILIA)

# (process_id, step_id) de cada informe da fixture.
A = (8101, 70001)
B = (8101, 70002)
C = (8102, 70003)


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
        slug="informes",
        name="Informes dos processos do Senado",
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
def informes(run):
    """Três informes, com recortes diferentes por processo, por ente e por colegiado.

    Processo 8101: A e B. Ente SF: A e C; ente CN: B. Colegiado CCJ: A; PLEN: B. O informe C não
    tem colegiado nem situação (em branco, como na fonte), e é o único do processo 8102.
    """
    a = SenateProcessStep.objects.create(
        process_id=A[0],
        step_id=A[1],
        occurred_at=QUANDO_A,
        collegiate_acronym="CCJ",
        entity_acronym="SF",
        situation_acronym="AGDREL",
        ingestion_run=run,
    )
    SenateProcessStep.objects.create(
        process_id=B[0],
        step_id=B[1],
        occurred_at=QUANDO_B,
        collegiate_acronym="PLEN",
        entity_acronym="CN",
        situation_acronym="APROVADA",
        ingestion_run=run,
    )
    SenateProcessStep.objects.create(
        process_id=C[0],
        step_id=C[1],
        occurred_at=QUANDO_C,
        collegiate_acronym="",
        entity_acronym="SF",
        situation_acronym="",
        ingestion_run=run,
    )
    return a


def _celulas(html, campo):
    """Texto de cada célula da coluna `campo` da tabela da lista (o link da 1ª coluna incluído)."""
    # `field-{campo}` termina na aspa ou num espaço (classe `nowrap` das datas).
    return re.findall(rf'<t[dh] class="field-{campo}(?: [^"]*)?">(?:<a [^>]*>)?([^<]*)<', html)


def _resposta_da_lista(admin_client, **consulta):
    resposta = admin_client.get(LISTA, consulta)
    assert resposta.status_code == 200, "controle: a lista do admin precisa abrir"
    return resposta


def _lista(admin_client, **consulta):
    return _resposta_da_lista(admin_client, **consulta).content.decode()


def _hora(quando):
    """A data e hora como o admin a mostra: no fuso do projeto, com o formato do pt-br.

    É o que o admin calcula (`formats.localize` de `template_localtime`), e não uma string
    copiada para cá.
    """
    return formats.localize(timezone.localtime(quando))


def _chaves(admin_client, **consulta):
    """(process_id, step_id) de cada linha da lista, como inteiros."""
    html = _lista(admin_client, **consulta)
    processos = _celulas(html, "process_id")
    passos = _celulas(html, "step_id")
    return {(int(p), int(s)) for p, s in zip(processos, passos, strict=True)}


def test_a_lista_mostra_cada_coluna_na_linha_do_informe(admin_client, informes):
    html = _lista(admin_client)

    campos = (
        "process_id",
        "step_id",
        "occurred_at",
        "entity_acronym",
        "collegiate_acronym",
        "situation_acronym",
    )
    colunas = {campo: _celulas(html, campo) for campo in campos}
    for campo, celulas in colunas.items():
        assert len(celulas) == 3, f"a coluna {campo!r} deveria ter 3 células, tem {celulas!r}"
    linhas = set(zip(*colunas.values(), strict=True))
    # Sigla em branco aparece como o "valor vazio" do admin.
    vazio = admin.site.empty_value_display
    assert linhas == {
        ("8101", "70001", _hora(QUANDO_A), "SF", "CCJ", "AGDREL"),
        ("8101", "70002", _hora(QUANDO_B), "CN", "PLEN", "APROVADA"),
        ("8102", "70003", _hora(QUANDO_C), "SF", vazio, vazio),
    }


def test_o_filtro_por_ente_separa_os_informes(admin_client, informes):
    assert _chaves(admin_client, entity_acronym="SF") == {A, C}
    assert _chaves(admin_client, entity_acronym="CN") == {B}


def test_o_filtro_por_colegiado_separa_os_informes(admin_client, informes):
    assert _chaves(admin_client, collegiate_acronym="CCJ") == {A}
    assert _chaves(admin_client, collegiate_acronym="PLEN") == {B}


def test_o_filtro_por_colegiado_que_nenhum_informe_tem_nao_acha_nada(admin_client, informes):
    assert _chaves(admin_client, collegiate_acronym="CAE") == set()


def test_o_filtro_por_colegiado_em_branco_acha_so_o_informe_sem_colegiado(admin_client, informes):
    # O colegiado em branco é texto vazio, não nulo: a opção da barra lateral manda
    # `?collegiate_acronym=` e o Django filtra por igualdade com "".
    assert _chaves(admin_client, collegiate_acronym="") == {C}


def test_os_filtros_existem_na_barra_lateral(admin_client, informes):
    # Sem `list_filter`, o Django ainda aplica `?entity_acronym=` como igualdade de campo local, e
    # os testes acima passariam. Aqui se afirma a barra lateral: o ente e o colegiado, nessa ordem.
    # `filter_specs` é a lista de filtros que o `ChangeList` monta a partir do `list_filter`.
    cl = _resposta_da_lista(admin_client).context["cl"]

    assert cl.has_filters
    assert [spec.field_path for spec in cl.filter_specs] == [
        "entity_acronym",
        "collegiate_acronym",
    ]


def test_o_filtro_de_colegiado_rotula_o_valor_vazio_na_barra_lateral(admin_client, informes):
    # O link do valor vazio (`?collegiate_acronym=`) sai sem texto no Django; o dono decidiu o
    # rótulo "Sem colegiado" (Sessão 242). As opções com sigla continuam mostrando a sigla.
    html = _lista(admin_client)

    assert '<a href="?collegiate_acronym=CCJ">CCJ</a>' in html
    assert '<a href="?collegiate_acronym=PLEN">PLEN</a>' in html
    assert '<a href="?collegiate_acronym=">Sem colegiado</a>' in html


def test_a_busca_pelo_codigo_do_processo_acha_so_os_informes_dele(admin_client, informes):
    assert _chaves(admin_client, q="8101") == {A, B}
    assert _chaves(admin_client, q="8102") == {C}


@pytest.mark.parametrize("parte", ["810", "101"])
def test_a_busca_e_pelo_codigo_inteiro_e_nao_por_parte_dele(admin_client, informes, parte):
    # "810" é o começo de 8101 e de 8102 (com `icontains` acharia os três informes); "101" é o fim
    # de 8101 (acharia A e B). Não distingue `__exact` de `=process_id` (`iexact`, que também
    # compara o texto inteiro): quem distingue é o teste de configuração.
    assert _chaves(admin_client, q=parte) == set()


def test_a_busca_com_dois_codigos_e_intersecao_e_nao_uniao(admin_client, informes):
    # Caracterização: o Django separa o termo por espaço e exige que cada parte case (AND).
    # Nenhum informe é ao mesmo tempo do 8101 e do 8102.
    assert _chaves(admin_client, q="8101 8102") == set()


def test_a_busca_com_um_codigo_e_um_texto_nao_acha_nada(admin_client, informes):
    # Caracterização: "abc" não casa nada, e a interseção com ele zera o resultado.
    assert _chaves(admin_client, q="8101 abc") == set()


def test_a_busca_vazia_mostra_todos_os_informes(admin_client, informes):
    # Caracterização: termo vazio não filtra (`if search_fields and search_term`).
    assert _chaves(admin_client, q="") == {A, B, C}


def test_a_busca_nao_olha_o_codigo_do_informe(admin_client, informes):
    assert _chaves(admin_client, q="70001") == set()


# Uma sigla de cada coluna: colegiado, situação (de dois informes) e ente.
@pytest.mark.parametrize("sigla", ["CCJ", "AGDREL", "APROVADA", "SF"])
def test_a_busca_nao_olha_as_siglas(admin_client, informes, sigla):
    assert _chaves(admin_client, q=sigla) == set()


def test_a_busca_por_texto_que_nao_e_numero_abre_a_lista_vazia(admin_client, informes):
    # Guarda de regressão do Django: o termo não converte para inteiro e não casa nada, sem erro.
    assert _chaves(admin_client, q="abc") == set()


def test_a_busca_por_numero_fora_da_faixa_da_coluna_abre_a_lista_vazia(admin_client, informes):
    # Guarda de regressão do Django. 3000 algarismos: o `int()` aceita (o limite padrão do Python,
    # `sys.get_int_max_str_digits()`, é 4300), mas passa do teto do `PositiveIntegerField`, e o
    # Django devolve vazio sem mandar o número ao banco.
    assert _chaves(admin_client, q="9" * 3000) == set()


def test_a_busca_por_numero_maior_que_o_limite_do_int_abre_a_lista_vazia(admin_client, informes):
    # Guarda de regressão do Django. 5000 algarismos: com o limite padrão do Python
    # (`sys.get_int_max_str_digits()`, 4300) o `int()` recusa (`ValueError`) e o termo não casa
    # nada, como "abc". O caminho depende desse limite: se ele for desligado (0) ou passar de
    # 5000, o número converte e cai no caso de fora da faixa acima, vazio do mesmo jeito.
    assert _chaves(admin_client, q="9" * 5000) == set()


def test_a_configuracao_do_admin_documenta_a_lista_e_a_busca():
    """Teste de configuração (lê o registro do admin, não faz requisição).

    O comportamento está nos outros testes; este só impede que a lista e a busca mudem sem alguém
    notar. `is_registered` vem antes para a falha, sem o admin, ser de asserção.
    """
    assert admin.site.is_registered(SenateProcessStep)
    registro = admin.site._registry[SenateProcessStep]

    assert registro.search_fields == ["process_id__exact"]
    assert registro.raw_id_fields == ["ingestion_run"]
    assert registro.list_display == [
        "process_id",
        "step_id",
        "occurred_at",
        "entity_acronym",
        "collegiate_acronym",
        "situation_acronym",
    ]


def test_a_pagina_de_detalhe_abre_e_mostra_as_siglas(admin_client, informes):
    resposta = admin_client.get(f"{LISTA}{informes.pk}/change/")

    assert resposta.status_code == 200
    html = resposta.content.decode()
    assert "AGDREL" in html
    assert "CCJ" in html


def _post_completo(run):
    """Todos os campos do formulário do admin, válidos e diferentes dos do informe A.

    A data e hora vai em duas partes (`_0` e `_1`), como no `AdminSplitDateTime` do admin.
    """
    return {
        "process_id": "8201",
        "step_id": "71001",
        "occurred_at_0": "2025-01-20",
        "occurred_at_1": "11:45:00",
        "collegiate_acronym": "CAE",
        "entity_acronym": "CD",
        "situation_acronym": "PRONTA",
        "ingestion_run": str(run.pk),
    }


def _campos(informe):
    return (
        informe.process_id,
        informe.step_id,
        informe.occurred_at,
        informe.collegiate_acronym,
        informe.entity_acronym,
        informe.situation_acronym,
        informe.ingestion_run_id,
    )


def test_o_post_completo_e_valido_no_formulario_do_admin(rf, admin_user, informes, run):
    """Higiene dos testes de adicionar e de alterar: o POST que eles mandam é válido.

    Não é ganho de prova: o `PermissionDenied` sai antes do formulário (`_changeform_view`), então
    um POST incompleto também só daria 403 pela permissão. Serve para o POST não envelhecer: se o
    modelo ganhar campo obrigatório, este teste falha e o POST é atualizado. Vale para criar e
    para alterar o informe A.
    """
    assert admin.site.is_registered(SenateProcessStep)
    pedido = rf.get(ADICIONAR)
    pedido.user = admin_user
    formulario = admin.site._registry[SenateProcessStep].get_form(pedido)

    novo = formulario(data=_post_completo(run))
    assert novo.is_valid(), novo.errors
    sobre_o_a = formulario(data=_post_completo(run), instance=informes)
    assert sobre_o_a.is_valid(), sobre_o_a.errors


def test_adicionar_e_negado(admin_client, run):
    assert admin_client.get(ADICIONAR).status_code == 403
    resposta = admin_client.post(ADICIONAR, _post_completo(run))
    assert resposta.status_code == 403
    assert SenateProcessStep.objects.count() == 0


def test_alterar_e_negado_e_o_informe_fica_como_estava(admin_client, run, informes):
    antes = _campos(informes)

    resposta = admin_client.post(f"{LISTA}{informes.pk}/change/", _post_completo(run))

    assert resposta.status_code == 403
    informes.refresh_from_db()
    assert _campos(informes) == antes


def test_apagar_e_negado_pela_pagina_e_a_acao_em_lote_nem_e_oferecida(admin_client, informes):
    url_de_apagar = f"{LISTA}{informes.pk}/delete/"

    assert admin_client.get(url_de_apagar).status_code == 403
    assert admin_client.post(url_de_apagar, {"post": "yes"}).status_code == 403
    assert "delete_selected" not in _lista(admin_client)
    admin_client.post(
        LISTA,
        {"action": "delete_selected", "_selected_action": [informes.pk], "post": "yes"},
    )

    assert SenateProcessStep.objects.count() == 3
