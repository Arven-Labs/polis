"""Paridade das duas cópias da regra de sigla e de data/hora do informe do Senado (ADR 0037).

A Sessão 132 manteve duas cópias da regra e decidiu garantir a paridade por teste:
- a coleta, `apps/sources/json_senado_informes.py`: `_acronym` (linhas 98-121) e `_date_time`
  (linhas 124-136), que levantam `InvalidJsonError`;
- a normalização, `apps/legislature/senate_step_parsing.py`: `parse_row` (linhas 84-100), que
  chama `_occurred_at` (42-52) e `_acronym` (61-81) e levanta `RowError` com o nome da coluna.
`_acronym` e `_date_time` da coleta são privados e o teste os importa de propósito: são a regra que
a coleta aplica a cada sigla (`_project`, linhas 185, 189 e 191) e à data (linha 181). Do lado da
normalização entra a função pública `parse_row`, com uma linha do bruto em que só a coluna do caso
muda, para que o teto venha do `max_length` do modelo, como em produção.

Cada caso da tabela roda nos DOIS lados e compara com o mesmo esperado: aceita com o valor
normalizado (a sigla em NFC; a data como a coleta a grava, e o `occurred_at` do parsing formatado
de volta em `aaaa-mm-dd hh:mm:ss`) ou recusa. A recusa confere a premissa: no parsing, que a coluna
recusada é a do caso (`RowError.column`); na coleta, que a mensagem é a da sigla ou a da data.

O teto LIDO no código é o mesmo nos dois lados, 40: `MAX_ACRONYM_CHARS = 40`
(json_senado_informes.py:72) e `max_length=40` nas três siglas (apps/legislature/models.py:328-330),
que o `parse_row` passa ao `_acronym` (senate_step_parsing.py:91-99). A coleta não tem teto de 24:
o caso de 25 caracteres passa nos dois.

A ausência tem semântica diferente de propósito e fica fora da tabela: a coleta OMITE a chave
opcional ausente (`_project`, linhas 182-191) e recusa a sigla `""` presente na fonte (`_acronym`,
linha 110); o parsing recebe a coluna opcional ausente como `""` (o leitor a converte) e a grava em
branco (senate_step_parsing.py:66-69). Os testes de ausência afirmam cada lado separadamente.

Duas divergências reais, não decididas, ficam fora da tabela, num teste que afirma o comportamento
de hoje de cada lado: a hora `24:00:00` (o `datetime.fromisoformat` do Python 3.14 a lê como a
meia-noite do dia seguinte, senate_step_parsing.py:47; o `datetime(*parts)` da coleta a recusa,
json_senado_informes.py:133) e a subclasse de `str` (`isinstance` na coleta, linhas 107 e 126;
`type(...) is str` no parsing, linhas 44 e 63). Pelo caminho da carga nenhuma das duas chega ao
parsing: a coleta roda antes e o arquivo é relido pelo `json`, que só produz `str`.

O que faria este teste falhar (conferido no código): trocar `<=` por `<` na faixa de ano de UMA das
cópias (`FIRST_YEAR <= parts[0] <= LAST_YEAR`, json_senado_informes.py:130, ou
`_FIRST_YEAR <= moment.year <= _LAST_YEAR`, senate_step_parsing.py:50) recusa naquele lado o caso
de 1988 ou o de 2100; tirar o `unicodedata.normalize("NFC", ...)` de uma delas (linha 109 ou 65)
recusa o caso decomposto, porque a marca combinante não é letra latina; mudar `MAX_ACRONYM_CHARS`
ou o `max_length` do ente derruba o caso de 40 ou o de 41, e o de qualquer das três siglas derruba
o teste das constantes.
"""

import unicodedata

import pytest

from apps.legislature.models import SenateProcessStep
from apps.legislature.parsing import RowError
from apps.legislature.senate_step_parsing import parse_row
from apps.sources import json_senado_informes as coleta
from apps.sources.json_list import InvalidJsonError

RECUSA = None
LINHA = {
    "processo": "8986903",
    "id": "5512345",
    "data": "2026-03-05 14:30:00",
    "ente_sigla": "SLSF",
}
CAMPO = {
    "colegiado_sigla": "collegiate_acronym",
    "ente_sigla": "entity_acronym",
    "situacao_sigla": "situation_acronym",
}
COMPOSTA = unicodedata.normalize("NFC", "SEÇÃO")
DECOMPOSTA = unicodedata.normalize("NFD", COMPOSTA)
CEDILHA_40 = unicodedata.normalize("NFC", "Ç" * 40)


def sigla_na_coleta(valor):
    try:
        return coleta._acronym(valor)
    except InvalidJsonError as erro:
        assert str(erro) == "sigla fora do formato"
        return RECUSA


def sigla_no_parsing(valor, coluna="ente_sigla"):
    try:
        campos = parse_row({**LINHA, coluna: valor})
    except RowError as erro:
        assert erro.column == coluna
        return RECUSA
    return campos[CAMPO[coluna]]


def data_na_coleta(valor):
    try:
        return coleta._date_time(valor)
    except InvalidJsonError as erro:
        assert str(erro).startswith("data ")
        return RECUSA


def data_no_parsing(valor):
    try:
        momento = parse_row({**LINHA, "data": valor})["occurred_at"]
    except RowError as erro:
        assert erro.column == "data"
        return RECUSA
    return momento.strftime("%Y-%m-%d %H:%M:%S")


SIGLAS = [
    pytest.param(DECOMPOSTA, COMPOSTA, id="nfd-vira-nfc"),
    pytest.param(COMPOSTA, COMPOSTA, id="nfc-fica-igual"),
    pytest.param("CCß", "CCß", id="letra-latina-fora-do-ascii"),
    pytest.param("12345678000190", RECUSA, id="so-digitos"),
    pytest.param("CDH2", "CDH2", id="letra-e-digito"),
    pytest.param("2CDH", "2CDH", id="digito-antes-da-letra"),
    pytest.param("AP_SF-(PLEN)", "AP_SF-(PLEN)", id="simbolos-permitidos"),
    pytest.param("_-()", RECUSA, id="so-simbolos"),
    pytest.param("SF.CCJ", RECUSA, id="ponto"),
    pytest.param("ΣΦ", RECUSA, id="letras-gregas"),
    pytest.param("СCJ", RECUSA, id="c-cirilico-com-cara-de-latino"),
    pytest.param("CCª", RECUSA, id="indicador-ordinal"),
    pytest.param("SF٣", RECUSA, id="digito-nao-ascii"),
    pytest.param("SF CCJ", RECUSA, id="espaco-no-meio"),
    pytest.param(" SF", RECUSA, id="espaco-no-inicio"),
    pytest.param("SF ", RECUSA, id="espaco-no-fim"),
    pytest.param("", RECUSA, id="vazio-na-sigla-obrigatoria"),
    pytest.param(None, RECUSA, id="nulo"),
    pytest.param(5, RECUSA, id="numero"),
    pytest.param(True, RECUSA, id="booleano"),
    pytest.param(["SF"], RECUSA, id="lista"),
    pytest.param({"sigla": "SF"}, RECUSA, id="objeto"),
    pytest.param("A" * 24, "A" * 24, id="24-caracteres"),
    pytest.param("A" * 25, "A" * 25, id="25-caracteres-passa-nos-dois"),
    pytest.param("A" * 40, "A" * 40, id="40-caracteres-o-teto"),
    pytest.param("A" * 41, RECUSA, id="41-caracteres"),
    pytest.param(
        unicodedata.normalize("NFD", CEDILHA_40), CEDILHA_40, id="teto-contado-depois-do-nfc"
    ),
]


@pytest.mark.parametrize(("valor", "esperado"), SIGLAS)
def test_a_sigla_tem_o_mesmo_resultado_na_coleta_e_no_parsing(valor, esperado):
    assert sigla_na_coleta(valor) == esperado
    assert sigla_no_parsing(valor) == esperado


DATAS = [
    pytest.param("1988-01-01 00:00:00", "1988-01-01 00:00:00", id="primeiro-instante-da-faixa"),
    pytest.param("2100-12-31 23:59:59", "2100-12-31 23:59:59", id="ultimo-instante-da-faixa"),
    pytest.param("1987-12-31 23:59:59", RECUSA, id="1987"),
    pytest.param("2101-01-01 00:00:00", RECUSA, id="2101"),
    pytest.param("9999-12-31 23:59:59", RECUSA, id="9999"),
    pytest.param("2024-02-29 10:00:00", "2024-02-29 10:00:00", id="29-de-fevereiro-bissexto"),
    pytest.param("2023-02-29 10:00:00", RECUSA, id="29-de-fevereiro-sem-bissexto"),
    pytest.param("2024-02-30 10:00:00", RECUSA, id="30-de-fevereiro"),
    pytest.param("2024-13-01 10:00:00", RECUSA, id="mes-13"),
    pytest.param("2024-01-01 23:60:00", RECUSA, id="minuto-60"),
    pytest.param("2024-01-01 23:59:60", RECUSA, id="segundo-60"),
    pytest.param("2024-01-01T10:00:00", RECUSA, id="com-t"),
    pytest.param("2024-01-01 10:00", RECUSA, id="sem-segundos"),
    pytest.param("2024-01-01", RECUSA, id="so-a-data"),
    pytest.param("2024-01-01 10:00:00-03:00", RECUSA, id="com-fuso"),
    pytest.param("2024-01-01 10:00:00.000", RECUSA, id="com-fracao"),
    pytest.param(" 2024-01-01 10:00:00", RECUSA, id="espaco-no-inicio"),
    pytest.param("01/01/2024 10:00:00", RECUSA, id="dia-mes-ano"),
    pytest.param("２０２４-01-01 10:00:00", RECUSA, id="digito-de-largura-total"),
    pytest.param("", RECUSA, id="vazio"),
    pytest.param(None, RECUSA, id="nulo"),
    pytest.param(1704067200, RECUSA, id="numero"),
]


@pytest.mark.parametrize(("valor", "esperado"), DATAS)
def test_a_data_tem_o_mesmo_resultado_na_coleta_e_no_parsing(valor, esperado):
    assert data_na_coleta(valor) == esperado
    assert data_no_parsing(valor) == esperado


def test_premissa_a_forma_decomposta_difere_da_composta():
    assert (len(DECOMPOSTA), len(COMPOSTA)) == (7, 5)
    assert len(unicodedata.normalize("NFD", CEDILHA_40)) == 80


def test_o_teto_da_sigla_e_40_nos_dois_lados():
    campo = SenateProcessStep._meta.get_field
    assert coleta.MAX_ACRONYM_CHARS == 40
    assert [campo(nome).max_length for nome in CAMPO.values()] == [40, 40, 40]


@pytest.mark.parametrize("coluna", ["colegiado_sigla", "situacao_sigla"])
def test_no_parsing_a_sigla_opcional_vazia_e_gravada_em_branco(coluna):
    assert sigla_no_parsing("", coluna) == ""


def test_na_coleta_a_sigla_opcional_ausente_e_omitida_e_a_vazia_recusa():
    informe = {
        "id": 1,
        "data": "2026-03-05 14:30:00",
        "colegiado": {},
        "enteAdministrativo": {"sigla": "SLSF"},
    }
    projetado, _ = coleta._project(informe)
    assert projetado == {"id": "1", "data": "2026-03-05 14:30:00", "ente_sigla": "SLSF"}
    with pytest.raises(InvalidJsonError, match="sigla fora do formato"):
        coleta._project({**informe, "colegiado": {"sigla": ""}})
    with pytest.raises(InvalidJsonError, match="sigla fora do formato"):
        coleta._project({**informe, "siglaSituacaoIniciada": ""})


@pytest.mark.parametrize(
    ("valor", "na_coleta", "no_parsing"),
    [
        pytest.param("2024-01-01 24:00:00", RECUSA, "2024-01-02 00:00:00", id="dia-seguinte"),
        pytest.param("1987-12-31 24:00:00", RECUSA, "1988-01-01 00:00:00", id="vira-1988"),
        pytest.param("2100-12-31 24:00:00", RECUSA, RECUSA, id="vira-2101-recusa-nos-dois"),
    ],
)
def test_divergencia_conhecida_a_hora_24_so_passa_no_parsing(valor, na_coleta, no_parsing):
    """Divergência real, não decidida: se uma cópia mudar, este teste falha e a escolha aparece."""
    assert data_na_coleta(valor) == na_coleta
    assert data_no_parsing(valor) == no_parsing


class TextoDerivado(str):
    """Subclasse de `str`: o `json` nunca a produz, mas as duas cópias a tratam ao contrário."""


def test_divergencia_conhecida_subclasse_de_str_so_passa_na_coleta():
    """Divergência real, não decidida: se uma cópia mudar, este teste falha e a escolha aparece."""
    sigla = TextoDerivado("SLSF")
    data = TextoDerivado("2026-03-05 14:30:00")
    assert sigla_na_coleta(sigla) == "SLSF"
    assert sigla_no_parsing(sigla) is RECUSA
    assert data_na_coleta(data) == "2026-03-05 14:30:00"
    assert data_no_parsing(data) is RECUSA
