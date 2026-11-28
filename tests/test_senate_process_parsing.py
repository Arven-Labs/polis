"""Leitura de uma linha do bruto de `senado/processos`, sem banco (ADR 0036, molde do ADR 0033).

Dado externo, falha fechada, erro só com o NOME da coluna. O bruto guarda tudo como TEXTO, como o
leitor JSON grava; coluna opcional ausente chega como "". Dados sintéticos, nos formatos medidos
em 2026-11-28: datas `aaaa-mm-dd`, `dataUltimaAtualizacao` com `T` e fração de 0 a 6 dígitos, sem
fuso (gravada como horário de Brasília, não verificado, como o ADR 0034).
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

BRASILIA = ZoneInfo("America/Sao_Paulo")
SEGREDO = "valor-de-linha-que-nao-pode-vazar"


def bruto(**extra):
    base = {
        "id": "8986903",
        "codigoMateria": "151547",
        "identificacao": "PL 21/2020",
        "ementa": "Estabelece fundamentos para algo.",
        "tipoDocumento": "Projeto de Lei Ordinária",
        "dataApresentacao": "2021-09-30",
        "situacaoAtual": "MATÉRIA COM A RELATORIA",
        "dataSituacaoAtual": "2021-10-01",
        "dataUltimaAtualizacao": "2024-09-13T13:53:20.195",
        "urlDocumento": "https://legis.example.org/documento/1",
    }
    return {**base, **extra}


def sem(coluna):
    dado = bruto()
    del dado[coluna]
    return dado


def parse_row(values):
    """O parser, importado só ao usar: cada teste falha por si."""
    from apps.legislature.senate_process_parsing import parse_row as parser

    return parser(values)


def erro_de(values):
    from apps.legislature.parsing import RowError

    with pytest.raises(RowError) as erro:
        parse_row(values)
    return erro.value


def test_linha_completa_vira_os_campos_do_modelo():
    assert parse_row(bruto()) == {
        "process_id": 8986903,
        "matter_id": 151547,
        "identification": "PL 21/2020",
        "summary": "Estabelece fundamentos para algo.",
        "document_type": "Projeto de Lei Ordinária",
        "presented_on": date(2021, 9, 30),
        "situation": "MATÉRIA COM A RELATORIA",
        "situation_on": date(2021, 10, 1),
        "updated_at_source": datetime(2024, 9, 13, 13, 53, 20, 195000, tzinfo=BRASILIA),
        "document_url": "https://legis.example.org/documento/1",
    }


def test_os_campos_devolvidos_sao_os_do_modelo_sem_id_nem_execucao():
    from apps.legislature.models import SenateProcess

    campos = {f.name for f in SenateProcess._meta.get_fields()} - {"id", "ingestion_run"}
    assert set(parse_row(bruto())) == campos


def test_o_horario_sem_fuso_e_gravado_como_horario_de_brasilia():
    horario = parse_row(bruto())["updated_at_source"]
    assert horario.utcoffset().total_seconds() == -3 * 3600


@pytest.mark.parametrize(
    ("texto", "microssegundos"),
    [
        ("2026-10-21T17:09:43", 0),
        ("2026-10-21T17:09:43.9", 900000),
        ("2026-10-21T17:09:43.956", 956000),
        ("2026-10-21T17:09:43.123456", 123456),
    ],
)
def test_a_fracao_de_segundo_tem_de_0_a_6_digitos(texto, microssegundos):
    horario = parse_row(bruto(dataUltimaAtualizacao=texto))["updated_at_source"]
    assert (horario.second, horario.microsecond) == (43, microssegundos)


@pytest.mark.parametrize(
    "texto",
    [
        "2026-10-21 17:09:43",
        "2026-10-21",
        "2026-10-21T17:09:43Z",
        "2026-10-21T17:09:43+00:00",
        "2026-13-21T17:09:43",
        "2026-10-21T25:09:43",
        "2026-10-21T17:09:43.1234567",
        "21/10/2026 17:09",
    ],
)
def test_data_e_hora_fora_do_formato_recusa_a_coluna(texto):
    assert erro_de(bruto(dataUltimaAtualizacao=texto)).column == "dataUltimaAtualizacao"


def test_colunas_opcionais_vazias_viram_vazio_ou_nulo():
    dado = bruto(situacaoAtual="", dataSituacaoAtual="", dataUltimaAtualizacao="", urlDocumento="")
    resultado = parse_row(dado)
    assert resultado["situation"] == ""
    assert resultado["situation_on"] is None
    assert resultado["updated_at_source"] is None
    assert resultado["document_url"] == ""


@pytest.mark.parametrize("coluna", ["id", "codigoMateria", "identificacao", "tipoDocumento"])
def test_coluna_obrigatoria_vazia_ou_ausente_recusa(coluna):
    assert erro_de(bruto(**{coluna: ""})).column == coluna
    assert erro_de(sem(coluna)).column == coluna


def test_data_de_apresentacao_vazia_ou_ausente_recusa():
    assert erro_de(bruto(dataApresentacao="")).column == "dataApresentacao"
    assert erro_de(sem("dataApresentacao")).column == "dataApresentacao"


@pytest.mark.parametrize("coluna", ["id", "codigoMateria"])
@pytest.mark.parametrize("texto", ["0", "-1", "1.5", "１２", "12 ", "abc", "2147483648"])
def test_codigo_que_nao_e_inteiro_positivo_ascii_recusa(coluna, texto):
    assert erro_de(bruto(**{coluna: texto})).column == coluna


@pytest.mark.parametrize("coluna", ["dataApresentacao", "dataSituacaoAtual"])
@pytest.mark.parametrize("texto", ["30/09/2021", "2021-02-30", "2021-9-3", "2021-09-30T00:00:00"])
def test_data_fora_do_formato_recusa(coluna, texto):
    assert erro_de(bruto(**{coluna: texto})).column == coluna


@pytest.mark.parametrize(
    ("coluna", "limite"),
    [
        ("identificacao", 60),
        ("tipoDocumento", 100),
        ("situacaoAtual", 200),
        ("urlDocumento", 500),
    ],
)
def test_texto_acima_do_limite_do_campo_recusa_e_no_limite_passa(coluna, limite):
    prefixo = "https://x.org/" if coluna == "urlDocumento" else ""
    no_limite = prefixo + "a" * (limite - len(prefixo))
    assert parse_row(bruto(**{coluna: no_limite}))
    assert erro_de(bruto(**{coluna: no_limite + "a"})).column == coluna


@pytest.mark.parametrize(
    "texto",
    [
        "javascript:alert(1)",
        "ftp://legis.example.org/x",
        "//legis.example.org/x",
        "https://legis.example.org/a b",
        "https://legis.example.org/a\tb",
        "legis.example.org/x",
    ],
)
def test_endereco_que_nao_e_http_ou_https_sem_espaco_recusa(texto):
    assert erro_de(bruto(urlDocumento=texto)).column == "urlDocumento"


def test_endereco_http_e_https_passam():
    assert parse_row(bruto(urlDocumento="http://legis.example.org/x"))["document_url"]
    assert parse_row(bruto(urlDocumento="https://legis.example.org/x"))["document_url"]


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("linha 1\nlinha 2", "linha 1 linha 2"),
        ("linha 1\r\nlinha 2", "linha 1 linha 2"),
        ("linha 1\rlinha 2", "linha 1 linha 2"),
        ("coluna 1\tcoluna 2", "coluna 1 coluna 2"),
        ("a b c", "a b c"),
    ],
)
def test_quebra_de_linha_e_tab_da_ementa_viram_um_espaco(entrada, esperado):
    assert parse_row(bruto(ementa=entrada))["summary"] == esperado


@pytest.mark.parametrize("controle", ["\x00", "\x1b", "\x7f", "\x0b"])
def test_outro_caractere_de_controle_na_ementa_recusa(controle):
    assert erro_de(bruto(ementa=f"texto{controle}texto")).column == "ementa"


def test_ementa_vazia_e_valida_e_o_teto_e_20000_caracteres():
    assert parse_row(bruto(ementa=""))["summary"] == ""
    assert len(parse_row(bruto(ementa="x" * 5104))["summary"]) == 5104
    assert len(parse_row(bruto(ementa="x" * 20_000))["summary"]) == 20_000
    assert erro_de(bruto(ementa="x" * 20_001)).column == "ementa"


def test_espacos_nas_pontas_sao_aparados():
    assert parse_row(bruto(identificacao="  PL 21/2020  "))["identification"] == "PL 21/2020"


def test_o_erro_cita_so_o_nome_da_coluna_nunca_o_valor():
    erro = erro_de(bruto(identificacao=SEGREDO * 5))
    assert erro.column == "identificacao"
    assert SEGREDO not in str(erro)
    erro = erro_de(bruto(urlDocumento="javascript:" + SEGREDO))
    assert SEGREDO not in str(erro)
