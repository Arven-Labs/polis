"""Leitura de uma linha do bruto de `senado/informes`, sem banco (ADR 0037, molde do ADR 0036).

Dado externo, falha fechada, erro só com o NOME da coluna. O bruto guarda tudo como TEXTO; coluna
opcional ausente chega como "". Dados sintéticos, no formato medido em 2026-11-29: `data` em
`aaaa-mm-dd hh:mm:ss` (com espaço), sem fuso, gravada como horário de Brasília (não verificado,
como o ADR 0034). As siglas são letras Unicode, dígitos, `_`, `-`, `(` e `)`, de 1 a 40.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

BRASILIA = ZoneInfo("America/Sao_Paulo")
SEGREDO = "valor-de-linha-que-nao-pode-vazar"


def bruto(**extra):
    base = {
        "processo": "8986903",
        "id": "5512345",
        "data": "2026-03-05 14:30:00",
        "colegiado_sigla": "CCJ",
        "ente_sigla": "SLSF",
        "situacao_sigla": "APROV_APRES_PLEN",
    }
    return {**base, **extra}


def sem(coluna):
    dado = bruto()
    del dado[coluna]
    return dado


def parse_row(values):
    """O parser, importado só ao usar: cada teste falha por si."""
    from apps.legislature.senate_step_parsing import parse_row as parser

    return parser(values)


def erro_de(values):
    from apps.legislature.parsing import RowError

    with pytest.raises(RowError) as erro:
        parse_row(values)
    return erro.value


def test_linha_completa_vira_os_campos_do_modelo():
    assert parse_row(bruto()) == {
        "process_id": 8986903,
        "step_id": 5512345,
        "occurred_at": datetime(2026, 3, 5, 14, 30, 0, tzinfo=BRASILIA),
        "collegiate_acronym": "CCJ",
        "entity_acronym": "SLSF",
        "situation_acronym": "APROV_APRES_PLEN",
    }


def test_os_campos_devolvidos_sao_os_do_modelo_sem_id_nem_execucao():
    from apps.legislature.models import SenateProcessStep

    campos = {f.name for f in SenateProcessStep._meta.get_fields()} - {"id", "ingestion_run"}
    assert set(parse_row(bruto())) == campos


def test_o_horario_sem_fuso_e_gravado_como_horario_de_brasilia():
    horario = parse_row(bruto())["occurred_at"]
    assert (horario.hour, horario.minute) == (14, 30)
    assert horario.utcoffset().total_seconds() == -3 * 3600


def test_colegiado_e_situacao_vazios_viram_em_branco():
    resultado = parse_row(bruto(colegiado_sigla="", situacao_sigla=""))
    assert resultado["collegiate_acronym"] == ""
    assert resultado["situation_acronym"] == ""


def test_colegiado_e_situacao_ausentes_viram_em_branco():
    assert parse_row(sem("colegiado_sigla"))["collegiate_acronym"] == ""
    assert parse_row(sem("situacao_sigla"))["situation_acronym"] == ""


def test_coluna_extra_com_nome_de_alerta_e_ignorada():
    assert parse_row(bruto(**{"?descricao": ""})) == parse_row(bruto())


def test_ente_vazio_ou_ausente_recusa_com_o_nome_da_coluna():
    assert erro_de(bruto(ente_sigla="")).column == "ente_sigla"
    assert erro_de(sem("ente_sigla")).column == "ente_sigla"


@pytest.mark.parametrize("coluna", ["processo", "id", "data"])
def test_coluna_obrigatoria_vazia_ou_ausente_recusa(coluna):
    assert erro_de(bruto(**{coluna: ""})).column == coluna
    assert erro_de(sem(coluna)).column == coluna


@pytest.mark.parametrize("sigla", ["Mesa", "AUDIÊNCIA", "AGINCL(RQ)", "APRCD(DT)", "CCJ", "a-b_1"])
@pytest.mark.parametrize("coluna", ["colegiado_sigla", "ente_sigla", "situacao_sigla"])
def test_sigla_valida_passa_nas_tres_colunas(coluna, sigla):
    campo = {
        "colegiado_sigla": "collegiate_acronym",
        "ente_sigla": "entity_acronym",
        "situacao_sigla": "situation_acronym",
    }[coluna]
    assert parse_row(bruto(**{coluna: sigla}))[campo] == sigla


@pytest.mark.parametrize(
    "sigla",
    ["a b", " CCJ", "CCJ ", "x" * 41, "CCJ\x07", "CC\x00J", "CCJ\n", "CCJ\t", "A/B", "A.B", "A;B"],
)
@pytest.mark.parametrize("coluna", ["colegiado_sigla", "ente_sigla", "situacao_sigla"])
def test_sigla_invalida_recusa_nas_tres_colunas(coluna, sigla):
    assert erro_de(bruto(**{coluna: sigla})).column == coluna


@pytest.mark.parametrize("coluna", ["colegiado_sigla", "ente_sigla", "situacao_sigla"])
def test_sigla_de_40_caracteres_passa_e_de_41_recusa(coluna):
    assert parse_row(bruto(**{coluna: "x" * 40}))
    assert erro_de(bruto(**{coluna: "x" * 41})).column == coluna


@pytest.mark.parametrize(
    "data",
    [
        "2026-03-05T14:30:00",
        "2026-03-05",
        "2026-03-05 14:30",
        "2026-13-40 25:61:61",
        "2026-02-30 10:00:00",
        "2026-03-05 14:30:00Z",
        "2026-03-05 14:30:00.5",
        "2026-03-05 14:30:00\n",
        "٢٠٢٦-٠٣-٠٥ ١٤:٣٠:٠٠",
        "05/03/2026 14:30:00",
    ],
)
def test_data_fora_do_formato_recusa_a_coluna(data):
    assert erro_de(bruto(data=data)).column == "data"


@pytest.mark.parametrize("coluna", ["processo", "id"])
@pytest.mark.parametrize("texto", ["0", "-1", "2147483648", "1.5", "١٢٣", "12 ", "abc", "0x10"])
def test_codigo_que_nao_e_inteiro_positivo_ascii_recusa(coluna, texto):
    assert erro_de(bruto(**{coluna: texto})).column == coluna


@pytest.mark.parametrize("coluna", ["processo", "id"])
def test_codigo_no_limite_do_int32_passa(coluna):
    campo = {"processo": "process_id", "id": "step_id"}[coluna]
    assert parse_row(bruto(**{coluna: "1"}))[campo] == 1
    assert parse_row(bruto(**{coluna: "2147483647"}))[campo] == 2147483647


def test_o_erro_cita_so_o_nome_da_coluna_nunca_o_valor():
    erro = erro_de(bruto(ente_sigla=SEGREDO + " x"))
    assert erro.column == "ente_sigla"
    assert SEGREDO not in str(erro)
    erro = erro_de(bruto(data=SEGREDO))
    assert erro.column == "data"
    assert SEGREDO not in str(erro)
    erro = erro_de(bruto(id=SEGREDO))
    assert SEGREDO not in str(erro)
