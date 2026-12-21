"""Lista pública dos processos do Senado (ADR 0041; molde da lista da Câmara, ADR 0040).

`GET /internal/v1/senado/processos/` (lista paginada, 50 por página, `PROCESSES_PER_PAGE` em
`apps/legislature/views.py`) com os filtros `tipo` (a sigla no começo da identificação) e `ano` (o
ano da data de apresentação). A lista só tem os processos que uma votação do Senado coletada cita
(`SenateProcess`, ADR 0036): não é o universo dos processos do Senado. Dados sintéticos. Filtro
fora do padrão dá 400, nunca é ignorado em silêncio. Os testes de 400 pedem antes um 200 de
controle: sem isso, uma rota que não existe passaria por "erro esperado".

O formato da `identificacao` ("PEC 1/2026", "REQ 1/2026 - CDIR", "R.S 1/2026") vem da medição de
`?ano=2026` em `fontes/senado-processo-ids.md` (3.467 itens, 27 siglas); os 28.355 processos e o
banco carregado não foram medidos.
"""

from datetime import UTC, date, datetime

import pytest

from apps.legislature.models import SenateProcess
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

LISTA = "/internal/v1/senado/processos/"
COLETADO_EM = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)
URL_ORIGEM = "https://example.org/dadosabertos/processo?idProcesso=1"

CHAVES_LISTA = {"processos", "pagina", "total_paginas", "atribuicao"}
# Sem `ementa` (ADR 0038, decisão 2, e ADR 0041) e sem situação, URL nem horário da fonte.
CHAVES_ITEM = {"codigo", "identificacao", "tipo", "data_de_apresentacao"}
CHAVES_ATRIBUICAO = {"fonte", "conjunto", "coletado_em", "url_origem", "licenca"}


def _criar_run(started_at=COLETADO_EM):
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
            "url": URL_ORIGEM,
            "format": Dataset.Format.JSON_SENADO_PROCESS,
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


def _processo(run, process_id, identificacao, apresentado, tipo_do_documento="Projeto de Lei"):
    return SenateProcess.objects.create(
        process_id=process_id,
        matter_id=process_id + 100000,
        identification=identificacao,
        summary="Ementa de teste.",
        document_type=tipo_do_documento,
        presented_on=apresentado,
        situation="Em tramitação",
        ingestion_run=run,
    )


def _ok(client, url, **parametros):
    resposta = client.get(url, parametros)
    assert resposta.status_code == 200, f"controle: esperava 200 em {url} {parametros}"
    return resposta.json()


def _codigos(corpo):
    return [p["codigo"] for p in corpo["processos"]]


@pytest.fixture
def acervo(run):
    """PL 100/2024, PL 100/2025, PEC 100/2024, PLC 7/2024, REQ 7/2025 e PEC 9/2023 (de 2024)."""
    _processo(run, 1, "PL 100/2024", date(2024, 3, 1))
    _processo(run, 2, "PL 100/2025", date(2025, 3, 1))
    _processo(run, 3, "PEC 100/2024", date(2024, 5, 1))
    _processo(run, 4, "PLC 7/2024", date(2024, 6, 1))
    _processo(run, 5, "REQ 7/2025", date(2025, 6, 1))
    # o número é de 2023, mas a apresentação é de 2024: separa a coluna de data do texto
    _processo(run, 6, "PEC 9/2023", date(2024, 1, 10))


# --- Forma e ordem -------------------------------------------------------------------------------


def test_lista_so_com_as_chaves_explicitas(client, acervo):
    corpo = _ok(client, LISTA)

    assert set(corpo) == CHAVES_LISTA
    assert corpo["processos"], "premissa: a lista tem itens"
    assert all(set(item) == CHAVES_ITEM for item in corpo["processos"])
    assert set(corpo["atribuicao"]) == CHAVES_ATRIBUICAO


def test_item_da_lista_com_os_campos_da_fonte(client, run):
    _processo(run, 9127383, "PEC 1/2026", date(2026, 3, 1), "Proposta de Emenda à Constituição")

    assert _ok(client, LISTA)["processos"] == [
        {
            "codigo": 9127383,
            "identificacao": "PEC 1/2026",
            "tipo": "Proposta de Emenda à Constituição",
            "data_de_apresentacao": "2026-03-01",
        }
    ]


def test_ordem_data_de_apresentacao_e_codigo_decrescentes(client, run):
    _processo(run, 10, "PL 1/2024", date(2024, 5, 1))
    _processo(run, 11, "PL 2/2025", date(2025, 1, 1))
    _processo(run, 12, "PL 3/2025", date(2025, 1, 1))  # mesma data da 11: o código maior vem antes
    _processo(run, 13, "PL 4/2023", date(2023, 12, 31))

    assert _codigos(_ok(client, LISTA)) == [12, 11, 10, 13]


def test_lista_pagina_de_50_em_50(client, run):
    for codigo in range(1, 52):  # 51 processos, um por dia
        dia = date.fromordinal(date(2026, 1, 1).toordinal() + codigo)
        _processo(run, codigo, f"PL {codigo}/2026", dia)

    primeira = _ok(client, LISTA)
    segunda = _ok(client, LISTA, pagina="2")

    assert (primeira["pagina"], primeira["total_paginas"]) == (1, 2)
    assert len(primeira["processos"]) == 50
    assert primeira["processos"][0]["codigo"] == 51  # o mais novo
    assert _codigos(segunda) == [1]  # o mais antigo
    assert segunda["pagina"] == 2


def test_pagina_alem_da_ultima_devolve_lista_vazia(client, acervo):
    corpo = _ok(client, LISTA, pagina="9")

    assert corpo["processos"] == []
    assert (corpo["pagina"], corpo["total_paginas"]) == (9, 1)


def test_sem_nenhum_processo_lista_vazia_e_sem_atribuicao(client, run):
    corpo = _ok(client, LISTA)

    assert corpo == {"processos": [], "pagina": 1, "total_paginas": 0, "atribuicao": None}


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
    nova = _criar_run(started_at=datetime(2026, 11, 29, 9, 0, tzinfo=UTC))
    _processo(run, 1, "PL 1/2026", date(2026, 1, 1))
    _processo(nova, 2, "PL 2/2025", date(2025, 1, 1))  # mais antigo, visto pela coleta mais nova

    atribuicao = _ok(client, LISTA)["atribuicao"]

    assert datetime.fromisoformat(atribuicao["coletado_em"]) == nova.started_at


def test_a_lista_custa_duas_consultas_com_e_sem_filtro(client, run, django_assert_num_queries):
    for codigo in range(1, 30):
        sigla = "PL" if codigo % 2 else "PEC"
        _processo(run, codigo, f"{sigla} {codigo}/2024", date(2024, 1, 1))
    _ok(client, LISTA)  # controle

    # a contagem e a página; a atribuição vem do `select_related` da própria página
    with django_assert_num_queries(2):
        client.get(LISTA)
    with django_assert_num_queries(2):
        client.get(LISTA, {"tipo": "PL", "ano": "2024"})


# --- Filtros -------------------------------------------------------------------------------------


@pytest.mark.parametrize("tipo", ["PL", "pl", "Pl"])
def test_filtro_de_tipo_ignora_a_caixa(client, acervo, tipo):
    assert sorted(_codigos(_ok(client, LISTA, tipo=tipo))) == [1, 2]


def test_filtro_de_tipo_e_a_sigla_inteira_nao_um_prefixo_da_sigla(client, acervo):
    assert _codigos(_ok(client, LISTA, tipo="PLC")) == [4]  # premissa: a sigla inteira acha
    assert sorted(_codigos(_ok(client, LISTA, tipo="PL"))) == [1, 2]  # e `PL` não traz `PLC`
    assert _ok(client, LISTA, tipo="P")["processos"] == []
    assert _ok(client, LISTA, tipo="PE")["processos"] == []


def test_filtro_de_tipo_acha_sigla_com_hifen_e_digito(client, run):
    _processo(run, 1, "SBT-A 3/2024", date(2024, 1, 1))
    _processo(run, 2, "PL 3/2024", date(2024, 1, 1))

    assert _codigos(_ok(client, LISTA, tipo="sbt-a")) == [1]


def test_filtro_de_tipo_acha_siglas_com_ponto_e_identificacoes_com_sufixo(client, run):
    # formas medidas em `?ano=2026` (`fontes/senado-processo-ids.md`): `R.S`, `R.C`, `REQ ... - X`
    _processo(run, 1, "R.S 5/2024", date(2024, 1, 1))
    _processo(run, 2, "R.C 6/2024", date(2024, 1, 1))
    _processo(run, 3, "REQ 1/2024 - CDIR", date(2024, 1, 1))
    _processo(run, 4, "PL 7/2024 (Substitutivo-CD)", date(2024, 1, 1))

    assert _codigos(_ok(client, LISTA, tipo="r.s")) == [1]
    assert _codigos(_ok(client, LISTA, tipo="R.C")) == [2]
    assert _codigos(_ok(client, LISTA, tipo="REQ")) == [3]
    assert _codigos(_ok(client, LISTA, tipo="PL")) == [4]


def test_filtro_de_tipo_o_ponto_nao_e_curinga(client, run):
    _processo(run, 1, "RXS 5/2024", date(2024, 1, 1))
    _processo(run, 2, "R.S 6/2024", date(2024, 1, 1))

    assert _codigos(_ok(client, LISTA, tipo="R.S")) == [2]


def test_filtro_de_ano_nas_viradas_de_ano(client, run):
    _processo(run, 1, "PL 1/2023", date(2023, 12, 31))
    _processo(run, 2, "PL 2/2024", date(2024, 1, 1))
    _processo(run, 3, "PL 3/2024", date(2024, 12, 31))
    _processo(run, 4, "PL 4/2025", date(2025, 1, 1))

    assert sorted(_codigos(_ok(client, LISTA, ano="2024"))) == [2, 3]
    assert _codigos(_ok(client, LISTA, ano="2023")) == [1]
    assert _codigos(_ok(client, LISTA, ano="2025")) == [4]


def test_filtro_de_tipo_olha_a_identificacao_nao_o_tipo_do_documento(client, run):
    _processo(run, 1, "PL 1/2024", date(2024, 1, 1), "PEC por extenso")
    _processo(run, 2, "PEC 2/2024", date(2024, 1, 1), "Projeto de Lei")

    assert _codigos(_ok(client, LISTA, tipo="PEC")) == [2]


def test_filtro_de_ano_e_o_da_data_de_apresentacao_nao_o_do_texto(client, acervo):
    # o 6 é "PEC 9/2023" apresentado em 2024; o 2 é "PL 100/2025" apresentado em 2025
    assert sorted(_codigos(_ok(client, LISTA, ano="2024"))) == [1, 3, 4, 6]
    assert sorted(_codigos(_ok(client, LISTA, ano="2025"))) == [2, 5]
    assert _ok(client, LISTA, ano="2023")["processos"] == []


def test_filtros_combinam_por_e_nao_por_ou(client, acervo):
    # PEC e 2024 sozinhos casam outros; só o par casa os dois (3 e 6)
    assert sorted(_codigos(_ok(client, LISTA, tipo="PEC", ano="2024"))) == [3, 6]
    assert _codigos(_ok(client, LISTA, tipo="PL", ano="2025")) == [2]
    assert _ok(client, LISTA, tipo="REQ", ano="2024")["processos"] == []


def test_total_de_paginas_conta_so_os_filtrados(client, run):
    for codigo in range(1, 52):
        _processo(run, codigo, f"PL {codigo}/2026", date(2026, 1, 1))
    _processo(run, 100, "PEC 1/2026", date(2026, 1, 1))

    assert _ok(client, LISTA)["total_paginas"] == 2  # 52 no total
    assert _ok(client, LISTA, tipo="PL")["total_paginas"] == 2  # 51
    assert _ok(client, LISTA, tipo="PEC")["total_paginas"] == 1


def test_filtro_sem_resultado_da_lista_vazia_e_sem_atribuicao(client, acervo):
    assert _codigos(_ok(client, LISTA))  # premissa: há processos, só nenhum do tipo pedido
    corpo = _ok(client, LISTA, tipo="MPV")

    assert corpo == {"processos": [], "pagina": 1, "total_paginas": 0, "atribuicao": None}


def test_a_atribuicao_e_a_dos_processos_filtrados_nao_a_de_toda_a_lista(client, run):
    nova = _criar_run(started_at=datetime(2026, 11, 29, 9, 0, tzinfo=UTC))
    _processo(run, 1, "PL 1/2026", date(2026, 1, 1))
    _processo(nova, 2, "PEC 2/2026", date(2026, 1, 1))

    atribuicao = _ok(client, LISTA, tipo="PL")["atribuicao"]

    assert datetime.fromisoformat(atribuicao["coletado_em"]) == run.started_at


def test_parametro_numero_nao_e_filtro_e_e_ignorado(client, acervo):
    # sem filtro por número neste PR (ADR 0041): o parâmetro não muda a lista
    assert _codigos(_ok(client, LISTA, numero="100")) == _codigos(_ok(client, LISTA))


def test_parametro_numero_repetido_tambem_e_ignorado(client, acervo):
    # a view não lê `numero`: repeti-lo não vira 400 (ele não é filtro, ADR 0041)
    resposta = client.get(f"{LISTA}?numero=1&numero=2")

    assert resposta.status_code == 200
    assert _codigos(resposta.json()) == _codigos(_ok(client, LISTA))


@pytest.mark.parametrize(
    ("filtro", "valor", "erro"),
    [
        ("tipo", "", "tipo inválido"),
        ("tipo", "P L", "tipo inválido"),
        ("tipo", "1PL", "tipo inválido"),  # não começa por letra
        ("tipo", "-PL", "tipo inválido"),
        ("tipo", "P_L", "tipo inválido"),  # `_` é curinga do LIKE
        ("tipo", "PL%", "tipo inválido"),  # `%` é curinga do LIKE
        ("tipo", "PLPLPLPLPLP", "tipo inválido"),  # 11 letras
        ("tipo", "PL%00", "tipo inválido"),
        ("tipo", "É", "tipo inválido"),
        ("tipo", "PL\n", "tipo inválido"),  # `$` do `re` casaria antes da quebra final
        ("tipo", "ＰＬ", "tipo inválido"),  # largura total: não é ASCII
        ("ano", "", "ano inválido"),
        ("ano", "24", "ano inválido"),
        ("ano", "20245", "ano inválido"),
        ("ano", "abcd", "ano inválido"),
        ("ano", " 2024", "ano inválido"),
        ("ano", "-2024", "ano inválido"),
        ("ano", "2024\n", "ano inválido"),
        ("ano", "٢٠٢٤", "ano inválido"),  # dígitos arábico-índicos: `\d` os aceitaria
        ("ano", "0000", "ano inválido"),  # `date(0, 1, 1)` não existe: seria 500, não 400
        ("tipo", ".PL", "tipo inválido"),  # não começa por letra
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
        ("tipo", "SBT-A"),
        ("tipo", "A1-B2-C3-D"),
        ("tipo", "R.S"),
        ("tipo", "A.B.C.D.E."),  # 10 caracteres, o limite
        ("ano", "0001"),
        ("ano", "9999"),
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
