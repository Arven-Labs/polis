"""Atalho de busca por identificação: `PL 1234/2024` (PRD §15, "Busca inicial"; ADR 0040 e 0041).

`GET /internal/v1/busca/proposicoes/?q=<texto>` acha as proposições da Câmara e os processos do
Senado pela sigla, o número e, se vier, o ano. É um atalho: não busca em texto livre nem na ementa
(P-24 e P-16), e só reconhece a forma `SIGLA NÚMERO` ou `SIGLA NÚMERO/ANO`. Outro texto devolve 200
com as duas listas vazias (a tela de busca de pessoas manda nomes pela mesma rota de entrada), nunca
400. Dados sintéticos. Os testes de "vazio" pedem antes um controle: a mesma rota acha algo com uma
consulta válida, senão uma rota que nada devolve passaria por "recusa esperada".
"""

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
    "atribuicao_das_proposicoes",
    "atribuicao_dos_processos",
}
# Sem `ementa` (ADR 0038, decisão 2, e ADR 0040): as mesmas chaves das listas.
CHAVES_PROPOSICAO = {"id_camara", "titulo", "tipo", "numero", "ano"}
CHAVES_PROCESSO = {"codigo", "identificacao", "tipo", "data_de_apresentacao"}
CHAVES_ATRIBUICAO = {"fonte", "conjunto", "coletado_em", "url_origem", "licenca"}


def _run_da_camara(started_at=COLETADO_CAMARA):
    source, _ = Source.objects.get_or_create(
        slug="camara",
        defaults={
            "name": "Câmara dos Deputados: Dados Abertos",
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
            "name": "Senado Federal: Dados Abertos Legislativos",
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
    """Câmara: PL 100/2024, PL 100/2025, PL 10/2024, PLC 100/2024, PL 100 sem ano.
    Senado: PEC 1/2026, PEC 12/2026, REQ 1/2026 - CDIR, R.S 1/2026, PEC 1/2025."""
    _proposicao(run_camara, 1, "PL", 100, 2024)
    _proposicao(run_camara, 2, "PL", 100, 2025)
    _proposicao(run_camara, 3, "PL", 10, 2024)
    _proposicao(run_camara, 4, "PLC", 100, 2024)
    _proposicao(run_camara, 5, "PL", 100, None)
    _processo(run_senado, 11, "PEC 1/2026", date(2026, 3, 1))
    _processo(run_senado, 12, "PEC 12/2026", date(2026, 3, 2))
    _processo(run_senado, 13, "REQ 1/2026 - CDIR", date(2026, 3, 3))
    _processo(run_senado, 14, "R.S 1/2026", date(2026, 3, 4))
    _processo(run_senado, 15, "PEC 1/2025", date(2025, 3, 5))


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
    "texto", ["pl 100/2024", "Pl 100/2024", "  PL 100/2024  ", "PL 100 / 2024"]
)
def test_ignora_caixa_e_espacos_ao_redor(client, acervo, texto):
    assert _ids(_buscar(client, texto)) == [1]


def test_sem_ano_acha_todos_os_anos_do_ano_mais_novo_ao_mais_velho_e_sem_ano_por_ultimo(
    client, acervo
):
    assert _ids(_buscar(client, "PL 100")) == [2, 1, 5]


def test_o_ano_e_exato(client, acervo):
    assert _ids(_buscar(client, "PL 100/2025")) == [2]
    assert _ids(_buscar(client, "PL 100/2023")) == []


def test_o_numero_e_inteiro_nao_um_prefixo(client, acervo):
    assert _ids(_buscar(client, "PL 10/2024")) == [3]
    assert 1 not in _ids(_buscar(client, "PL 10"))


def test_a_sigla_e_inteira_nao_um_prefixo(client, acervo):
    assert _ids(_buscar(client, "PLC 100/2024")) == [4]
    assert 4 not in _ids(_buscar(client, "PL 100/2024"))


def test_o_numero_zero_e_aceito(client, run_camara):
    _proposicao(run_camara, 9, "PL", 0, 2024)
    assert _ids(_buscar(client, "PL 0/2024")) == [9]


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


# --- As duas fontes juntas -----------------------------------------------------------------------


def test_as_duas_fontes_na_mesma_resposta(client, run_camara, run_senado):
    _proposicao(run_camara, 1, "PL", 7, 2026)
    _processo(run_senado, 21, "PL 7/2026")
    corpo = _buscar(client, "PL 7/2026")
    assert _ids(corpo) == [1]
    assert _codigos(corpo) == [21]


def test_a_atribuicao_e_de_cada_fonte_e_nula_sem_resultado(client, run_camara, run_senado):
    _proposicao(run_camara, 1, "PL", 7, 2026)
    corpo = _buscar(client, "PL 7/2026")
    assert corpo["atribuicao_dos_processos"] is None
    assert set(corpo["atribuicao_das_proposicoes"]) == CHAVES_ATRIBUICAO
    assert corpo["atribuicao_das_proposicoes"]["fonte"] == "Câmara dos Deputados: Dados Abertos"


def test_a_atribuicao_e_a_da_coleta_mais_recente_dos_resultados(client, run_camara):
    nova = _run_da_camara(started_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC))
    _proposicao(run_camara, 1, "PL", 7, 2026)
    _proposicao(nova, 2, "PL", 7, 2025)
    atribuicao = _buscar(client, "PL 7")["atribuicao_das_proposicoes"]
    assert datetime.fromisoformat(atribuicao["coletado_em"]) == nova.started_at


# --- O que não é identificação -------------------------------------------------------------------

NAO_E_IDENTIFICACAO = [
    "",
    "Maria Silva",
    "PL",
    "1234",
    "PL 12345678901",
    "PL 01",
    "PL 1/24",
    "PL 1/20244",
    "PL 1/2024/x",
    "PL\n100/2024",
    "PL 100/2024\n",
    "PL\t100",
    "PL 100/２０２４",
    "P_ 100/2024",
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
            achados[texto] = corpo
    assert achados == {}


def test_sem_o_parametro_q_da_200_vazio(client, acervo):
    assert _buscar(client, "PL 100/2024")["proposicoes"], "controle: a rota acha algo"
    resposta = client.get(BUSCA)
    assert resposta.status_code == 200
    assert resposta.json() == {
        "proposicoes": [],
        "processos": [],
        "atribuicao_das_proposicoes": None,
        "atribuicao_dos_processos": None,
    }


def test_o_nul_na_consulta_nao_quebra(client, acervo):
    assert _buscar(client, "PL 100/2024")["proposicoes"], "controle: a rota acha algo"
    assert client.get(BUSCA, {"q": "PL 100\x00/2024"}).status_code == 200


# --- Limite e custo ------------------------------------------------------------------------------


def test_devolve_no_maximo_20_de_cada_fonte_os_mais_novos(client, run_camara, run_senado):
    for deslocamento in range(25):
        ano = 2000 + deslocamento
        _proposicao(run_camara, 100 + deslocamento, "PL", 5, ano)
        _processo(run_senado, 200 + deslocamento, f"PL 5/{ano}", date(ano, 1, 1))
    corpo = _buscar(client, "PL 5")
    assert [p["ano"] for p in corpo["proposicoes"]] == list(range(2024, 2004, -1))
    assert len(corpo["processos"]) == 20
    assert _codigos(corpo)[0] == 224


def test_custa_duas_consultas_com_e_sem_resultado(client, acervo, django_assert_num_queries):
    _buscar(client, "PL 100/2024")  # controle
    with django_assert_num_queries(2):
        client.get(BUSCA, {"q": "PL 100/2024"})
    with django_assert_num_queries(0):
        client.get(BUSCA, {"q": "Maria Silva"})


def test_a_consulta_so_traz_as_colunas_que_a_resposta_usa(client, acervo):
    with CaptureQueriesContext(connection) as consultas:
        corpo = _buscar(client, "PL 100/2024")
    assert corpo["proposicoes"]
    sql = " ".join(q["sql"] for q in consultas)
    assert '"ementa"' not in sql and '"summary"' not in sql
