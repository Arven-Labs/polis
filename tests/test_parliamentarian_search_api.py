"""Busca de parlamentar em exercício pelo nome (ADR 0046).

`GET /internal/v1/busca/parlamentares/?q=`: cada palavra da consulta é começo de alguma palavra do
nome, sem acento e sem diferença de caixa; devolve todos, em ordem alfabética, deputados e senadores
separados. Dados sintéticos. Todo caso de "vem vazio" pede antes uma busca que acha: sem isso, uma
rota que devolve sempre vazio passaria.
"""

from datetime import UTC, datetime

import pytest

from apps.legislature.models import Deputy, Senator
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

BUSCA = "/internal/v1/busca/parlamentares/"
ANTIGA = datetime(2026, 11, 12, 9, 0, tzinfo=UTC)
NOVA = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

CHAVES = {"deputados", "senadores", "atribuicao_dos_deputados", "atribuicao_dos_senadores"}
CHAVES_DEPUTADO = {"legislatura", "id_camara", "nome", "partido", "uf"}
CHAVES_SENADOR = {"id_senado", "nome", "partido", "uf"}
VAZIO = {
    "deputados": [],
    "senadores": [],
    "atribuicao_dos_deputados": None,
    "atribuicao_dos_senadores": None,
}


def _criar_run(slug, started_at=ANTIGA):
    source, _ = Source.objects.get_or_create(
        slug=slug,
        defaults={
            "name": slug,
            "institution": slug,
            "official_url": "https://example.org",
            "access_type": Source.AccessType.API,
        },
    )
    dataset, _ = Dataset.objects.get_or_create(
        source=source,
        slug=slug,
        defaults={
            "name": slug,
            "url": "https://example.org/x",
            "format": Dataset.Format.JSON,
            "license_basis": Dataset.LicenseBasis.OWNER_DECISION,
            "license_justification": "Decisão do dono de teste.",
        },
    )
    return IngestionRun.objects.create(
        dataset=dataset, source_url=dataset.url, started_at=started_at
    )


def _deputado(camara_id, nome, em_exercicio=True, run=None, partido="PT", legislatura=57, **extra):
    return Deputy.objects.create(
        legislature_id=legislatura,
        camara_id=camara_id,
        name=nome,
        party_acronym=partido,
        state="SP",
        in_office=em_exercicio,
        ingestion_run=run or _criar_run("camara"),
        **extra,
    )


def _senador(senate_id, nome, em_exercicio=True, run=None, partido="PL", **extra):
    return Senator.objects.create(
        senate_id=senate_id,
        name=nome,
        party_acronym=partido,
        state="MG",
        in_office=em_exercicio,
        ingestion_run=run or _criar_run("senado"),
        **extra,
    )


def _buscar(client, q):
    resposta = client.get(BUSCA, {"q": q})
    assert resposta.status_code == 200, f"esperava 200 com q={q!r}"
    return resposta.json()


def _nomes(corpo):
    return [d["nome"] for d in corpo["deputados"]], [s["nome"] for s in corpo["senadores"]]


def _errados(client, casos):
    """Casos `(q, nomes de deputados esperados)` que não bateram, todos de uma vez."""
    achados = [(q, _nomes(_buscar(client, q))[0], esperado) for q, esperado in casos]
    return [
        f"{q!r}: veio {veio}, esperava {esperado}"
        for q, veio, esperado in achados
        if veio != esperado
    ]


def test_cada_palavra_e_comeco_de_uma_palavra_do_nome_sem_acento_e_sem_caixa(client):
    _deputado(1, "João da Silva")
    _deputado(2, "Silvio Santos")
    _deputado(3, "Joana Lima")
    joao = ["João da Silva"]

    assert not _errados(
        client,
        [
            ("joao sil", joao),
            ("SIL JOÃO", joao),
            ("\uff4a\uff4f\uff41\uff4f", joao),  # largura total
            ("joa\u0303o", joao),  # NFD
            ("jo", ["Joana Lima", "João da Silva"]),
            ("ilva", []),  # meio de palavra
            ("joao slva", []),  # erro de digitação
        ],
    )


def test_apostrofo_no_nome_casa_junto_e_separado(client):
    _deputado(1, "D'Ávila")
    _deputado(2, "Sant\u2019Anna")
    _deputado(3, "O\u2018Neill")
    _deputado(4, "N\u02bcDiaye")

    assert not _errados(
        client,
        [
            ("davila", ["D'Ávila"]),
            ("d'avila", ["D'Ávila"]),
            ("d\u2019avila", ["D'Ávila"]),
            ("avila", ["D'Ávila"]),
            ("santanna", ["Sant\u2019Anna"]),
            ("oneill", ["O\u2018Neill"]),
            ("ndiaye", ["N\u02bcDiaye"]),
        ],
    )


def test_deputados_e_senadores_vem_separados_com_a_chave_de_cada_casa(client):
    _deputado(7, "Ana Costa")
    _senador(5895, "Ana Costa", partido="")

    corpo = _buscar(client, "ana")

    assert set(corpo) == CHAVES
    assert corpo["deputados"] == [
        {"legislatura": 57, "id_camara": 7, "nome": "Ana Costa", "partido": "PT", "uf": "SP"}
    ]
    assert corpo["senadores"] == [
        {"id_senado": 5895, "nome": "Ana Costa", "partido": None, "uf": "MG"}
    ]
    assert set(corpo["deputados"][0]) == CHAVES_DEPUTADO
    assert set(corpo["senadores"][0]) == CHAVES_SENADOR


def test_campos_internos_de_identidade_nunca_aparecem_na_busca_de_parlamentar(client):
    from datetime import date

    _deputado(
        7,
        "Ana Costa",
        civil_name="Zz Civil Interno",
        birth_date=date(1975, 3, 4),
        birth_state="ZZ",
    )
    _senador(
        5895,
        "Ana Costa",
        civil_name="Zz Civil Interno Senador",
        birth_date=date(1975, 3, 4),
        birth_state="ZZ",
    )

    corpo = _buscar(client, "ana")
    assert [d["nome"] for d in corpo["deputados"]] == ["Ana Costa"]
    assert [s["nome"] for s in corpo["senadores"]] == ["Ana Costa"]
    texto = str(corpo)
    assert "Zz Civil Interno" not in texto
    assert "Zz Civil Interno Senador" not in texto
    for valor in ("1975-03-04", "04/03/1975", "ZZ"):
        assert valor not in texto
    for chave in ("civil_name", "birth_date", "birth_state"):
        assert chave not in texto
    assert _buscar(client, "civil") == VAZIO


def test_quem_saiu_da_lista_nao_aparece_em_nenhuma_casa(client):
    _deputado(1, "Rosa Fica")
    _deputado(2, "Rosa Saiu", em_exercicio=False)
    _senador(1, "Rosa Fica")
    _senador(2, "Rosa Saiu", em_exercicio=False)

    assert _nomes(_buscar(client, "rosa")) == (["Rosa Fica"], ["Rosa Fica"])


def test_devolve_todos_em_ordem_alfabetica_sem_corte(client):
    esperado = ["Átila Paulo"] + [f"Paulo {n:02d}" for n in range(1, 25)]
    for numero, nome in enumerate(reversed(esperado), start=1):
        _deputado(numero, nome)
    _senador(2, "Zeca Paulo")
    _senador(1, "Érika Paulo")

    assert _nomes(_buscar(client, "paulo")) == (esperado, ["Érika Paulo", "Zeca Paulo"])


def test_nomes_iguais_desempatam_pelo_id(client):
    _deputado(9, "Ana")
    _deputado(3, "Ana")
    _senador(8, "Ana")
    _senador(2, "Ana")
    # A legislatura desempata antes do id.
    _deputado(1, "Ana", legislatura=58)

    corpo = _buscar(client, "ana")

    assert [(d["legislatura"], d["id_camara"]) for d in corpo["deputados"]] == [
        (57, 3),
        (57, 9),
        (58, 1),
    ]
    assert [s["id_senado"] for s in corpo["senadores"]] == [2, 8]


def test_digitos_fazem_parte_da_palavra(client):
    _deputado(1, "João 13")

    assert not _errados(client, [("13", ["João 13"]), ("joao 14", [])])


def test_atribuicao_sai_so_dos_achados_e_casa_vazia_e_nula(client):
    antiga, nova = _criar_run("camara", ANTIGA), _criar_run("camara", NOVA)
    _deputado(1, "Ana Antiga", run=antiga)
    _deputado(2, "Bia", run=nova)
    _senador(1, "Carla")

    so_antiga = _buscar(client, "ana")
    assert so_antiga["atribuicao_dos_deputados"]["coletado_em"] == ANTIGA.isoformat()
    assert so_antiga["atribuicao_dos_senadores"] is None

    # A coleta mais nova fica no MEIO da ordem alfabética, nas duas casas.
    _deputado(3, "Ana Nova", run=nova)
    _deputado(4, "Ana Zilda", run=antiga)
    senado_nova = _criar_run("senado", NOVA)
    _senador(2, "Ana Bela")
    _senador(3, "Ana Meio", run=senado_nova)
    _senador(4, "Ana Zulmira")

    as_duas = _buscar(client, "ana")
    assert as_duas["atribuicao_dos_deputados"]["coletado_em"] == NOVA.isoformat()
    assert as_duas["atribuicao_dos_senadores"]["coletado_em"] == NOVA.isoformat()

    so_senado = _buscar(client, "carla")
    assert so_senado["atribuicao_dos_deputados"] is None
    assert so_senado["atribuicao_dos_senadores"]["fonte"] == "senado"


@pytest.mark.parametrize(
    "consulta",
    [
        "",
        "?q=",
        "?q=a",
        "?q=%25%25",
        "?q=a" + "%CC%81" * 99,  # uma letra e 99 acentos
        "?q=%EF%BF%BD",
        "?q=ana&q=ana",
        "?nome=ana",
    ],
)
def test_sem_texto_util_vem_vazio_sem_consultar_o_banco(
    client, consulta, django_assert_num_queries
):
    _deputado(1, "Ana Alves")
    assert _nomes(_buscar(client, "ana"))[0] == ["Ana Alves"], "premissa"

    with django_assert_num_queries(0):
        resposta = client.get(BUSCA + consulta)

    assert resposta.status_code == 200
    assert resposta.json() == VAZIO


def test_dois_caracteres_uteis_ja_buscam_mesmo_em_duas_palavras(client):
    _deputado(1, "Ana Alves")

    assert not _errados(client, [("a a", ["Ana Alves"]), ("al", ["Ana Alves"])])


def test_a_consulta_e_cortada_em_100_caracteres_antes_de_normalizar(client):
    _deputado(1, "João da Silva")
    joao = ["João da Silva"]

    assert not _errados(
        client,
        [
            # Um caractere que vira 18 na normalização: cortar depois perderia o nome digitado.
            ("\ufdfa" * 95 + " joao", joao),
            # O 101º caractere é cortado: sobra "s", começo de "Silva".
            ("joao" + " " * 95 + "sz", joao),
            # O 100º conta: "sz" não começa nenhuma palavra.
            ("joao" + " " * 94 + "sz", []),
        ],
    )


def test_texto_hostil_vem_vazio_com_200(client):
    _deputado(1, "Ana Alves")
    assert _nomes(_buscar(client, "ana"))[0] == ["Ana Alves"], "premissa"

    for q in ("' OR 1=1 --", "an\x00zz", "\U0001f600\U0001f600"):
        assert _buscar(client, q) == VAZIO, repr(q)


def test_o_byte_nulo_so_separa_palavras(client):
    _deputado(1, "Ana Alves")

    assert not _errados(client, [("an\x00a", ["Ana Alves"])])


def test_outros_parametros_sao_ignorados(client):
    _deputado(1, "Ana Alves")

    corpo = client.get(BUSCA, {"q": "ana", "uf": "RJ", "partido": "XX"}).json()

    assert _nomes(corpo)[0] == ["Ana Alves"]


def test_a_decima_segunda_palavra_do_nome_tambem_casa(client):
    nome = "a b c d e f g h i j k zulu"
    _deputado(1, nome)

    assert not _errados(client, [("zulu", [nome])])


def test_com_achados_nas_duas_casas_custa_duas_consultas(client, django_assert_num_queries):
    for numero in range(1, 4):
        _deputado(numero, f"Ana {numero}")
        _senador(numero, f"Ana {numero}")

    with django_assert_num_queries(2):
        corpo = _buscar(client, "ana")

    assert len(corpo["deputados"]) == len(corpo["senadores"]) == 3


def test_so_get_e_head(client):
    assert client.head(BUSCA, {"q": "ana"}).status_code == 200
    assert client.post(BUSCA, {"q": "ana"}).status_code == 405
