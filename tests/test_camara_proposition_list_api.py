"""Lista pública das proposições da Câmara (ADR 0040; molde da lista de votações, ADR 0032).

`GET /internal/v1/camara/proposicoes/` (lista paginada, 50 por página, `PROPOSITIONS_PER_PAGE` em
`apps/legislature/views.py`) com os filtros `tipo`, `ano` e `numero`. A lista só tem o que uma
votação coletada cita (`CamaraProposition`, `apps/legislature/models.py`): não é o universo das
proposições da Câmara. Dados sintéticos. Filtro fora do padrão dá 400, nunca é ignorado em silêncio
(`?ano=24` devolvendo tudo pareceria um filtro que funcionou). Os testes de 400 pedem antes um 200
de controle: sem isso, uma rota que não existe passaria por "erro esperado".
"""

import re
from datetime import UTC, datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.legislature.models import CamaraProposition
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

LISTA = "/internal/v1/camara/proposicoes/"
COLETADO_EM = datetime(2026, 11, 26, 8, 0, tzinfo=UTC)
URL_ORIGEM = "https://example.org/arquivos/votacoesProposicoes/csv/votacoesProposicoes-2026.csv"

CHAVES_LISTA = {"proposicoes", "pagina", "total_paginas", "atribuicao"}
# Sem `ementa`: o texto da fonte é longo e não entra numa lista de 50 linhas (ADR 0040).
CHAVES_ITEM = {"id_camara", "titulo", "tipo", "numero", "ano"}
CHAVES_ATRIBUICAO = {"fonte", "conjunto", "coletado_em", "url_origem", "licenca"}


def _criar_run(started_at=COLETADO_EM):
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
            "url": URL_ORIGEM,
            "format": Dataset.Format.CSV,
            "license_basis": Dataset.LicenseBasis.OWNER_DECISION,
            "license_justification": "Decisão do dono de teste.",
        },
    )
    return IngestionRun.objects.create(
        dataset=dataset, source_url=dataset.url, started_at=started_at
    )


@pytest.fixture
def run():
    return _criar_run()


def _proposicao(run, camara_id, tipo="PL", numero=None, ano=2026, **extra):
    numero = camara_id if numero is None else numero
    campos = {
        "camara_id": camara_id,
        "title": f"{tipo} {numero}/{ano}" if ano else f"{tipo} {numero}",
        "type_acronym": tipo,
        "number": numero,
        "year": ano,
        "ementa": "Ementa de teste.",
        "ingestion_run": run,
        **extra,
    }
    return CamaraProposition.objects.create(**campos)


def _ok(client, url, **parametros):
    resposta = client.get(url, parametros)
    assert resposta.status_code == 200, f"controle: esperava 200 em {url} {parametros}"
    return resposta.json()


def _ids(corpo):
    return [p["id_camara"] for p in corpo["proposicoes"]]


@pytest.fixture
def acervo(run):
    """PL 100/2024, PL 100/2025, PEC 100/2024, PL 200/2024 e REQ 7/2024, ids distintos."""
    _proposicao(run, 1, "PL", 100, 2024)
    _proposicao(run, 2, "PL", 100, 2025)
    _proposicao(run, 3, "PEC", 100, 2024)
    _proposicao(run, 4, "PL", 200, 2024)
    _proposicao(run, 5, "REQ", 7, 2024)


# --- Forma e ordem -------------------------------------------------------------------------------


def test_lista_so_com_as_chaves_explicitas(client, acervo):
    corpo = _ok(client, LISTA)

    assert set(corpo) == CHAVES_LISTA
    assert all(set(item) == CHAVES_ITEM for item in corpo["proposicoes"])
    assert set(corpo["atribuicao"]) == CHAVES_ATRIBUICAO


def test_item_da_lista_com_os_campos_da_fonte(client, run):
    _proposicao(run, 2651254, "PL", 11, 2003, title="PL 11/2003")

    assert _ok(client, LISTA)["proposicoes"] == [
        {"id_camara": 2651254, "titulo": "PL 11/2003", "tipo": "PL", "numero": 11, "ano": 2003}
    ]


def test_ordem_ano_numero_e_id_decrescentes_e_sem_ano_por_ultimo(client, run):
    _proposicao(run, 10, "PL", 5, 2024)
    _proposicao(run, 11, "PL", 9, 2024)
    _proposicao(run, 12, "PL", 9, 2025)
    _proposicao(run, 13, "PEC", 9, 2024)  # mesmo ano e número da 11: o id maior vem antes
    _proposicao(run, 14, "PL", 99, None)  # sem ano (a fonte não informa): depois de todas
    _proposicao(run, 15, "PL", 1, None)

    assert _ids(_ok(client, LISTA)) == [12, 13, 11, 10, 14, 15]


def test_lista_pagina_de_50_em_50(client, run):
    for numero in range(1, 52):  # 51 proposições do mesmo ano, números 1 a 51
        _proposicao(run, numero, "PL", numero, 2026)

    primeira = _ok(client, LISTA)
    segunda = _ok(client, LISTA, pagina="2")

    assert (primeira["pagina"], primeira["total_paginas"]) == (1, 2)
    assert len(primeira["proposicoes"]) == 50
    assert primeira["proposicoes"][0]["numero"] == 51  # a mais nova
    assert _ids(segunda) == [1]  # a mais antiga
    assert segunda["pagina"] == 2


def test_pagina_alem_da_ultima_devolve_lista_vazia(client, acervo):
    corpo = _ok(client, LISTA, pagina="9")

    assert corpo["proposicoes"] == []
    assert (corpo["pagina"], corpo["total_paginas"]) == (9, 1)


def test_sem_nenhuma_proposicao_lista_vazia_e_sem_atribuicao(client, run):
    corpo = _ok(client, LISTA)

    assert corpo == {"proposicoes": [], "pagina": 1, "total_paginas": 0, "atribuicao": None}


@pytest.mark.parametrize(
    "pagina", ["0", "-1", "abc", "1.5", "12345", "", " 2", "00", "01", "0001", "09", "007"]
)
def test_pagina_malformada_da_400(client, acervo, pagina):
    _ok(client, LISTA)  # controle

    resposta = client.get(LISTA, {"pagina": pagina})

    assert resposta.status_code == 400
    assert resposta.json() == {"erro": "página inválida"}


@pytest.mark.parametrize("pagina", ["1", "2", "9999"])
def test_pagina_na_forma_canonica_segue_valida(client, acervo, pagina):
    assert _ok(client, LISTA, pagina=pagina)["pagina"] == int(pagina)


def test_atribuicao_da_lista_e_a_da_coleta_mais_recente_da_pagina(client, run):
    nova = _criar_run(started_at=datetime(2026, 11, 27, 9, 0, tzinfo=UTC))
    _proposicao(run, 1, "PL", 1, 2026)
    _proposicao(nova, 2, "PL", 2, 2025)  # mais antiga, mas vista pela coleta mais nova

    atribuicao = _ok(client, LISTA)["atribuicao"]

    assert datetime.fromisoformat(atribuicao["coletado_em"]) == nova.started_at


def test_a_lista_custa_duas_consultas_com_e_sem_filtro(client, run, django_assert_num_queries):
    for numero in range(1, 30):
        _proposicao(run, numero, "PL" if numero % 2 else "PEC", numero, 2024)
    _ok(client, LISTA)  # controle

    # a contagem e a página; a atribuição vem do `select_related` da própria página
    with django_assert_num_queries(2):
        client.get(LISTA)
    with django_assert_num_queries(2):
        client.get(LISTA, {"tipo": "PL", "ano": "2024", "numero": "5"})


def test_a_consulta_da_pagina_so_traz_as_colunas_que_a_lista_e_a_atribuicao_usam(client, run):
    """O `Sort` da página roda sobre a linha já juntada (Sessão 191: 7.445 bytes, em disco).

    O conjunto de colunas do `SELECT` da página é o contrato do `only`: as que a lista e
    `_attribution` leem, mais as chaves (pk e FKs) da junção. Uma coluna a mais (inclusive uma
    larga que ninguém usa, como `dropped_columns`) falha aqui.
    """
    _proposicao(run, 1, "PL", 1, 2026)
    _ok(client, LISTA)  # controle: a lista e a atribuição existem
    with CaptureQueriesContext(connection) as consultas:
        corpo = _ok(client, LISTA)
    assert corpo["proposicoes"] and corpo["atribuicao"]["fonte"]

    paginas = [
        q["sql"]
        for q in consultas
        if "legislature_camaraproposition" in q["sql"] and "COUNT(" not in q["sql"]
    ]
    assert len(paginas) == 1
    selecionadas = paginas[0].split(" FROM ")[0]
    colunas = set(re.findall(r'"(\w+)"\."(\w+)"', selecionadas))
    assert colunas == {
        ("legislature_camaraproposition", "id"),
        ("legislature_camaraproposition", "camara_id"),
        ("legislature_camaraproposition", "title"),
        ("legislature_camaraproposition", "type_acronym"),
        ("legislature_camaraproposition", "number"),
        ("legislature_camaraproposition", "year"),
        ("legislature_camaraproposition", "ingestion_run_id"),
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


# --- Filtros -------------------------------------------------------------------------------------


@pytest.mark.parametrize("tipo", ["PL", "pl", "Pl"])
def test_filtro_de_tipo_ignora_a_caixa(client, acervo, tipo):
    assert sorted(_ids(_ok(client, LISTA, tipo=tipo))) == [1, 2, 4]


def test_filtro_de_tipo_e_a_sigla_inteira_nao_um_prefixo(client, acervo):
    assert _ids(_ok(client, LISTA, tipo="PEC")) == [3]  # premissa: a sigla inteira acha
    assert _ok(client, LISTA, tipo="P")["proposicoes"] == []
    assert _ok(client, LISTA, tipo="PE")["proposicoes"] == []


def test_filtro_de_tipo_acha_sigla_com_hifen_e_digito(client, run):
    _proposicao(run, 1, "SBT-A", 3, 2024)
    _proposicao(run, 2, "PL", 3, 2024)

    assert _ids(_ok(client, LISTA, tipo="sbt-a")) == [1]


def test_filtro_de_ano(client, acervo):
    assert sorted(_ids(_ok(client, LISTA, ano="2024"))) == [1, 3, 4, 5]


def test_filtro_de_numero(client, acervo):
    assert sorted(_ids(_ok(client, LISTA, numero="100"))) == [1, 2, 3]


def test_filtros_combinam_por_e_nao_por_ou(client, acervo):
    # PL 100/2024 é a única que casa os três; cada par sozinho casaria outras
    assert _ids(_ok(client, LISTA, tipo="PL", ano="2024", numero="100")) == [1]
    assert sorted(_ids(_ok(client, LISTA, tipo="PL", ano="2024"))) == [1, 4]
    assert sorted(_ids(_ok(client, LISTA, ano="2024", numero="100"))) == [1, 3]
    assert sorted(_ids(_ok(client, LISTA, tipo="PL", numero="100"))) == [1, 2]


def test_proposicao_sem_ano_nao_casa_filtro_de_ano(client, run):
    _proposicao(run, 1, "PL", 100, None)
    _proposicao(run, 2, "PL", 100, 2024)

    assert _ids(_ok(client, LISTA, ano="2024")) == [2]
    assert sorted(_ids(_ok(client, LISTA, numero="100"))) == [1, 2]  # sem ano segue na lista


def test_total_de_paginas_conta_so_as_filtradas(client, run):
    for numero in range(1, 52):
        _proposicao(run, numero, "PL", numero, 2026)
    _proposicao(run, 100, "PEC", 1, 2026)

    assert _ok(client, LISTA)["total_paginas"] == 2  # 52 no total
    assert _ok(client, LISTA, tipo="PL")["total_paginas"] == 2  # 51
    assert _ok(client, LISTA, tipo="PEC")["total_paginas"] == 1


def test_filtro_sem_resultado_da_lista_vazia_e_sem_atribuicao(client, acervo):
    assert _ids(_ok(client, LISTA))  # premissa: há proposições, só nenhuma do tipo pedido
    corpo = _ok(client, LISTA, tipo="MPV")

    assert corpo == {"proposicoes": [], "pagina": 1, "total_paginas": 0, "atribuicao": None}


def test_a_atribuicao_e_a_das_proposicoes_filtradas_nao_a_de_toda_a_lista(client, run):
    nova = _criar_run(started_at=datetime(2026, 11, 27, 9, 0, tzinfo=UTC))
    _proposicao(run, 1, "PL", 1, 2026)
    _proposicao(nova, 2, "PEC", 2, 2026)

    atribuicao = _ok(client, LISTA, tipo="PL")["atribuicao"]

    assert datetime.fromisoformat(atribuicao["coletado_em"]) == run.started_at


@pytest.mark.parametrize(
    ("filtro", "valor", "erro"),
    [
        ("tipo", "", "tipo inválido"),
        ("tipo", "P L", "tipo inválido"),
        ("tipo", "1PL", "tipo inválido"),  # não começa por letra
        ("tipo", "-PL", "tipo inválido"),
        ("tipo", "P_L", "tipo inválido"),
        ("tipo", "PLPLPLPLPLP", "tipo inválido"),  # 11 letras
        ("tipo", "PL%00", "tipo inválido"),
        ("tipo", "É", "tipo inválido"),
        ("tipo", "PL\n", "tipo inválido"),  # `$` do `re` casaria antes da quebra final
        ("tipo", "ＰＬ", "tipo inválido"),  # largura total: não é ASCII
        ("ano", "2024\n", "ano inválido"),
        ("ano", "٢٠٢٤", "ano inválido"),  # dígitos arábico-índicos: `\d` os aceitaria
        ("numero", "1\n", "número inválido"),
        ("numero", "٣", "número inválido"),
        ("ano", "", "ano inválido"),
        ("ano", "24", "ano inválido"),
        ("ano", "20245", "ano inválido"),
        ("ano", "abcd", "ano inválido"),
        ("ano", " 2024", "ano inválido"),
        ("ano", "-2024", "ano inválido"),
        ("numero", "", "número inválido"),
        ("numero", "abc", "número inválido"),
        ("numero", "1.5", "número inválido"),
        ("numero", "-1", "número inválido"),
        ("numero", "0100", "número inválido"),
        ("numero", "1234567890", "número inválido"),  # 10 dígitos
    ],
)
def test_filtro_fora_do_padrao_da_400_e_nao_e_ignorado(client, acervo, filtro, valor, erro):
    _ok(client, LISTA)  # controle

    resposta = client.get(LISTA, {filtro: valor})

    assert resposta.status_code == 400
    assert resposta.json() == {"erro": erro}


@pytest.mark.parametrize(
    ("filtro", "valor"),
    [
        ("tipo", "PL"),
        ("tipo", "A" * 10),
        ("tipo", "SBT-A"),  # sigla com hífen e dígito: o conjunto real não foi medido (ADR 0040)
        ("tipo", "A1-B2-C3-D"),
        ("ano", "0001"),
        ("numero", "0"),
        ("numero", "999999999"),
    ],
)
def test_filtro_no_limite_do_padrao_segue_valido(client, acervo, filtro, valor):
    assert _ok(client, LISTA, **{filtro: valor})["pagina"] == 1


def test_o_filtro_malformado_vence_a_pagina_valida_e_nada_e_consultado(
    client, acervo, django_assert_num_queries
):
    _ok(client, LISTA)  # controle

    with django_assert_num_queries(0):
        resposta = client.get(LISTA, {"ano": "24", "pagina": "1"})

    assert resposta.status_code == 400


@pytest.mark.parametrize(
    ("consulta", "erro"),
    [
        ("tipo=PL&tipo=PEC", "tipo inválido"),  # os dois valem: o último não decide
        ("tipo=1PL&tipo=PL", "tipo inválido"),  # o 1º não vale e o último vale: passava com `PL`
        ("tipo=PL&tipo=1PL", "tipo inválido"),  # o 1º vale e o último não (já era 400: caracteriza)
        ("tipo=PL&tipo=PL", "tipo inválido"),  # o mesmo valor repetido também é 400
        ("ano=2024&ano=2025", "ano inválido"),
        ("ano=24&ano=2024", "ano inválido"),
        ("ano=2024&ano=24", "ano inválido"),  # já era 400: caracteriza
        ("numero=1&numero=2", "número inválido"),
        ("numero=01&numero=2", "número inválido"),
        ("numero=1&numero=1", "número inválido"),  # o mesmo valor: só o `len != 1` o recusa
        ("pagina=1&pagina=2", "página inválida"),
        ("pagina=0&pagina=1", "página inválida"),
        ("pagina=1&pagina=0", "página inválida"),  # já era 400: caracteriza
        ("pagina=1&pagina=1", "página inválida"),
    ],
)
def test_parametro_repetido_da_400_nao_vale_o_ultimo(
    client, acervo, django_assert_num_queries, consulta, erro
):
    _ok(client, LISTA)  # controle: a rota existe e responde 200

    with django_assert_num_queries(0):
        resposta = client.get(f"{LISTA}?{consulta}")

    assert (resposta.status_code, resposta.json()) == (400, {"erro": erro})
