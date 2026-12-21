"""Atalho de busca por identificação: `PL 1234/2024` (PRD §15; ADR 0040, 0041 e 0042).

`GET /internal/v1/busca/proposicoes/?q=<texto>` acha as proposições da Câmara e os processos do
Senado pela sigla, o número e, se vier, o ano. É um atalho: não busca em texto livre nem na ementa
(P-24 e P-16), e só reconhece a forma `SIGLA NÚMERO` ou `SIGLA NÚMERO/ANO`. Outro texto devolve 200
com as duas listas vazias (a tela de busca de pessoas manda nomes pela mesma rota de entrada), nunca
400. Dados sintéticos. Os testes de "vazio" pedem antes um controle (a mesma rota acha algo com uma
consulta válida) e o acervo traz, para cada regra do formato, uma linha que a entrada recusada
acharia se a regra fosse afrouxada: sem isso, o vazio é só "não há dado".
"""

import re
from datetime import UTC, date, datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.legislature.models import CamaraProposition, SenateProcess
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

BUSCA = "/internal/v1/busca/proposicoes/"
COLETADO_CAMARA = datetime(2026, 11, 26, 8, 0, tzinfo=UTC)
COLETADO_SENADO = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)

CHAVES = {
    "proposicoes",
    "processos",
    "proposicoes_truncado",
    "processos_truncado",
    "atribuicao_das_proposicoes",
    "atribuicao_dos_processos",
}
# Sem `ementa` (ADR 0038, decisão 2, e ADR 0040): as mesmas chaves das listas.
CHAVES_PROPOSICAO = {"id_camara", "titulo", "tipo", "numero", "ano"}
CHAVES_PROCESSO = {"codigo", "identificacao", "tipo", "data_de_apresentacao"}
CHAVES_ATRIBUICAO = {"fonte", "conjunto", "coletado_em", "url_origem", "licenca"}

NOME_CAMARA = "Câmara dos Deputados: Dados Abertos"
NOME_SENADO = "Senado Federal: Dados Abertos Legislativos"


def _run_da_camara(started_at=COLETADO_CAMARA):
    source, _ = Source.objects.get_or_create(
        slug="camara",
        defaults={
            "name": NOME_CAMARA,
            "institution": "Câmara dos Deputados",
            "official_url": "https://example.org",
            "access_type": Source.AccessType.FILE,
        },
    )
    dataset, _ = Dataset.objects.get_or_create(
        source=source,
        slug="votacoes-proposicoes-2026",
        defaults={
            "name": "Proposições das votações da Câmara (2026)",
            "url": "https://example.org/votacoesProposicoes-2026.csv",
            "format": Dataset.Format.CSV,
            "license_basis": Dataset.LicenseBasis.OWNER_DECISION,
            "license_justification": "Decisão do dono de teste.",
        },
    )
    return IngestionRun.objects.create(
        dataset=dataset, source_url=dataset.url, started_at=started_at
    )


def _run_do_senado(started_at=COLETADO_SENADO):
    source, _ = Source.objects.get_or_create(
        slug="senado",
        defaults={
            "name": NOME_SENADO,
            "institution": "Senado Federal",
            "official_url": "https://example.org",
            "access_type": Source.AccessType.API,
        },
    )
    dataset, _ = Dataset.objects.get_or_create(
        source=source,
        slug="processos",
        defaults={
            "name": "Processos do Senado citados por votações",
            "url": "https://example.org/dadosabertos/processo?idProcesso=1",
            "format": Dataset.Format.JSON_SENADO_PROCESS,
            "license_basis": Dataset.LicenseBasis.OWNER_DECISION,
            "license_justification": "Decisão do dono de teste.",
        },
    )
    return IngestionRun.objects.create(
        dataset=dataset, source_url=dataset.url, started_at=started_at
    )


@pytest.fixture
def run_camara():
    return _run_da_camara()


@pytest.fixture
def run_senado():
    return _run_do_senado()


def _proposicao(run, camara_id, tipo="PL", numero=100, ano=2024):
    return CamaraProposition.objects.create(
        camara_id=camara_id,
        title=f"{tipo} {numero}/{ano}" if ano else f"{tipo} {numero}",
        type_acronym=tipo,
        number=numero,
        year=ano,
        ementa="Ementa de teste.",
        ingestion_run=run,
    )


def _processo(run, process_id, identificacao, apresentado=date(2026, 3, 1)):
    return SenateProcess.objects.create(
        process_id=process_id,
        matter_id=process_id + 100000,
        identification=identificacao,
        summary="Ementa de teste.",
        document_type="Projeto de Lei",
        presented_on=apresentado,
        situation="Em tramitação",
        ingestion_run=run,
    )


def _buscar(client, texto):
    resposta = client.get(BUSCA, {"q": texto})
    assert resposta.status_code == 200, f"esperava 200 para {texto!r}"
    return resposta.json()


def _ids(corpo):
    return [p["id_camara"] for p in corpo["proposicoes"]]


def _codigos(corpo):
    return [p["codigo"] for p in corpo["processos"]]


@pytest.fixture
def acervo(run_camara, run_senado):
    """Câmara: PL 100/2024, PL 100/2025, PL 10/2024, PLC 100/2024, PL 100 sem ano, PL 1/2024 e,
    como sentinelas das regras do formato, PL 1/24 (ano 24), PL 1/20244 (ano de 5 dígitos) e
    PL 1234567890/2024 (número de 10 dígitos) e PL 999999999/2024 (o maior número aceito).
    Senado: PEC 1/2026, PEC 12/2026, REQ 1/2026 - CDIR, R.S 1/2026, PEC 1/2025, PL 1/2026 e
    PLC 1/2026."""
    _proposicao(run_camara, 1, "PL", 100, 2024)
    _proposicao(run_camara, 2, "PL", 100, 2025)
    _proposicao(run_camara, 3, "PL", 10, 2024)
    _proposicao(run_camara, 4, "PLC", 100, 2024)
    _proposicao(run_camara, 5, "PL", 100, None)
    _proposicao(run_camara, 6, "PL", 1, 2024)
    _proposicao(run_camara, 7, "PL", 1, 24)
    _proposicao(run_camara, 8, "PL", 1, 20244)
    _proposicao(run_camara, 9, "PL", 1234567890, 2024)
    _proposicao(run_camara, 10, "PL", 999999999, 2024)
    _processo(run_senado, 11, "PEC 1/2026", date(2026, 3, 1))
    _processo(run_senado, 12, "PEC 12/2026", date(2026, 3, 2))
    _processo(run_senado, 13, "REQ 1/2026 - CDIR", date(2026, 3, 3))
    _processo(run_senado, 14, "R.S 1/2026", date(2026, 3, 4))
    _processo(run_senado, 15, "PEC 1/2025", date(2025, 3, 5))
    _processo(run_senado, 16, "PL 1/2026", date(2026, 3, 6))
    _processo(run_senado, 17, "PLC 1/2026", date(2026, 3, 7))


# --- Forma e chaves ------------------------------------------------------------------------------


def test_so_com_as_chaves_explicitas_e_sem_ementa(client, acervo):
    corpo = _buscar(client, "PL 100/2024")
    assert set(corpo) == CHAVES
    assert corpo["proposicoes"], "controle: a busca válida acha a proposição"
    assert all(set(p) == CHAVES_PROPOSICAO for p in corpo["proposicoes"])
    corpo = _buscar(client, "PEC 1/2026")
    assert corpo["processos"], "controle: a busca válida acha o processo"
    assert all(set(p) == CHAVES_PROCESSO for p in corpo["processos"])
    assert set(corpo["atribuicao_dos_processos"]) == CHAVES_ATRIBUICAO


def test_so_leitura_aceita_get(client, acervo):
    _buscar(client, "PL 100/2024")  # controle: a rota existe
    assert client.post(BUSCA, {"q": "PL 100/2024"}).status_code == 405


# --- A Câmara ------------------------------------------------------------------------------------


def test_acha_a_proposicao_pela_sigla_numero_e_ano(client, acervo):
    corpo = _buscar(client, "PL 100/2024")
    assert _ids(corpo) == [1]
    assert corpo["proposicoes"][0] == {
        "id_camara": 1,
        "titulo": "PL 100/2024",
        "tipo": "PL",
        "numero": 100,
        "ano": 2024,
    }


@pytest.mark.parametrize(
    "texto",
    [
        "pl 100/2024",
        "Pl 100/2024",
        "  PL 100/2024  ",
        "\tPL 100/2024\t",
        "PL 100 / 2024",
        "PL 100/ 2024",
        "PL 100 /2024",
        "PL 100/2024",
        " PL 100/2024 ",
    ],
)
def test_ignora_caixa_espacos_e_espaco_nao_separavel(client, acervo, texto):
    assert _ids(_buscar(client, texto)) == [1]


@pytest.mark.parametrize("texto", ["PL 0100/2024", "PL 00100/2024", "pl 0000100 / 2024"])
def test_zero_a_esquerda_e_normalizado(client, acervo, texto):
    assert _ids(_buscar(client, texto)) == [1]


def test_sem_ano_acha_todos_os_anos_do_mais_novo_ao_mais_velho_e_sem_ano_por_ultimo(client, acervo):
    assert _ids(_buscar(client, "PL 100")) == [2, 1, 5]


def test_o_ano_e_exato(client, acervo):
    assert _ids(_buscar(client, "PL 100/2025")) == [2]
    assert _ids(_buscar(client, "PL 100/2023")) == []


def test_o_numero_e_inteiro_nao_um_prefixo(client, acervo):
    assert _ids(_buscar(client, "PL 10/2024")) == [3]
    assert _ids(_buscar(client, "PL 10")) == [3]


def test_a_sigla_e_inteira_nao_um_prefixo(client, acervo):
    assert _ids(_buscar(client, "PLC 100/2024")) == [4]
    assert _ids(_buscar(client, "PL 100/2024")) == [1]


def test_zero_a_esquerda_tambem_acha_no_senado(client, acervo):
    assert _codigos(_buscar(client, "PEC 01/2026")) == [11]
    assert _codigos(_buscar(client, "PEC 0001")) == [11, 15]


def test_o_maior_numero_aceito_tem_9_digitos(client, acervo):
    assert _ids(_buscar(client, "PL 999999999/2024")) == [10]
    # 10 dígitos (com o zero): recusado, não normalizado.
    assert _ids(_buscar(client, "PL 0999999999/2024")) == []


def test_o_numero_zero_e_aceito(client, run_camara):
    _proposicao(run_camara, 9, "PL", 0, 2024)
    assert _ids(_buscar(client, "PL 0/2024")) == [9]


def test_desempate_da_camara_e_o_maior_id_primeiro(client, run_camara):
    _proposicao(run_camara, 31, "PL", 9, 2020)
    _proposicao(run_camara, 32, "PL", 9, 2020)
    assert _ids(_buscar(client, "PL 9/2020")) == [32, 31]


# --- O Senado ------------------------------------------------------------------------------------


def test_acha_o_processo_pela_identificacao_e_nao_confunde_numeros(client, acervo):
    corpo = _buscar(client, "PEC 1/2026")
    assert _codigos(corpo) == [11]
    assert corpo["processos"][0] == {
        "codigo": 11,
        "identificacao": "PEC 1/2026",
        "tipo": "Projeto de Lei",
        "data_de_apresentacao": "2026-03-01",
    }


def test_sem_ano_acha_os_anos_pelo_mais_recente_e_nao_o_numero_maior(client, acervo):
    assert _codigos(_buscar(client, "PEC 1")) == [11, 15]


def test_identificacao_com_sufixo_casa_pela_sigla_numero_e_ano(client, acervo):
    assert _codigos(_buscar(client, "REQ 1/2026")) == [13]


def test_sigla_com_ponto(client, acervo):
    assert _codigos(_buscar(client, "R.S 1/2026")) == [14]
    assert _codigos(_buscar(client, "r.s 1")) == [14]


def test_o_ano_do_senado_e_o_do_texto_da_identificacao(client, acervo):
    assert _codigos(_buscar(client, "PEC 1/2025")) == [15]


def test_a_sigla_do_senado_e_inteira_nao_um_prefixo(client, acervo):
    assert _codigos(_buscar(client, "PL 1/2026")) == [16]
    assert _codigos(_buscar(client, "PLC 1/2026")) == [17]


def test_desempate_do_senado_e_a_data_e_depois_o_maior_codigo(client, run_senado):
    _processo(run_senado, 41, "PL 9/2020", date(2020, 5, 1))
    _processo(run_senado, 42, "PL 9/2020", date(2020, 5, 1))
    _processo(run_senado, 43, "PL 9/2020", date(2020, 6, 1))
    assert _codigos(_buscar(client, "PL 9/2020")) == [43, 42, 41]


# --- As duas fontes juntas -----------------------------------------------------------------------


def test_as_duas_fontes_na_mesma_resposta(client, run_camara, run_senado):
    _proposicao(run_camara, 1, "PL", 7, 2026)
    _processo(run_senado, 21, "PL 7/2026")
    corpo = _buscar(client, "PL 7/2026")
    assert _ids(corpo) == [1]
    assert _codigos(corpo) == [21]
    assert corpo["atribuicao_das_proposicoes"]["fonte"] == NOME_CAMARA
    assert corpo["atribuicao_dos_processos"]["fonte"] == NOME_SENADO


def test_a_atribuicao_e_nula_sem_resultado_da_fonte(client, run_camara, run_senado):
    _proposicao(run_camara, 1, "PL", 7, 2026)
    corpo = _buscar(client, "PL 7/2026")
    assert corpo["atribuicao_dos_processos"] is None
    assert set(corpo["atribuicao_das_proposicoes"]) == CHAVES_ATRIBUICAO


def test_a_atribuicao_da_camara_e_a_da_coleta_mais_recente_dos_resultados(client, run_camara):
    nova = _run_da_camara(started_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC))
    velha = _run_da_camara(started_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC))
    # Em ordem de ano: a do meio (COLETADO_CAMARA), a mais nova e a mais velha; a mais recente
    # fica no meio da lista, nem primeira nem última.
    _proposicao(run_camara, 1, "PL", 7, 2026)
    _proposicao(nova, 2, "PL", 7, 2025)
    _proposicao(velha, 3, "PL", 7, 2024)
    atribuicao = _buscar(client, "PL 7")["atribuicao_das_proposicoes"]
    assert datetime.fromisoformat(atribuicao["coletado_em"]) == nova.started_at


def test_a_atribuicao_cobre_so_os_itens_mostrados_nao_o_que_foi_cortado(client, run_camara):
    nova = _run_da_camara(started_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC))
    for i in range(20):  # os 20 mais novos (anos 2006 a 2025), da coleta comum
        _proposicao(run_camara, 100 + i, "PL", 5, 2006 + i)
    _proposicao(nova, 1, "PL", 5, 2000)  # o 21º (o mais velho): fica de fora, com a coleta nova
    corpo = _buscar(client, "PL 5")
    assert len(corpo["proposicoes"]) == 20 and corpo["proposicoes_truncado"] is True
    atribuicao = corpo["atribuicao_das_proposicoes"]
    assert datetime.fromisoformat(atribuicao["coletado_em"]) == run_camara.started_at


def test_a_atribuicao_do_senado_e_a_da_coleta_mais_recente_dos_resultados(client, run_senado):
    nova = _run_do_senado(started_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC))
    velha = _run_do_senado(started_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC))
    _processo(run_senado, 1, "PL 7/2026", date(2026, 3, 3))
    _processo(nova, 2, "PL 7/2025", date(2026, 3, 2))
    _processo(velha, 3, "PL 7/2024", date(2026, 3, 1))
    atribuicao = _buscar(client, "PL 7")["atribuicao_dos_processos"]
    assert datetime.fromisoformat(atribuicao["coletado_em"]) == nova.started_at
    assert atribuicao["fonte"] == NOME_SENADO


# --- O que não é identificação -------------------------------------------------------------------

# Os textos de número, ano, espaço e quebra de linha acharia uma linha do `acervo` se a regra que
# violam fosse afrouxada. Os de sigla ou número com `%`, `_` e letra de largura total NÃO provam o
# regex (o Django escapa o LIKE e `iexact` não casa largura total): só documentam o que não casa.
NAO_E_IDENTIFICACAO = [
    "PL 100/2024",
    "PL　100/2024",
    "PL 100 / 2025x",
    "1 100",
    "",
    "Maria Silva",
    "PL",
    "1234",
    "PL 1234567890/2024",  # número de 10 dígitos (existe PL 1234567890/2024 na Câmara)
    "PL 1/24",  # ano de 2 dígitos (existe PL 1/24)
    "PL 1/20244",  # ano de 5 dígitos (existe PL 1/20244)
    "PL 1/2024/x",
    "PL 1/",
    "PL\n100/2024",
    "PL 100/2024\n",
    "\nPL 100/2024",
    "PL\t100",
    "PL\r100",
    "PL\x0b100",
    "PL 100/２０２４",
    "ＰＬ 100/2024",
    "P_ 100/2024",
    "PE_ 1/2026",
    "P% 1/2026",
    "PL 1%",
    "PL %/2024",
    "%",
    "_",
    "PL 100/2024 PL 100/2024",
]


def test_texto_que_nao_e_identificacao_da_200_vazio_nunca_400(client, acervo):
    controle = _buscar(client, "PL 100/2024")
    assert controle["proposicoes"] and not controle["processos"], "controle: a rota acha algo"
    achados = {}
    for texto in NAO_E_IDENTIFICACAO:
        corpo = _buscar(client, texto)
        if corpo["proposicoes"] or corpo["processos"]:
            achados[texto] = (_ids(corpo), _codigos(corpo))
    assert achados == {}


@pytest.mark.parametrize(
    "valores",
    [["PL 100/2024", "PL 100/2024"], ["Maria", "PL 100/2024"], ["PL 100/2024", "Maria"]],
)
def test_q_repetido_da_200_vazio_sem_consulta_nao_vale_o_ultimo(
    client, acervo, django_assert_num_queries, valores
):
    assert _buscar(client, "PL 100/2024")["proposicoes"], "controle: a rota acha algo"

    with django_assert_num_queries(0):
        resposta = client.get(BUSCA, {"q": valores})

    assert resposta.status_code == 200
    assert resposta.json() == {
        "proposicoes": [],
        "processos": [],
        "proposicoes_truncado": False,
        "processos_truncado": False,
        "atribuicao_das_proposicoes": None,
        "atribuicao_dos_processos": None,
    }


def test_sem_o_parametro_q_da_200_vazio(client, acervo):
    assert _buscar(client, "PL 100/2024")["proposicoes"], "controle: a rota acha algo"
    resposta = client.get(BUSCA)
    assert resposta.status_code == 200
    assert resposta.json() == {
        "proposicoes": [],
        "processos": [],
        "proposicoes_truncado": False,
        "processos_truncado": False,
        "atribuicao_das_proposicoes": None,
        "atribuicao_dos_processos": None,
    }


# --- Limite e corte ------------------------------------------------------------------------------


def test_devolve_no_maximo_20_de_cada_fonte_os_mais_novos(client, run_camara, run_senado):
    # Os ids caem quando o ano sobe: ordenar só por id traria os mais velhos.
    for deslocamento in range(25):
        ano = 2000 + deslocamento
        _proposicao(run_camara, 1000 - deslocamento, "PL", 5, ano)
        _processo(run_senado, 2000 - deslocamento, f"PL 5/{ano}", date(ano, 1, 1))
    corpo = _buscar(client, "PL 5")
    assert [p["ano"] for p in corpo["proposicoes"]] == list(range(2024, 2004, -1))
    assert [p["data_de_apresentacao"][:4] for p in corpo["processos"]] == [
        str(ano) for ano in range(2024, 2004, -1)
    ]


@pytest.mark.parametrize(
    ("quantidade", "truncado"), [(19, False), (20, False), (21, True), (25, True)]
)
def test_diz_quando_cortou_em_20_e_so_a_fonte_que_cortou(
    client, run_camara, run_senado, quantidade, truncado
):
    for i in range(quantidade):
        _proposicao(run_camara, 100 + i, "PL", 5, 2000 + i)
    _processo(run_senado, 1, "PL 5/2000")
    corpo = _buscar(client, "PL 5")
    assert len(corpo["proposicoes"]) == min(quantidade, 20)
    assert corpo["proposicoes_truncado"] is truncado
    assert corpo["processos_truncado"] is False


@pytest.mark.parametrize(
    ("quantidade", "truncado"), [(19, False), (20, False), (21, True), (25, True)]
)
def test_diz_quando_o_senado_cortou_em_20(client, run_camara, run_senado, quantidade, truncado):
    for i in range(quantidade):
        _processo(run_senado, 100 + i, f"REQ 1/2026 - ENTE {i}", date(2026, 1, 1))
    _proposicao(run_camara, 1, "REQ", 1, 2026)
    corpo = _buscar(client, "REQ 1/2026")
    assert len(corpo["processos"]) == min(quantidade, 20)
    assert corpo["processos_truncado"] is truncado
    assert corpo["proposicoes_truncado"] is False


# --- Custo ---------------------------------------------------------------------------------------


def test_custa_duas_consultas_com_e_sem_achado_e_nenhuma_sem_a_forma(
    client, acervo, django_assert_num_queries
):
    _processo(_run_do_senado(), 51, "PL 100/2024")  # a mesma entrada acha nas duas fontes
    corpo = _buscar(client, "PL 100/2024")  # controle: as duas fontes têm linha
    assert corpo["proposicoes"] and corpo["processos"]
    with django_assert_num_queries(2):
        client.get(BUSCA, {"q": "PL 100/2024"})
    with django_assert_num_queries(2):
        client.get(BUSCA, {"q": "PL 999/2024"})  # forma válida, nada achado
    with django_assert_num_queries(0):
        client.get(BUSCA, {"q": "Maria Silva"})


def _colunas_por_tabela(sql):
    selecionadas = sql.split(" FROM ")[0]
    return set(re.findall(r'"(\w+)"\."(\w+)"', selecionadas))


COLUNAS_DA_COLETA = {
    ("sources_ingestionrun", "id"),
    ("sources_ingestionrun", "started_at"),
    ("sources_ingestionrun", "source_url"),
    ("sources_ingestionrun", "dataset_id"),
    ("sources_dataset", "id"),
    ("sources_dataset", "name"),
    ("sources_dataset", "license_id"),
    ("sources_dataset", "license_url"),
    ("sources_dataset", "source_id"),
    ("sources_source", "id"),
    ("sources_source", "name"),
}


def test_a_consulta_traz_exatamente_as_colunas_que_a_resposta_usa(client, acervo):
    _processo(_run_do_senado(), 51, "PL 100/2024")
    with CaptureQueriesContext(connection) as consultas:
        corpo = _buscar(client, "PL 100/2024")
    assert corpo["proposicoes"] and corpo["processos"], "controle: as duas fontes têm linha"
    por_tabela = {}
    for q in consultas:
        for tabela in ("legislature_camaraproposition", "legislature_senateprocess"):
            if f'FROM "{tabela}"' in q["sql"]:
                por_tabela[tabela] = _colunas_por_tabela(q["sql"])
    assert por_tabela == {
        "legislature_camaraproposition": COLUNAS_DA_COLETA
        | {
            ("legislature_camaraproposition", "id"),
            ("legislature_camaraproposition", "camara_id"),
            ("legislature_camaraproposition", "title"),
            ("legislature_camaraproposition", "type_acronym"),
            ("legislature_camaraproposition", "number"),
            ("legislature_camaraproposition", "year"),
            ("legislature_camaraproposition", "ingestion_run_id"),
        },
        "legislature_senateprocess": COLUNAS_DA_COLETA
        | {
            ("legislature_senateprocess", "id"),
            ("legislature_senateprocess", "process_id"),
            ("legislature_senateprocess", "identification"),
            ("legislature_senateprocess", "document_type"),
            ("legislature_senateprocess", "presented_on"),
            ("legislature_senateprocess", "ingestion_run_id"),
        },
    }
