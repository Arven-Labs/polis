"""Lista dos deputados em exercício (ADR 0044; molde das listas dos ADRs 0040 e 0041).

`GET /internal/v1/deputados/` (lista paginada, 50 por página, `DEPUTIES_PER_PAGE` em
`apps/legislature/views.py`) com os filtros `uf` e `partido`. Só entra quem está em exercício
(`Deputy.in_office`, ADR 0027): quem saiu da lista continua acessível pelo perfil, por id. A ordem é
alfabética pelo nome, sem acento e sem diferença de caixa, feita em Python (ADR 0032). Dados
sintéticos. Filtro fora do padrão dá 400, nunca é ignorado em silêncio. Os testes de 400 pedem antes
um 200 de controle: sem isso, uma rota que não existe passaria por "erro esperado".

As 21 siglas reais da API da Câmara (2026-12-20, 513 deputados) passam no padrão do filtro; a
caixa não conta no filtro e o acento conta (`uniao` não acha `UNIÃO`, decisão do dono). A lista com
dado real não foi vista: a coleta de produção está desabilitada (P-24, P-16).
"""

from datetime import UTC, datetime

import pytest

from apps.legislature.models import Deputy
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

LISTA = "/internal/v1/deputados/"
COLETADO_EM = datetime(2026, 11, 12, 9, 0, tzinfo=UTC)
URL_ORIGEM = "https://example.org/deputados"

CHAVES_LISTA = {"deputados", "pagina", "total_paginas", "atribuicao"}
# Sem `em_exercicio` nem `saiu_da_lista_em` (a lista só tem quem está em exercício), sem foto,
# e-mail nem nome civil (ADR 0005).
CHAVES_ITEM = {"legislatura", "id_camara", "nome", "partido", "uf"}
CHAVES_ATRIBUICAO = {"fonte", "conjunto", "coletado_em", "url_origem", "licenca"}


def _criar_run(started_at=COLETADO_EM):
    source, _ = Source.objects.get_or_create(
        slug="camara",
        defaults={
            "name": "Câmara dos Deputados: Dados Abertos",
            "institution": "Câmara dos Deputados",
            "official_url": "https://example.org",
            "access_type": Source.AccessType.API,
        },
    )
    dataset, _ = Dataset.objects.get_or_create(
        source=source,
        slug="deputados",
        defaults={
            "name": "Deputados em exercício (legislatura atual)",
            "url": URL_ORIGEM,
            "format": Dataset.Format.JSON,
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


def _deputado(
    run, camara_id, nome, partido="PT", uf="SP", em_exercicio=True, legislatura=57, **extra
):
    return Deputy.objects.create(
        legislature_id=legislatura,
        camara_id=camara_id,
        name=nome,
        party_acronym=partido,
        state=uf,
        in_office=em_exercicio,
        ingestion_run=run,
        **extra,
    )


def _ok(client, **parametros):
    resposta = client.get(LISTA, parametros)
    assert resposta.status_code == 200, f"controle: esperava 200 em {LISTA} {parametros}"
    return resposta.json()


def _nomes(corpo):
    return [d["nome"] for d in corpo["deputados"]]


def _ids(corpo):
    return [d["id_camara"] for d in corpo["deputados"]]


def test_campos_internos_de_identidade_nunca_aparecem_na_lista(client, run):
    from datetime import date

    _deputado(
        run,
        1,
        "Ana",
        civil_name="Zz Civil Interno",
        birth_date=date(1975, 3, 4),
        birth_state="MG",
    )

    corpo = _ok(client)

    assert _nomes(corpo) == ["Ana"]
    texto = str(corpo)
    assert "Zz Civil Interno" not in texto
    for valor in ("1975-03-04", "04/03/1975", "MG"):
        assert valor not in texto
    for chave in ("civil_name", "birth_date", "birth_state"):
        assert chave not in texto


@pytest.fixture
def acervo(run):
    """Ana (PT, SP), Bia (PL, SP), Caio (PT, RJ), Davi (PL, RJ) e Eva (PT, SP, FORA da lista)."""
    _deputado(run, 1, "Ana", "PT", "SP")
    _deputado(run, 2, "Bia", "PL", "SP")
    _deputado(run, 3, "Caio", "PT", "RJ")
    _deputado(run, 4, "Davi", "PL", "RJ")
    _deputado(run, 5, "Eva", "PT", "SP", em_exercicio=False)


# --- Forma, escopo e ordem -----------------------------------------------------------------------


def test_lista_so_com_as_chaves_explicitas(client, acervo):
    corpo = _ok(client)

    assert set(corpo) == CHAVES_LISTA
    assert corpo["deputados"], "premissa: a lista tem itens"
    assert all(set(item) == CHAVES_ITEM for item in corpo["deputados"])
    assert set(corpo["atribuicao"]) == CHAVES_ATRIBUICAO


def test_item_da_lista_com_os_campos_do_deputado(client, run):
    _deputado(run, 204554, "Zeca Dirceu", "PT", "PR", legislatura=57)

    assert _ok(client)["deputados"] == [
        {
            "legislatura": 57,
            "id_camara": 204554,
            "nome": "Zeca Dirceu",
            "partido": "PT",
            "uf": "PR",
        }
    ]


def test_quem_saiu_da_lista_de_exercicio_nao_aparece(client, acervo):
    corpo = _ok(client)

    assert Deputy.objects.filter(in_office=False).count() == 1, "premissa: há um deputado fora"
    assert _ids(corpo) == [1, 2, 3, 4]


def test_deputado_sem_partido_sai_com_partido_nulo(client, run):
    _deputado(run, 1, "Ana", partido="")

    assert _ok(client)["deputados"][0]["partido"] is None


def test_ordem_alfabetica_sem_acento_e_sem_caixa(client, run):
    _deputado(run, 1, "Zeca")
    _deputado(run, 2, "Átila")
    _deputado(run, 3, "érika")
    _deputado(run, 4, "Bruno")

    assert _nomes(_ok(client)) == ["Átila", "Bruno", "érika", "Zeca"]


def test_ordem_nao_e_a_da_collation_do_banco(client, run):
    # O Postgres em `en_US.utf8` ignora espaço e hífen no 1º nível e daria
    # Ana Beatriz, Anabela, Ana-Clara, Anacleto, Ana Paula (sondado na glibc da VM, não na do CI);
    # o Python compara o texto sem acento: o espaço (0x20) e o hífen (0x2d) vêm antes de `b`.
    # Prova contra libc `en_US` (o do CI) e, com o teste acima, contra `C`; não contra ICU.
    for numero, nome in enumerate(["Ana Paula", "Anabela", "Anacleto", "Ana-Clara", "Ana Beatriz"]):
        _deputado(run, numero + 1, nome)

    assert _nomes(_ok(client)) == ["Ana Beatriz", "Ana Paula", "Ana-Clara", "Anabela", "Anacleto"]


def test_nomes_iguais_desempatam_por_legislatura_e_id(client, run):
    _deputado(run, 9, "Ana", legislatura=57)
    _deputado(run, 3, "Ana", legislatura=57)
    _deputado(run, 5, "Ana", legislatura=56)

    corpo = _ok(client)

    assert [(d["legislatura"], d["id_camara"]) for d in corpo["deputados"]] == [
        (56, 5),
        (57, 3),
        (57, 9),
    ]


# --- Paginação -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("quantos", "total_paginas"), [(1, 1), (49, 1), (50, 1), (51, 2), (100, 2), (101, 3)]
)
def test_total_de_paginas_nos_limites(client, run, quantos, total_paginas):
    for numero in range(1, quantos + 1):
        _deputado(run, numero, f"D{numero:03d}")

    assert _ok(client)["total_paginas"] == total_paginas


def _cinquenta_e_um_em_ordem_inversa(run, coleta_do_ultimo=None):
    """D051 entra primeiro (id 1) e D001 por último (id 51): inserção e alfabeto se opõem."""
    for numero in range(51, 0, -1):
        coleta = coleta_do_ultimo if (numero == 51 and coleta_do_ultimo) else run
        _deputado(coleta, 52 - numero, f"D{numero:03d}")


def test_lista_pagina_de_50_em_50(client, run):
    _cinquenta_e_um_em_ordem_inversa(run)

    primeira = _ok(client)
    segunda = _ok(client, pagina="2")

    assert (primeira["pagina"], len(primeira["deputados"])) == (1, 50)
    assert (segunda["pagina"], len(segunda["deputados"])) == (2, 1)
    # a página é fatiada DEPOIS de ordenar: D001 (id 51) abre a 1ª, D051 (id 1) é a única da 2ª
    assert _nomes(primeira)[0] == "D001"
    assert _nomes(primeira)[-1] == "D050"
    assert _nomes(segunda) == ["D051"]


def test_pagina_alem_da_ultima_devolve_lista_vazia(client, acervo):
    assert _ok(client)["atribuicao"] is not None, "premissa: a página 1 tem atribuição"

    corpo = _ok(client, pagina="9")

    assert corpo["deputados"] == []
    assert corpo["pagina"] == 9
    assert corpo["atribuicao"] is None


def test_sem_nenhum_deputado_lista_vazia_e_sem_atribuicao(client, run):
    corpo = _ok(client)

    assert corpo["deputados"] == []
    assert corpo["total_paginas"] == 0
    assert corpo["atribuicao"] is None


@pytest.mark.parametrize("pagina", ["0", "01", "10000", "a", "-1", "1.5", "", " 1", "١"])
def test_pagina_malformada_da_400(client, acervo, pagina):
    _ok(client)  # controle: a rota existe e responde 200

    resposta = client.get(LISTA, {"pagina": pagina})

    assert resposta.status_code == 400
    assert resposta.json() == {"erro": "página inválida"}


@pytest.mark.parametrize("pagina", ["1", "9999"])
def test_pagina_na_forma_canonica_segue_valida(client, acervo, pagina):
    assert _ok(client, pagina=pagina)["pagina"] == int(pagina)


# --- Atribuição e consultas ----------------------------------------------------------------------


def test_atribuicao_e_a_da_coleta_mais_recente_dos_deputados_da_pagina(client, run):
    # A coleta mais nova no deputado do MEIO e com a chave primária do meio: nem "o último da
    # página" nem "a de maior pk" nem "a primeira" dão a data certa.
    nova = _criar_run(datetime(2026, 12, 1, 9, 0, tzinfo=UTC))
    velha = _criar_run(datetime(2026, 10, 1, 9, 0, tzinfo=UTC))
    assert run.pk < nova.pk < velha.pk, "premissa: o pk da nova não é o maior"
    _deputado(velha, 1, "Ana")
    _deputado(nova, 2, "Bia")
    _deputado(run, 3, "Caio")

    corpo = _ok(client)

    assert corpo["atribuicao"]["coletado_em"] == nova.started_at.isoformat()


def test_atribuicao_de_cada_pagina_e_a_dos_deputados_dela(client, run):
    nova = _criar_run(datetime(2026, 12, 1, 9, 0, tzinfo=UTC))
    _cinquenta_e_um_em_ordem_inversa(run, coleta_do_ultimo=nova)  # a nova é D051, da página 2

    primeira = _ok(client)
    segunda = _ok(client, pagina="2")

    assert primeira["atribuicao"]["coletado_em"] == run.started_at.isoformat()
    assert segunda["atribuicao"]["coletado_em"] == nova.started_at.isoformat()


def test_atribuicao_olha_so_os_da_pagina_filtrada(client, run):
    nova = _criar_run(datetime(2026, 12, 1, 9, 0, tzinfo=UTC))
    _deputado(run, 1, "Ana", "PT", "SP")
    _deputado(nova, 2, "Bia", "PL", "RJ")

    corpo = _ok(client, uf="SP")

    assert corpo["atribuicao"]["coletado_em"] == run.started_at.isoformat()


def test_a_lista_custa_uma_consulta_com_e_sem_filtro(client, run, django_assert_num_queries):
    for numero in range(1, 4):
        _deputado(run, numero, f"D{numero}", "PT", "SP")

    with django_assert_num_queries(1):
        assert client.get(LISTA).status_code == 200
    with django_assert_num_queries(1):
        assert client.get(LISTA, {"uf": "SP", "partido": "PT"}).status_code == 200


def test_filtro_invalido_nao_consulta_o_banco(client, acervo, django_assert_num_queries):
    _ok(client)  # controle

    with django_assert_num_queries(0):
        assert client.get(LISTA, {"uf": "SPP"}).status_code == 400
    with django_assert_num_queries(0):
        assert client.get(LISTA, {"partido": "%"}).status_code == 400
    with django_assert_num_queries(0):
        assert client.get(LISTA, {"pagina": "0"}).status_code == 400


# --- Filtros -------------------------------------------------------------------------------------


@pytest.mark.parametrize("uf", ["SP", "sp", "Sp"])
def test_filtro_de_uf_ignora_a_caixa(client, acervo, uf):
    assert _ids(_ok(client, uf=uf)) == [1, 2]


@pytest.mark.parametrize("partido", ["PT", "pt", "Pt"])
def test_filtro_de_partido_ignora_a_caixa(client, acervo, partido):
    assert _ids(_ok(client, partido=partido)) == [1, 3]


def test_filtro_de_partido_e_a_sigla_inteira_nao_um_prefixo(client, run):
    _deputado(run, 1, "Ana", "PL")
    _deputado(run, 2, "Bia", "PLP")

    assert _ids(_ok(client, partido="PL")) == [1]


def test_filtro_de_partido_acha_sigla_com_espaco_e_ponto(client, run):
    _deputado(run, 1, "Ana", "PC do B")
    _deputado(run, 2, "Bia", "S.Part.")

    assert _ids(_ok(client, partido="PC do B")) == [1]
    assert _ids(_ok(client, partido="S.Part.")) == [2]


def test_filtro_de_partido_acha_sigla_com_acento(client, run):
    # `UNIÃO` é a sigla que a API da Câmara publica (medido em 2026-12-20, 100 deputados).
    _deputado(run, 1, "Ana", "UNIÃO")
    _deputado(run, 2, "Bia", "UNIAO")

    assert _ids(_ok(client, partido="UNIÃO")) == [1]
    assert _ids(_ok(client, partido="união")) == [1]
    # decisão do dono (2026-12-20): a caixa não conta, o acento conta
    assert _ids(_ok(client, partido="uniao")) == [2]


def test_filtro_de_partido_aceita_letra_acentuada_no_comeco(client, run):
    _deputado(run, 1, "Ana", "Épico")

    assert _ids(_ok(client, partido="Épico")) == [1]


def test_parametro_repetido_da_400_nao_vale_o_ultimo(client, acervo):
    _ok(client, uf="SP")  # controle

    for consulta in ("uf=SPP&uf=SP", "uf=SP&uf=SPP", "uf=SP&uf=RJ"):
        resposta = client.get(f"{LISTA}?{consulta}")
        assert (resposta.status_code, resposta.json()) == (400, {"erro": "uf inválida"}), consulta
    resposta = client.get(f"{LISTA}?partido=PT&partido=PL")
    assert (resposta.status_code, resposta.json()) == (400, {"erro": "partido inválido"})
    resposta = client.get(f"{LISTA}?pagina=1&pagina=2")
    assert (resposta.status_code, resposta.json()) == (400, {"erro": "página inválida"})


def test_filtro_de_partido_o_ponto_nao_e_curinga(client, run):
    # Fixa que o lookup é igualdade (`iexact`): se virasse regex (`iregex`), o `.` casaria o `X`.
    _deputado(run, 1, "Ana", "S.Part.")
    _deputado(run, 2, "Bia", "SXPart.")

    assert _ids(_ok(client, partido="S.Part.")) == [1]


def test_filtros_combinam_por_e_nao_por_ou(client, acervo):
    assert _ids(_ok(client, uf="SP", partido="PT")) == [1]


def test_filtro_nao_traz_quem_saiu_da_lista(client, acervo):
    # Eva é PT e SP, mas está fora da lista de exercício; Ana (mesmo filtro) existe: premissa
    assert Deputy.objects.filter(state="SP", party_acronym="PT").count() == 2
    assert _ids(_ok(client, uf="SP", partido="PT")) == [1]


def test_total_de_paginas_conta_so_os_filtrados(client, run):
    for numero in range(1, 52):
        _deputado(run, numero, f"D{numero:03d}", "PT" if numero == 1 else "PL")

    assert _ok(client)["total_paginas"] == 2
    assert _ok(client, partido="PT")["total_paginas"] == 1


def test_filtro_sem_resultado_da_lista_vazia_e_sem_atribuicao(client, acervo):
    corpo = _ok(client, uf="AC")

    assert corpo["deputados"] == []
    assert corpo["atribuicao"] is None


@pytest.mark.parametrize(
    ("parametro", "valor", "erro"),
    [
        ("uf", "S", "uf inválida"),
        ("uf", "SPP", "uf inválida"),
        ("uf", "S1", "uf inválida"),
        ("uf", "", "uf inválida"),
        ("uf", "\u00a0S", "uf inválida"),
        ("uf", "ÁC", "uf inválida"),
        ("partido", "", "partido inválido"),
        ("partido", "%", "partido inválido"),
        ("partido", "PT%", "partido inválido"),
        ("partido", "1PT", "partido inválido"),
        ("partido", "Part\u017fdo", "partido inválido"),  # ſ (U+017F) não é letra aceita
        ("partido", "PT\u212a", "partido inválido"),  # sinal de Kelvin (U+212A)
        ("partido", "P×T", "partido inválido"),  # × (U+00D7) fica fora do intervalo
        ("partido", "P÷T", "partido inválido"),  # ÷ (U+00F7) também
        ("partido", "UNIA\u0303O", "partido inválido"),  # NFD: A + U+0303; a fonte manda NFC
        ("partido", "S/Partido", "partido inválido"),  # sigla do Senado: não vale aqui
        ("partido", "PT ", "partido inválido"),  # espaço no fim: o banco não guarda assim
        ("partido", " PT", "partido inválido"),
        ("partido", "PC  do B", "partido inválido"),  # espaço duplo
        ("partido", "P" * 21, "partido inválido"),
        ("partido", "\u00a0PT", "partido inválido"),
        ("partido", "PT\n", "partido inválido"),
    ],
)
def test_filtro_fora_do_padrao_da_400_e_nunca_e_ignorado(client, acervo, parametro, valor, erro):
    _ok(client)  # controle: a rota existe e responde 200

    resposta = client.get(LISTA, {parametro: valor})

    assert resposta.status_code == 400
    assert resposta.json() == {"erro": erro}


def test_partido_no_limite_de_20_caracteres_e_aceito(client, run):
    sigla = "P" * 20
    _deputado(run, 1, "Ana", sigla)

    assert _ids(_ok(client, partido=sigla)) == [1]


# --- Método --------------------------------------------------------------------------------------


def test_so_leitura_post_da_405(client, acervo):
    _ok(client)  # controle

    assert client.post(LISTA).status_code == 405
