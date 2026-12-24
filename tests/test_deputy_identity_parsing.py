"""Leitura de uma linha do bruto de `camara/deputados-identidade` (`deputados.csv`; ADR 0047).

Dado externo: o que sai do parser já cabe no modelo, e o erro cita só o NOME da coluna, nunca o
valor. Formatos medidos no arquivo público em 2026-12-24 (`project/fontes/camara.md`): `uri` com
prefixo fixo e id no fim; `nomeCivil` preenchido em todas as 7.891 linhas (máximo 63 caracteres);
`dataNascimento` em `aaaa-mm-dd` (7.007 preenchidas; menor ano 1753, maior 2001; 884 vazias);
`ufNascimento` em `[A-Z]{2}` (28 valores distintos; 1 fora das 27 UFs em 6 linhas) ou vazia (965).
"""

from datetime import date

import pytest

PREFIXO = "https://dadosabertos.camara.leg.br/api/v2/deputados/"
VALIDA = {
    "uri": PREFIXO + "204554",
    "nomeCivil": "Ana da Câmara",
    "dataNascimento": "1980-03-04",
    "ufNascimento": "SP",
}


@pytest.fixture
def parsing():
    from apps.legislature import deputy_identity_parsing as modulo

    return modulo


def linha(**mudancas):
    return {**VALIDA, **mudancas}


def sem(coluna):
    return {k: v for k, v in VALIDA.items() if k != coluna}


# --- Linha válida e limites reais ---


def test_linha_valida_vira_os_campos_internos_e_o_id_vem_da_uri(parsing):
    assert parsing.parse_row(VALIDA) == {
        "camara_id": 204554,
        "civil_name": "Ana da Câmara",
        "birth_date": date(1980, 3, 4),
        "birth_state": "SP",
    }


def test_nome_civil_e_aparado_nas_pontas(parsing):
    row = parsing.parse_row(linha(nomeCivil="  Ana da Câmara  "))
    assert row["civil_name"] == "Ana da Câmara"


def test_data_e_uf_aparadas_nas_pontas_sao_aceitas(parsing):
    # Como no parser do TSE: o texto é aparado antes do formato (o arquivo real não traz espaços).
    row = parsing.parse_row(linha(dataNascimento=" 1980-03-04 ", ufNascimento=" SP "))
    assert (row["birth_date"], row["birth_state"]) == (date(1980, 3, 4), "SP")


def test_data_e_uf_vazias_viram_none_e_vazio(parsing):
    row = parsing.parse_row(linha(dataNascimento="", ufNascimento=""))
    assert (row["birth_date"], row["birth_state"]) == (None, "")


def test_data_e_uf_ausentes_ou_nulas_sao_opcionais(parsing):
    assert parsing.parse_row(sem("dataNascimento"))["birth_date"] is None
    assert parsing.parse_row(sem("ufNascimento"))["birth_state"] == ""
    assert parsing.parse_row(linha(dataNascimento=None))["birth_date"] is None
    assert parsing.parse_row(linha(ufNascimento=None))["birth_state"] == ""


def test_menor_e_maior_ano_real_e_uf_fora_das_27_sao_aceitos(parsing):
    assert parsing.parse_row(linha(dataNascimento="1753-01-01"))["birth_date"] == date(1753, 1, 1)
    assert parsing.parse_row(linha(dataNascimento="2001-12-31"))["birth_date"] == date(2001, 12, 31)
    # O arquivo real tem 1 código de 2 letras maiúsculas fora das 27 UFs em 6 linhas.
    assert parsing.parse_row(linha(ufNascimento="ZZ"))["birth_state"] == "ZZ"


def test_nome_civil_no_teto_do_campo_e_aceito_sem_corte(parsing):
    nome = "N" * 100
    assert parsing.parse_row(linha(nomeCivil=nome))["civil_name"] == nome


# --- Recusa: a mensagem cita só a coluna ---


@pytest.mark.parametrize(
    "valor",
    [
        sem("uri"),
        None,
        "",
        " ",
        "204554",
        "https://dadosabertos.camara.leg.br/api/v2/deputados/",
        "http://dadosabertos.camara.leg.br/api/v2/deputados/204554",
        "https://dadosabertos.camara.leg.br/api/v2/deputados/204554/",
        "https://dadosabertos.camara.leg.br/api/v2/deputados/204554?x=1",
        "https://dadosabertos.camara.leg.br/api/v2/deputados/20455a",
        "https://dadosabertos.camara.leg.br/api/v2/deputados/0",
        "https://dadosabertos.camara.leg.br/api/v2/deputados/-7",
        "https://dadosabertos.camara.leg.br/api/v2/deputados/2147483648",
        "https://dadosabertos.camara.leg.br/api/v2/deputados/12345678901",
        "https://dadosabertos.camara.leg.br/api/v2/deputados/٢٠٤٥٥٤",
        " https://dadosabertos.camara.leg.br/api/v2/deputados/204554",
        204554,
    ],
    ids=[
        "ausente",
        "nulo",
        "vazio",
        "espaco",
        "so_o_id",
        "sem_id",
        "http",
        "barra_final",
        "query",
        "letra_no_id",
        "zero",
        "negativo",
        "acima_do_int32",
        "onze_digitos",
        "digitos_nao_ascii",
        "espaco_antes",
        "inteiro",
    ],
)
def test_uri_invalida_recusa_citando_so_a_coluna_uri(parsing, valor):
    with pytest.raises(parsing.RowError) as erro:
        parsing.parse_row(linha(uri=valor))
    assert erro.value.column == "uri"


@pytest.mark.parametrize(
    "valores",
    [
        sem("nomeCivil"),
        linha(nomeCivil=None),
        linha(nomeCivil=""),
        linha(nomeCivil="   "),
        linha(nomeCivil="N" * 101),
        linha(nomeCivil="Ana\nCâmara"),
        linha(nomeCivil="Ana\x00Câmara"),
        linha(nomeCivil=123),
    ],
    ids=[
        "ausente",
        "nulo",
        "vazio",
        "so_espacos",
        "101_caracteres",
        "quebra_de_linha",
        "nul",
        "inteiro",
    ],
)
def test_nome_civil_invalido_recusa_citando_so_a_coluna(parsing, valores):
    with pytest.raises(parsing.RowError) as erro:
        parsing.parse_row(valores)
    assert erro.value.column == "nomeCivil"


@pytest.mark.parametrize(
    "valor",
    [
        "04/03/1980",
        "1980-3-4",
        "19800304",
        "1980-02-30",
        "1980-13-01",
        "1980-00-10",
        "0000-01-01",
        "1980-03-04T00:00:00",
        "Não divulgável",
        19800304,
        True,
    ],
    ids=[
        "dd_mm_aaaa",
        "sem_zero",
        "sem_separador",
        "fevereiro_30",
        "mes_13",
        "mes_0",
        "ano_0",
        "com_hora",
        "marcador",
        "inteiro",
        "booleano",
    ],
)
def test_data_invalida_recusa_citando_so_a_coluna_data(parsing, valor):
    with pytest.raises(parsing.RowError) as erro:
        parsing.parse_row(linha(dataNascimento=valor))
    assert erro.value.column == "dataNascimento"
    assert erro.value.__context__ is None and erro.value.__cause__ is None


@pytest.mark.parametrize(
    "valor",
    ["sp", "Sp", "SPX", "S", "S1", "1P", "São Paulo", " SPX ", 12, True],
    ids=[
        "minuscula",
        "caixa_mista",
        "tres_letras",
        "uma_letra",
        "digito",
        "numero_no_inicio",
        "nome_estado",
        "tres_com_espaco",
        "inteiro",
        "booleano",
    ],
)
def test_uf_invalida_recusa_citando_so_a_coluna_uf(parsing, valor):
    with pytest.raises(parsing.RowError) as erro:
        parsing.parse_row(linha(ufNascimento=valor))
    assert erro.value.column == "ufNascimento"


def test_a_mensagem_de_recusa_nao_cita_o_valor(parsing):
    with pytest.raises(parsing.RowError) as erro:
        parsing.parse_row(linha(nomeCivil="VALOR-SECRETO-" * 20))
    assert str(erro.value) == "coluna inválida: nomeCivil"
    assert "VALOR-SECRETO" not in str(erro.value)
