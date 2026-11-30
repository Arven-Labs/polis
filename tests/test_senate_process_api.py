"""API interna do processo do Senado com os informes (ADR 0038).

`GET /internal/v1/senado/processos/<id>/`. Dados sintéticos no formato do modelo (`SenateProcess`
e `SenateProcessStep`). O que mais importa: a rota só existe para processo que o polis conhece,
mesmo havendo informes (a ligação é por `process_id`, na leitura: ADR 0037, decisão 7); a ordem é
feita em Python (data e hora, depois o código do informe); `data_hora` sai com `-03:00`; a URL do
documento só sai se o host for `legis.senado.gov.br` (ADR 0038, decisão 3); só saem campos de
listas explícitas, e nunca `descricao`. Os testes de 404 e 405 pedem antes um 200 de controle: sem
isso, uma rota que não existe passaria por "erro esperado".

O host permitido, `legis.senado.gov.br`, foi lido no ADR 0036 (medido nos 71 processos coletados em
2026-11-28). O máximo de 90 informes por processo e a mediana de 14 vêm da contagem no banco do dono
(2026-11-29: 71 processos, 1.441 informes).
"""

from datetime import UTC, date, datetime, timedelta

import pytest

from apps.legislature.models import SenateProcess, SenateProcessStep, SenateVoting
from apps.legislature.views import _senate_step_order
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

BASE = "/internal/v1/senado/processos/"
PROCESSO = 9127383
COLETADO_DO_PROCESSO = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)
COLETADO_DOS_INFORMES = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
URL_DO_PROCESSO = "https://example.org/processo?codigoMateria=1"
URL_DOS_INFORMES = "https://example.org/processo/9127383"
URL_DO_DOCUMENTO = "https://legis.senado.gov.br/sdleg-getter/documento?dm=1"
# 2026-03-04 14:30 em Brasília.
QUANDO = datetime(2026, 3, 4, 17, 30, tzinfo=UTC)

URL_DAS_VOTACOES = "https://example.org/dadosabertos/votacao.json"
COLETADO_DAS_VOTACOES = datetime(2026, 11, 13, 9, 0, tzinfo=UTC)

CHAVES_RESPOSTA = {
    "processo",
    "informes",
    "votacoes",
    "atribuicao_do_processo",
    "atribuicao_dos_informes",
    "atribuicao_das_votacoes",
}
CHAVES_VOTACAO_DO_PROCESSO = {"codigo", "data", "identificacao", "resultado", "secreta"}
CHAVES_PROCESSO = {
    "codigo",
    "codigo_da_materia",
    "identificacao",
    "tipo",
    "ementa",
    "data_de_apresentacao",
    "situacao",
    "data_da_situacao",
    "ultima_atualizacao_na_fonte",
    "endereco_do_documento",
}
CHAVES_INFORME = {"codigo", "data_hora", "ente", "colegiado", "situacao"}
CHAVES_ATRIBUICAO = {"fonte", "conjunto", "coletado_em", "url_origem", "licenca"}


def _criar_run(slug, nome, url, formato, started_at):
    source, _ = Source.objects.get_or_create(
        slug="senado",
        defaults={
            "name": "Senado Federal: Dados Abertos Legislativos",
            "institution": "Senado Federal",
            "official_url": "https://example.org",
            "access_type": Source.AccessType.API,
        },
    )
    dataset, _ = Dataset.objects.get_or_create(
        source=source,
        slug=slug,
        defaults={
            "name": nome,
            "url": url,
            "format": formato,
            "license_basis": Dataset.LicenseBasis.OWNER_DECISION,
            "license_justification": "Decisão do dono de teste.",
        },
    )
    return IngestionRun.objects.create(
        dataset=dataset, source_url=dataset.url, started_at=started_at
    )


def _run_do_processo(started_at=COLETADO_DO_PROCESSO):
    return _criar_run(
        "processos",
        "Processos do Senado citados pelas votações",
        URL_DO_PROCESSO,
        Dataset.Format.JSON_SENADO_PROCESS,
        started_at,
    )


def _run_dos_informes(started_at=COLETADO_DOS_INFORMES):
    return _criar_run(
        "informes",
        "Informes legislativos dos processos do Senado",
        URL_DOS_INFORMES,
        Dataset.Format.JSON_SENADO_STEP,
        started_at,
    )


def _run_das_votacoes(started_at=COLETADO_DAS_VOTACOES):
    return _criar_run(
        "votacoes",
        "Votações do Senado",
        URL_DAS_VOTACOES,
        Dataset.Format.JSON_SENADO_VOTACOES,
        started_at,
    )


def _votacao(codigo, process_id=PROCESSO, run=None, **extra):
    campos = {
        "session_voting_code": codigo,
        "voted_on": date(2026, 11, 12),
        "type_acronym": "PL",
        "number": "1234",
        "year": 2026,
        "identification": f"PL 1234/2026 ({codigo})",
        "summary": "Texto livre da votação, que a rota do processo não devolve.",
        "result": "A",
        "secret": False,
        "process_id": process_id,
        "matter_id": 163001,
        "ingestion_run": run or _run_das_votacoes(),
        **extra,
    }
    return SenateVoting.objects.create(**campos)


def _processo(process_id=PROCESSO, run=None, **extra):
    campos = {
        "process_id": process_id,
        "matter_id": 163001,
        "identification": "PL 1234/2026",
        "summary": "Altera a Lei nº 8.080, de 19 de setembro de 1990.",
        "document_type": "Projeto de Lei",
        "presented_on": date(2026, 3, 1),
        "situation": "Em tramitação",
        "situation_on": date(2026, 3, 2),
        "updated_at_source": datetime(2026, 3, 5, 15, 0, tzinfo=UTC),
        "document_url": URL_DO_DOCUMENTO,
        "ingestion_run": run or _run_do_processo(),
        **extra,
    }
    return SenateProcess.objects.create(**campos)


def _informe(process_id=PROCESSO, run=None, **extra):
    campos = {
        "process_id": process_id,
        "step_id": 70001,
        "occurred_at": QUANDO,
        "collegiate_acronym": "CCJ",
        "entity_acronym": "SLSF",
        "situation_acronym": "AGDREL",
        "ingestion_run": run or _run_dos_informes(),
        **extra,
    }
    return SenateProcessStep.objects.create(**campos)


@pytest.fixture
def com_informe():
    run = _run_dos_informes()
    _processo()
    _informe(run=run)
    return run


def _ok(client, id_=PROCESSO):
    resposta = client.get(f"{BASE}{id_}/")
    assert resposta.status_code == 200, f"controle: esperava 200 em {id_}"
    return resposta.json()


def _todas_as_chaves(valor):
    if isinstance(valor, dict):
        for chave, item in valor.items():
            yield chave
            yield from _todas_as_chaves(item)
    elif isinstance(valor, list):
        for item in valor:
            yield from _todas_as_chaves(item)


# --- forma da resposta ---------------------------------------------------------------------------


def test_so_as_chaves_das_listas_explicitas_e_nada_interno(client, com_informe):
    _votacao(7001)
    corpo = _ok(client)
    assert set(corpo) == CHAVES_RESPOSTA
    assert set(corpo["processo"]) == CHAVES_PROCESSO
    assert [set(item) for item in corpo["informes"]] == [CHAVES_INFORME]
    assert [set(item) for item in corpo["votacoes"]] == [CHAVES_VOTACAO_DO_PROCESSO]
    assert set(corpo["atribuicao_do_processo"]) == CHAVES_ATRIBUICAO
    assert set(corpo["atribuicao_dos_informes"]) == CHAVES_ATRIBUICAO
    assert set(corpo["atribuicao_das_votacoes"]) == CHAVES_ATRIBUICAO
    # `id` fica de fora da lista: `licenca` tem `{"id": null, "url": null}` por contrato (ADR 0008).
    proibidas = {
        "pk",
        "process_id",
        "step_id",
        "ingestion_run",
        "descricao",
        "documentosAssociados",
    }
    assert not set(_todas_as_chaves(corpo)) & proibidas


def test_o_processo_e_o_informe_com_os_valores_da_fonte(client, com_informe):
    corpo = _ok(client)
    assert corpo["processo"] == {
        "codigo": 9127383,
        "codigo_da_materia": 163001,
        "identificacao": "PL 1234/2026",
        "tipo": "Projeto de Lei",
        "ementa": "Altera a Lei nº 8.080, de 19 de setembro de 1990.",
        "data_de_apresentacao": "2026-03-01",
        "situacao": "Em tramitação",
        "data_da_situacao": "2026-03-02",
        "ultima_atualizacao_na_fonte": "2026-03-05T12:00:00-03:00",
        "endereco_do_documento": URL_DO_DOCUMENTO,
    }
    assert corpo["informes"] == [
        {
            "codigo": 70001,
            "data_hora": "2026-03-04T14:30:00-03:00",
            "ente": "SLSF",
            "colegiado": "CCJ",
            "situacao": "AGDREL",
        }
    ]


def test_texto_vazio_e_data_ausente_saem_null_nunca_string_vazia(client):
    _processo(summary="", situation="", situation_on=None, updated_at_source=None, document_url="")
    processo = _ok(client)["processo"]
    for chave in ("ementa", "situacao", "data_da_situacao", "ultima_atualizacao_na_fonte"):
        assert chave in processo and processo[chave] is None, chave
    assert "endereco_do_documento" in processo and processo["endereco_do_documento"] is None


def test_colegiado_e_situacao_em_branco_saem_null_e_nao_somem(client):
    _processo()
    _informe(collegiate_acronym="", situation_acronym="")
    [item] = _ok(client)["informes"]
    assert "colegiado" in item and item["colegiado"] is None
    assert "situacao" in item and item["situacao"] is None
    assert item["ente"] == "SLSF"


def test_o_html_da_ementa_sai_como_veio_e_so_a_pagina_escapa(client):
    _processo(summary="<b>texto</b> da fonte")
    assert _ok(client)["processo"]["ementa"] == "<b>texto</b> da fonte"


def test_a_hora_sai_em_brasilia_com_o_deslocamento_mesmo_guardada_em_utc(client):
    _processo()
    _informe(occurred_at=datetime(2026, 1, 2, 3, 0, tzinfo=UTC))
    assert _ok(client)["informes"][0]["data_hora"] == "2026-01-02T00:00:00-03:00"


# --- endereço do documento ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("endereco", "esperado"),
    [
        pytest.param(URL_DO_DOCUMENTO, URL_DO_DOCUMENTO, id="host-permitido"),
        pytest.param(
            "https://LEGIS.SENADO.GOV.BR/doc?dm=2",
            "https://LEGIS.SENADO.GOV.BR/doc?dm=2",
            id="host-em-maiusculas",
        ),
        pytest.param("http://legis.senado.gov.br/doc?dm=1", None, id="sem-https"),
        pytest.param("https://legis.senado.gov.br.evil.com/doc", None, id="host-como-prefixo"),
        pytest.param("https://evil.com/legis.senado.gov.br", None, id="host-no-caminho"),
        pytest.param("https://evil.legis.senado.gov.br/doc", None, id="subdominio-de-fora"),
        pytest.param("https://legis.senado.gov.br@evil.com/doc", None, id="host-no-usuario"),
        pytest.param("https://www.senado.leg.br/doc", None, id="outro-dominio-do-senado"),
        pytest.param("", None, id="vazio"),
        # O carregador só exige `http(s)://` sem espaço; o `urlsplit` levanta `ValueError` aqui.
        pytest.param("https://[legis.senado.gov.br/doc", None, id="ipv6-malformado-sem-erro-500"),
    ],
)
def test_o_endereco_do_documento_so_sai_com_o_host_permitido(client, endereco, esperado):
    _processo(document_url=endereco)
    assert _ok(client)["processo"]["endereco_do_documento"] == esperado


# --- ordem ---------------------------------------------------------------------------------------


def _ordem(corpo):
    return [(item["data_hora"][11:16], item["codigo"]) for item in corpo["informes"]]


def test_ordem_por_data_e_hora_e_depois_pelo_codigo_do_informe(client):
    _processo()
    run = _run_dos_informes()
    dez = datetime(2026, 5, 7, 13, 0, tzinfo=UTC)  # 10:00 em Brasília
    nove = dez - timedelta(hours=1)
    _informe(run=run, step_id=30, occurred_at=dez)
    _informe(run=run, step_id=10, occurred_at=dez)
    _informe(run=run, step_id=50, occurred_at=nove)
    assert _ordem(_ok(client)) == [("09:00", 50), ("10:00", 10), ("10:00", 30)]


def test_o_codigo_do_informe_ordena_como_numero_e_nao_como_texto(client):
    _processo()
    run = _run_dos_informes()
    for codigo in (100, 9, 10):
        _informe(run=run, step_id=codigo)
    assert [item["codigo"] for item in _ok(client)["informes"]] == [9, 10, 100]


def test_a_funcao_de_ordem_desempata_pelo_codigo_sem_depender_do_banco():
    # Sem consulta: o Postgres devolve os informes pelo índice único (process_id, step_id), já em
    # ordem de código, e esconderia a falta do desempate nos testes por HTTP (a mutação "ordem só
    # por data e hora" sobreviveu a eles, Sessão 135m). O ADR 0038 (decisão 8) manda não contar
    # com a ordem do banco.
    passos = [SenateProcessStep(step_id=codigo, occurred_at=QUANDO) for codigo in (30, 10, 100, 9)]
    ordenados = sorted(passos, key=_senate_step_order)
    assert [passo.step_id for passo in ordenados] == [9, 10, 30, 100]


def test_os_90_informes_do_pior_caso_medido_saem_todos_sem_paginacao(client):
    _processo()
    run = _run_dos_informes()
    for codigo in range(1, 91):
        _informe(run=run, step_id=codigo)
    assert len(_ok(client)["informes"]) == 90


# --- o que entra e o que não entra ----------------------------------------------------------------


def test_informe_de_outro_processo_nao_aparece(client, com_informe):
    _processo(91273830)
    _informe(91273830, step_id=2)
    _informe(912738, step_id=3)
    assert [item["codigo"] for item in _ok(client)["informes"]] == [70001]


def test_processo_conhecido_sem_informe_devolve_lista_vazia_e_atribuicao_nula(client):
    _processo()
    corpo = _ok(client)
    assert corpo["informes"] == []
    assert corpo["atribuicao_dos_informes"] is None
    assert corpo["atribuicao_do_processo"] is not None


def test_processo_desconhecido_e_404_mesmo_com_informes(client, com_informe):
    _informe(777, step_id=5)
    resposta = client.get(f"{BASE}777/")
    assert resposta.status_code == 404
    assert resposta.json() == {"erro": "não encontrado"}


# --- votações que citam o processo ---------------------------------------------------------------
# A ligação é por `process_id`, na leitura e sem chave estrangeira (ADR 0029, decisão 5). A votação
# sai só com os campos da lista explícita: sem `ementa` (texto livre) e sem votos.


def test_a_votacao_do_processo_sai_com_os_valores_da_fonte(client):
    _processo()
    # A data é diferente da do padrão de `_votacao` (12/11): um valor igual passaria por constante.
    _votacao(7001, voted_on=date(2026, 9, 3), identification="PL 1234/2026", result="Aprovado")
    assert _ok(client)["votacoes"] == [
        {
            "codigo": 7001,
            "data": "2026-09-03",
            "identificacao": "PL 1234/2026",
            "resultado": "Aprovado",
            "secreta": False,
        }
    ]


def test_votacoes_da_mais_recente_para_a_mais_antiga_e_o_codigo_maior_desempata(client):
    _processo()
    _votacao(7001, voted_on=date(2026, 11, 10))
    _votacao(7003, voted_on=date(2026, 11, 12))
    _votacao(7002, voted_on=date(2026, 11, 12))
    _votacao(7004, voted_on=date(2026, 11, 11))
    assert [item["codigo"] for item in _ok(client)["votacoes"]] == [7003, 7002, 7004, 7001]


def test_votacao_de_outro_processo_nao_aparece(client):
    # Códigos vizinhos nos dois lados: um filtro por faixa ou por prefixo os traria.
    _processo()
    _votacao(7001)
    _votacao(7002, process_id=PROCESSO + 1)
    _votacao(7003, process_id=PROCESSO - 1)
    _votacao(7004, process_id=PROCESSO * 10)
    assert [item["codigo"] for item in _ok(client)["votacoes"]] == [7001]


def test_votacao_secreta_entra_com_a_marca_e_sem_nenhum_voto(client):
    _processo()
    _votacao(7001, secret=True)
    corpo = _ok(client)
    assert corpo["votacoes"][0]["secreta"] is True
    # A `ementa` é do processo (chave do próprio processo); a da votação não sai.
    assert set(corpo["votacoes"][0]) == CHAVES_VOTACAO_DO_PROCESSO
    assert not set(_todas_as_chaves(corpo)) & {"votos", "participacao"}


def test_processo_sem_votacao_devolve_lista_vazia_e_atribuicao_nula(client):
    _processo()
    corpo = _ok(client)
    assert corpo["votacoes"] == []
    assert corpo["atribuicao_das_votacoes"] is None
    assert corpo["atribuicao_do_processo"] is not None


def test_processo_desconhecido_e_404_mesmo_com_votacao_que_o_cita(client):
    _processo()
    _ok(client)  # controle: o processo conhecido responde 200
    _votacao(7001, process_id=777)
    assert client.get(f"{BASE}777/").status_code == 404


def test_com_informes_e_votacoes_cada_atribuicao_e_a_da_sua_propria_coleta(client):
    # Informes e votações juntos, de coletas diferentes: trocar uma atribuição pela outra cairia
    # por asserção, e não por erro de `None`.
    _processo()
    _informe(run=_run_dos_informes())
    _votacao(7001, run=_run_das_votacoes())
    corpo = _ok(client)
    assert (
        corpo["atribuicao_dos_informes"]["conjunto"]
        == "Informes legislativos dos processos do Senado"
    )
    assert corpo["atribuicao_dos_informes"]["coletado_em"] == COLETADO_DOS_INFORMES.isoformat()
    assert corpo["atribuicao_das_votacoes"]["conjunto"] == "Votações do Senado"
    assert corpo["atribuicao_das_votacoes"]["coletado_em"] == COLETADO_DAS_VOTACOES.isoformat()


def test_a_atribuicao_das_votacoes_e_a_da_coleta_mais_recente_entre_elas(client):
    _processo()
    antiga = _run_das_votacoes(COLETADO_DAS_VOTACOES - timedelta(days=2))
    recente = _run_das_votacoes(COLETADO_DAS_VOTACOES)
    _votacao(7001, run=antiga)
    _votacao(7002, run=recente)
    _votacao(7003, run=antiga)
    atribuicao = _ok(client)["atribuicao_das_votacoes"]
    assert atribuicao["conjunto"] == "Votações do Senado"
    assert atribuicao["url_origem"] == URL_DAS_VOTACOES
    assert atribuicao["coletado_em"] == COLETADO_DAS_VOTACOES.isoformat()


# --- atribuição ----------------------------------------------------------------------------------


def test_a_atribuicao_do_processo_e_a_da_execucao_que_o_viu(client, com_informe):
    atribuicao = _ok(client)["atribuicao_do_processo"]
    assert atribuicao["conjunto"] == "Processos do Senado citados pelas votações"
    assert atribuicao["url_origem"] == URL_DO_PROCESSO
    assert atribuicao["coletado_em"] == COLETADO_DO_PROCESSO.isoformat()
    assert atribuicao["licenca"] == {"id": None, "url": None}


def test_a_atribuicao_dos_informes_e_a_da_coleta_mais_recente_entre_eles(client):
    _processo()
    antiga = _run_dos_informes(COLETADO_DOS_INFORMES - timedelta(days=2))
    recente = _run_dos_informes(COLETADO_DOS_INFORMES)
    _informe(run=antiga, step_id=1)
    _informe(run=recente, step_id=2)
    _informe(run=antiga, step_id=3)
    atribuicao = _ok(client)["atribuicao_dos_informes"]
    assert atribuicao["conjunto"] == "Informes legislativos dos processos do Senado"
    assert atribuicao["url_origem"] == URL_DOS_INFORMES
    assert atribuicao["coletado_em"] == COLETADO_DOS_INFORMES.isoformat()


# --- a rota --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "id_",
    [
        "0",
        "01",
        "abc",
        "1x",
        "-1",
        "٩١٢٧٣٨٣",
        "9١٢٧٣٨٣",  # 1º dígito latino e o resto árabe: o `int()` o leria como 9127383
        "1234567890",
        "2147483648",
        "99999999999999",
    ],
)
def test_id_que_nao_e_valido_e_404_sem_consultar_o_banco(
    client, com_informe, id_, django_assert_num_queries
):
    _ok(client)  # controle: a rota existe
    with django_assert_num_queries(0):
        resposta = client.get(f"{BASE}{id_}/")
    assert resposta.status_code == 404


def test_o_maior_codigo_de_9_digitos_e_aceito_pela_rota(client):
    _processo(999999999)
    assert _ok(client, 999999999)["processo"]["codigo"] == 999999999


@pytest.mark.parametrize("metodo", ["post", "put", "patch", "delete"])
def test_so_leitura_os_outros_metodos_sao_405(client, com_informe, metodo):
    _ok(client)  # controle
    assert getattr(client, metodo)(f"{BASE}{PROCESSO}/").status_code == 405


def test_o_detalhe_custa_tres_consultas_mesmo_com_muitos_informes_e_votacoes(
    client, django_assert_num_queries
):
    _processo()
    run = _run_dos_informes()
    for codigo in range(1, 91):
        _informe(run=run, step_id=codigo)
    run_das_votacoes = _run_das_votacoes()
    for codigo in range(7001, 7021):
        _votacao(codigo, run=run_das_votacoes)
    _ok(client)  # controle (e aquece o que o Django guarda em cache)
    # o processo com a atribuição, os informes com a atribuição e as votações com a atribuição
    # (sem N+1)
    with django_assert_num_queries(3):
        client.get(f"{BASE}{PROCESSO}/")


def test_processo_desconhecido_custa_uma_consulta(client, com_informe, django_assert_num_queries):
    _ok(client)  # controle
    with django_assert_num_queries(1):
        client.get(f"{BASE}777/")
