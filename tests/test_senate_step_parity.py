"""Paridade das duas cópias da regra de sigla e de data/hora do informe do Senado (ADR 0037).

A Sessão 132 manteve duas cópias da regra e decidiu garantir a paridade por teste:
- a coleta, `apps/sources/json_senado_informes.py`: `_acronym` e `_date_time`, que levantam
  `InvalidJsonError`, aplicados por `_project` à data e aos três pontos de sigla do informe
  (`colegiado.sigla`, `enteAdministrativo.sigla` e `siglaSituacaoIniciada`);
- a normalização, `apps/legislature/senate_step_parsing.py`: `parse_row`, que chama `_occurred_at`
  e `_acronym` e levanta `RowError` com o nome da coluna.
`_acronym`, `_date_time` e `_project` da coleta são privados e o teste os importa de propósito: são
a regra que a coleta aplica. Do lado da normalização entra a função pública `parse_row`, com uma
linha do bruto em que só a coluna do caso muda, para que o teto venha do `max_length` do modelo,
como em produção.

Cada caso da tabela roda nos DOIS lados e compara com o mesmo esperado, numa tupla
`(coleta, parsing)`: aceita com o valor normalizado (a sigla em NFC; a data como a coleta a grava,
e o `occurred_at` do parsing formatado de volta em `aaaa-mm-dd hh:mm:ss`) ou recusa. A recusa
confere a premissa: no parsing, que a coluna recusada é a do caso (`RowError.column`); na coleta,
que a mensagem é a da sigla ou a da data. A tabela de siglas usa o ente (a sigla obrigatória); uma
amostra passa pelas TRÊS colunas do parsing e pelos três pontos do `_project`.

O teto LIDO no código é o mesmo nos dois lados, 40: a constante `MAX_ACRONYM_CHARS` da coleta e o
`max_length` das três siglas de `SenateProcessStep`, que o `parse_row` passa ao `_acronym`. A coleta
não tem teto de 24: o caso de 25 caracteres passa nos dois.

A ausência tem semântica diferente de propósito e não entra na comparação por igual: a coleta
OMITE a chave opcional ausente (`_project`) e recusa a sigla `""` presente na fonte (`_acronym`); o
parsing recebe a coluna opcional ausente como `""` (o leitor a converte) e a grava em branco
(`_acronym` com `required=False`). Os testes de ausência e de vazio afirmam cada lado.

Duas divergências reais, não decididas, ficam num teste que afirma o comportamento de hoje de cada
lado, e são inalcançáveis por motivos diferentes:
- a subclasse de `str` (`isinstance` na coleta, `type(...) is str` no parsing) é inalcançável por
  natureza: a coleta lê a fonte com `json.loads` (`_load_object`) e o parsing recebe
  `RawRecord.values`, um `JSONField` que o Django decodifica com `json`, e o `json` só produz `str`
  exato;
- a hora `24:00:00` (o `datetime.fromisoformat` do Python 3.14, em `_occurred_at`, a lê como a
  meia-noite do dia seguinte; o `datetime(*parts)` de `_date_time` a recusa) é inalcançável SÓ
  enquanto a coleta for o único escritor do bruto de `senado/informes` e a recusar: se vier outro
  escritor de `RawRecord`, o parsing grava `2024-01-01 24:00:00` como 00:00 de 2024-01-02.

O que faria este teste falhar é análise de LEITURA do código, não execução: trocar `<=` por `<` na
faixa de ano de UMA das cópias (`_date_time` ou `_occurred_at`) recusa naquele lado o caso de 1988
ou o de 2100; tirar o `unicodedata.normalize("NFC", ...)` de um dos `_acronym` recusa o caso
decomposto, porque a marca combinante não é letra latina; mudar `MAX_ACRONYM_CHARS` ou o
`max_length` de uma sigla derruba o caso de 40 ou o de 41 e o teste das constantes.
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


INFORME = {"id": 1, "data": "2026-03-05 14:30:00", "enteAdministrativo": {"sigla": "SLSF"}}


def informe_com(coluna, valor):
    """O informe bruto com `valor` no ponto do `_project` que grava `coluna`; o resto é válido."""
    if coluna == "colegiado_sigla":
        return {**INFORME, "colegiado": {"sigla": valor}}
    if coluna == "ente_sigla":
        return {**INFORME, "enteAdministrativo": {"sigla": valor}}
    return {**INFORME, "siglaSituacaoIniciada": valor}


def sigla_no_project(valor, coluna):
    try:
        projetado, _ = coleta._project(informe_com(coluna, valor))
    except InvalidJsonError as erro:
        assert str(erro) == "sigla fora do formato"
        return RECUSA
    return projetado[coluna]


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
    pytest.param("CCJ/SF", RECUSA, id="barra"),
    pytest.param("A", "A", id="1-caractere"),
    pytest.param("Ａ", RECUSA, id="letra-de-largura-total"),
    pytest.param("✝", RECUSA, id="cruz-latina-e-simbolo"),
    pytest.param("CC✝", RECUSA, id="cruz-latina-depois-de-letras"),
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
    assert (sigla_na_coleta(valor), sigla_no_parsing(valor)) == (esperado, esperado)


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
    pytest.param("2024-01-01 10:00:00\n", RECUSA, id="quebra-de-linha-no-fim"),
    pytest.param("01/01/2024 10:00:00", RECUSA, id="dia-mes-ano"),
    pytest.param("２０２４-01-01 10:00:00", RECUSA, id="digito-de-largura-total"),
    pytest.param("", RECUSA, id="vazio"),
    pytest.param(None, RECUSA, id="nulo"),
    pytest.param(1704067200, RECUSA, id="numero"),
]


@pytest.mark.parametrize(("valor", "esperado"), DATAS)
def test_a_data_tem_o_mesmo_resultado_na_coleta_e_no_parsing(valor, esperado):
    assert (data_na_coleta(valor), data_no_parsing(valor)) == (esperado, esperado)


def test_premissa_a_forma_decomposta_difere_da_composta():
    assert (len(DECOMPOSTA), len(COMPOSTA)) == (7, 5)
    assert len(unicodedata.normalize("NFD", CEDILHA_40)) == 80


def test_o_teto_da_sigla_e_40_nos_dois_lados():
    campo = SenateProcessStep._meta.get_field
    assert coleta.MAX_ACRONYM_CHARS == 40
    assert [campo(nome).max_length for nome in CAMPO.values()] == [40, 40, 40]


@pytest.mark.parametrize("coluna", list(CAMPO))
@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        pytest.param(DECOMPOSTA, COMPOSTA, id="nfd-vira-nfc"),
        pytest.param("A" * 41, RECUSA, id="41-caracteres"),
        pytest.param("ΣΦ", RECUSA, id="letras-gregas"),
    ],
)
def test_a_amostra_tem_o_mesmo_resultado_nas_tres_siglas(coluna, valor, esperado):
    assert (sigla_no_project(valor, coluna), sigla_no_parsing(valor, coluna)) == (
        esperado,
        esperado,
    )


@pytest.mark.parametrize(
    ("coluna", "no_parsing"),
    [
        pytest.param("colegiado_sigla", "", id="colegiado-em-branco-no-parsing"),
        pytest.param("situacao_sigla", "", id="situacao-em-branco-no-parsing"),
        pytest.param("ente_sigla", RECUSA, id="ente-obrigatorio-recusa-nos-dois"),
    ],
)
def test_a_sigla_vazia_recusa_na_coleta_e_no_parsing_so_a_opcional_passa(coluna, no_parsing):
    """Semântica de ausência diferente de propósito: na coleta, ausente é a chave omitida."""
    assert (sigla_no_project("", coluna), sigla_no_parsing("", coluna)) == (RECUSA, no_parsing)


def test_na_coleta_a_sigla_opcional_ausente_e_omitida():
    projetado, _ = coleta._project({**INFORME, "colegiado": {}})
    assert projetado == {"id": "1", "data": "2026-03-05 14:30:00", "ente_sigla": "SLSF"}


@pytest.mark.parametrize(
    ("valor", "na_coleta", "no_parsing"),
    [
        pytest.param("2024-01-01 24:00:00", RECUSA, "2024-01-02 00:00:00", id="dia-seguinte"),
        pytest.param("1987-12-31 24:00:00", RECUSA, "1988-01-01 00:00:00", id="vira-1988"),
        pytest.param("2100-12-31 24:00:00", RECUSA, RECUSA, id="vira-2101-recusa-nos-dois"),
    ],
)
def test_divergencia_conhecida_a_hora_24_so_passa_no_parsing(valor, na_coleta, no_parsing):
    """Divergência real, não decidida: alcançável se outro escritor gravar o bruto."""
    assert (data_na_coleta(valor), data_no_parsing(valor)) == (na_coleta, no_parsing), (
        "uma das cópias mudou ou o fromisoformat do Python mudou: a divergência precisa de decisão"
    )


class TextoDerivado(str):
    """Subclasse de `str`: o `json` nunca a produz, mas as duas cópias a tratam ao contrário."""


def test_divergencia_conhecida_subclasse_de_str_so_passa_na_coleta():
    """Divergência real, não decidida: se uma cópia mudar, este teste falha e a escolha aparece."""
    sigla = TextoDerivado("SLSF")
    data = TextoDerivado("2026-03-05 14:30:00")
    assert (sigla_na_coleta(sigla), sigla_no_parsing(sigla)) == ("SLSF", RECUSA)
    assert (data_na_coleta(data), data_no_parsing(data)) == ("2026-03-05 14:30:00", RECUSA)
