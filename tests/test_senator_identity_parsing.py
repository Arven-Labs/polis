"""Leitura de uma linha do bruto de `senado/senadores-identidade` (ADR 0047, fatia 1c).

Dado externo: o que sai do parser já cabe em `Senator`, e o erro cita só o NOME da coluna, nunca
o valor. Formato medido na API pública em 2026-12-24 (`project/fontes/senado.md`): códigos ASCII
de 1 a 4 dígitos; `NomeCompletoParlamentar` em 81/81 (13 a 39 caracteres); `DataNascimento` em
81/81 no formato `aaaa-mm-dd` (anos 1943 a 1984); `UfNaturalidade` em 73/81 (`[A-Z]{2}`, 25
valores distintos; 8 ausentes).
"""

from datetime import date

import pytest

VALIDA = {
    "CodigoParlamentar": "5895",
    "NomeCompletoParlamentar": "Ana Maria do Senado",
    "DataNascimento": "1970-05-06",
    "UfNaturalidade": "SP",
}


@pytest.fixture
def parsing():
    from apps.legislature import senator_identity_parsing as modulo

    return modulo


def linha(**mudancas):
    return {**VALIDA, **mudancas}


def sem(coluna):
    return {k: v for k, v in VALIDA.items() if k != coluna}


# --- Linha válida e limites reais ---


def test_linha_valida_vira_os_campos_internos(parsing):
    assert parsing.parse_row(VALIDA) == {
        "senate_id": 5895,
        "civil_name": "Ana Maria do Senado",
        "birth_date": date(1970, 5, 6),
        "birth_state": "SP",
    }


def test_nome_e_data_e_uf_sao_aparados_nas_pontas(parsing):
    row = parsing.parse_row(
        linha(
            NomeCompletoParlamentar="  Ana Maria do Senado  ",
            DataNascimento=" 1970-05-06 ",
            UfNaturalidade=" SP ",
        )
    )
    assert (row["civil_name"], row["birth_date"], row["birth_state"]) == (
        "Ana Maria do Senado",
        date(1970, 5, 6),
        "SP",
    )


def test_uf_vazia_ausente_ou_nula_vira_vazio(parsing):
    assert parsing.parse_row(linha(UfNaturalidade=""))["birth_state"] == ""
    assert parsing.parse_row(sem("UfNaturalidade"))["birth_state"] == ""
    assert parsing.parse_row(linha(UfNaturalidade=None))["birth_state"] == ""


def test_datas_dos_extremos_reais_e_uf_fora_das_27_sao_aceitas(parsing):
    assert parsing.parse_row(linha(DataNascimento="1943-01-01"))["birth_date"] == date(1943, 1, 1)
    assert parsing.parse_row(linha(DataNascimento="1984-12-31"))["birth_date"] == date(1984, 12, 31)
    # Sem faixa de ano (como o parser da Câmara): 1753 e 2001 passam.
    assert parsing.parse_row(linha(DataNascimento="1753-01-01"))["birth_date"] == date(1753, 1, 1)
    assert parsing.parse_row(linha(DataNascimento="2001-12-31"))["birth_date"] == date(2001, 12, 31)
    assert parsing.parse_row(linha(UfNaturalidade="ZZ"))["birth_state"] == "ZZ"


def test_nome_no_teto_do_campo_e_codigo_no_teto_do_int32_sao_aceitos(parsing):
    nome = "N" * 100
    row = parsing.parse_row(linha(NomeCompletoParlamentar=nome, CodigoParlamentar="2147483647"))
    assert row["civil_name"] == nome
    assert row["senate_id"] == 2147483647


# --- Recusa: a mensagem cita só a coluna ---


@pytest.mark.parametrize(
    "valor",
    [
        sem("CodigoParlamentar"),
        None,
        "",
        " ",
        "58a5",
        "58.5",
        "05895",
        "-7",
        "0",
        "0x1F",
        "٢٠٤٥٥٤",
        "9" * 20,
        "2147483648",
        5895,
        True,
    ],
    ids=[
        "ausente",
        "nulo",
        "vazio",
        "espaco",
        "letra",
        "decimal",
        "zero_a_esquerda",
        "negativo",
        "zero",
        "hexadecimal",
        "digitos_nao_ascii",
        "enorme",
        "acima_do_int32",
        "inteiro_fora_do_bruto",
        "booleano",
    ],
)
def test_codigo_invalido_recusa_citando_so_a_coluna(parsing, valor):
    with pytest.raises(parsing.RowError) as erro:
        parsing.parse_row(linha(CodigoParlamentar=valor))
    assert erro.value.column == "CodigoParlamentar"
    assert erro.value.__context__ is None and erro.value.__cause__ is None


@pytest.mark.parametrize(
    "valores",
    [
        sem("NomeCompletoParlamentar"),
        linha(NomeCompletoParlamentar=None),
        linha(NomeCompletoParlamentar=""),
        linha(NomeCompletoParlamentar="   "),
        linha(NomeCompletoParlamentar="N" * 101),
        linha(NomeCompletoParlamentar="Ana\nMaria"),
        linha(NomeCompletoParlamentar="Ana\x00Maria"),
        linha(NomeCompletoParlamentar=123),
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
    assert erro.value.column == "NomeCompletoParlamentar"


@pytest.mark.parametrize(
    "valor",
    [
        sem("DataNascimento"),
        None,
        "",
        "   ",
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
        "ausente",
        "nulo",
        "vazia",
        "so_espacos",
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
def test_data_invalida_recusa_citando_so_a_coluna(parsing, valor):
    with pytest.raises(parsing.RowError) as erro:
        parsing.parse_row(linha(DataNascimento=valor))
    assert erro.value.column == "DataNascimento"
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
def test_uf_invalida_recusa_citando_so_a_coluna(parsing, valor):
    with pytest.raises(parsing.RowError) as erro:
        parsing.parse_row(linha(UfNaturalidade=valor))
    assert erro.value.column == "UfNaturalidade"


def test_a_mensagem_de_recusa_nao_cita_o_valor(parsing):
    with pytest.raises(parsing.RowError) as erro:
        parsing.parse_row(linha(NomeCompletoParlamentar="VALOR-SECRETO-" * 20))
    assert str(erro.value) == "coluna inválida: NomeCompletoParlamentar"
    assert "VALOR-SECRETO" not in str(erro.value)
