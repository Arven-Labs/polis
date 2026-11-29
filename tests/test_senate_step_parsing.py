"""Leitura de uma linha do bruto de `senado/informes`, sem banco (ADR 0037, molde do ADR 0036).

Dado externo, falha fechada, erro só com o NOME da coluna. O bruto guarda tudo como TEXTO; coluna
opcional ausente chega como "". Dados sintéticos, no formato medido em 2026-11-29: `data` em
`aaaa-mm-dd hh:mm:ss` (com espaço), sem fuso, gravada como horário de Brasília (não verificado,
como o ADR 0034). As siglas: texto normalizado para NFC, só letras do alfabeto latino, dígitos
ASCII, `_`, `-`, `(` e `)`, com ao menos uma letra, de 1 a 40 caracteres depois do NFC (o limite da
coluna no modelo; a coleta usa o mesmo, `MAX_ACRONYM_CHARS = 40`, json_senado_informes.py:72).
"""

import unicodedata
from datetime import UTC, datetime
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


def test_coluna_extra_com_valor_nao_vazio_e_ruim_e_ignorada():
    resultado = parse_row(bruto(**{"?descricao": "3", "?coluna_nova": SEGREDO}))

    assert resultado == parse_row(bruto())
    assert SEGREDO not in repr(resultado)


def test_ente_vazio_ou_ausente_recusa_com_o_nome_da_coluna():
    assert erro_de(bruto(ente_sigla="")).column == "ente_sigla"
    assert erro_de(sem("ente_sigla")).column == "ente_sigla"


@pytest.mark.parametrize("coluna", ["processo", "id", "data"])
def test_coluna_obrigatoria_vazia_ou_ausente_recusa(coluna):
    assert erro_de(bruto(**{coluna: ""})).column == coluna
    assert erro_de(sem(coluna)).column == coluna


@pytest.mark.parametrize(
    "sigla",
    ["Mesa", "AUDIÊNCIA", "AGINCL(RQ)", "APRCD(DT)", "CCJ", "a-b_1", "APROV_APRES_PLEN"],
)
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


CAMPO_DA_SIGLA = {
    "colegiado_sigla": "collegiate_acronym",
    "ente_sigla": "entity_acronym",
    "situacao_sigla": "situation_acronym",
}


@pytest.mark.parametrize("coluna", list(CAMPO_DA_SIGLA))
def test_sigla_decomposta_e_normalizada_para_nfc_antes_de_validar_e_de_gravar(coluna):
    decomposta = unicodedata.normalize("NFD", "AUDIÊNCIA")
    assert decomposta != "AUDIÊNCIA" and len(decomposta) == 10

    gravada = parse_row(bruto(**{coluna: decomposta}))[CAMPO_DA_SIGLA[coluna]]

    assert gravada == "AUDIÊNCIA"
    assert unicodedata.is_normalized("NFC", gravada)


def test_o_limite_de_40_caracteres_conta_depois_da_normalizacao():
    decomposta = unicodedata.normalize("NFD", "Ê" * 40)
    assert len(decomposta) == 80
    assert parse_row(bruto(ente_sigla=decomposta))["entity_acronym"] == "Ê" * 40
    assert erro_de(bruto(ente_sigla=unicodedata.normalize("NFD", "Ê" * 41))).column == "ente_sigla"


@pytest.mark.parametrize(
    "sigla",
    [
        "CCЈ",  # cirílico "Је": parece um J
        "СCJ",  # cirílico "С": parece um C
        "ΣCJ",  # grego sigma maiúsculo
        "委员会",
        "Ａ",  # A de largura total: o nome Unicode não começa com LATIN
        "x̂",  # letra sem forma pré-composta, com marca combinante
        "̂",  # marca combinante sozinha
    ],
)
@pytest.mark.parametrize("coluna", list(CAMPO_DA_SIGLA))
def test_letra_que_nao_e_do_alfabeto_latino_recusa(coluna, sigla):
    assert erro_de(bruto(**{coluna: sigla})).column == coluna


@pytest.mark.parametrize(
    ("letra", "aceita"),
    [
        ("ß", True),
        ("Æ", True),
        ("ı", True),
        ("ſ", True),
        ("Ʒ", True),
        ("ª", False),
        ("º", False),
        ("ℓ", False),
        ("Ａ", False),  # largura total
        ("𝐀", False),  # A matemático em negrito
    ],
)
def test_escolhas_sobre_letras_latinas_sao_decisao_registrada(letra, aceita):
    """Decisão registrada, a rever com o dono se a fonte trouxer "1ª".

    A regra é "o nome Unicode da letra começa com LATIN": letras latinas de outras línguas
    (`ß`, `Æ`, `ı`, `ſ`, `Ʒ`) passam; indicadores ordinais, símbolo de letra, largura total e
    alfabeto matemático (`ª`, `º`, `ℓ`, `Ａ`, `𝐀`) recusam. Não é medido que a fonte use qualquer
    uma delas: o teste só documenta o que o código faz.
    """
    sigla = f"CC{letra}"
    if aceita:
        assert parse_row(bruto(ente_sigla=sigla))["entity_acronym"] == sigla
    else:
        assert erro_de(bruto(ente_sigla=sigla)).column == "ente_sigla"


@pytest.mark.parametrize("sigla", ["CCJ٣", "CCJ²", "CCJ１", "CCJ४"])
@pytest.mark.parametrize("coluna", list(CAMPO_DA_SIGLA))
def test_digito_que_nao_e_ascii_recusa(coluna, sigla):
    assert erro_de(bruto(**{coluna: sigla})).column == coluna


@pytest.mark.parametrize("sigla", ["12345678901", "12345678901234", "123", "(-)", "_", "1_2-3"])
@pytest.mark.parametrize("coluna", list(CAMPO_DA_SIGLA))
def test_sigla_sem_nenhuma_letra_recusa(coluna, sigla):
    assert erro_de(bruto(**{coluna: sigla})).column == coluna


def test_sigla_com_uma_letra_e_dados_em_volta_passa():
    assert parse_row(bruto(ente_sigla="1A"))["entity_acronym"] == "1A"
    assert parse_row(bruto(ente_sigla="(a)"))["entity_acronym"] == "(a)"


def test_informe_de_horario_de_verao_grava_com_offset_menos_2():
    horario = parse_row(bruto(data="2015-01-15 12:00:00"))["occurred_at"]
    assert horario.utcoffset().total_seconds() == -2 * 3600


def test_informe_fora_do_horario_de_verao_grava_com_offset_menos_3():
    horario = parse_row(bruto(data="2026-03-05 12:00:00"))["occurred_at"]
    assert horario.utcoffset().total_seconds() == -3 * 3600


@pytest.mark.parametrize(
    "data",
    [
        "9999-12-31 23:59:59",  # estoura OverflowError ao converter para UTC (a partir de 21:00)
        "9999-12-31 21:00:00",
        "0001-01-01 00:00:00",
        "1987-12-31 23:59:59",
        "2101-01-01 00:00:00",
    ],
)
def test_data_fora_da_faixa_de_1988_a_2100_recusa_a_coluna(data):
    assert erro_de(bruto(data=data)).column == "data"


@pytest.mark.parametrize(
    "data",
    ["1988-01-01 00:00:00", "2015-02-21 23:30:00", "2026-03-05 14:30:00", "2100-12-31 23:59:59"],
)
def test_data_dentro_da_faixa_passa_e_converte_para_utc(data):
    horario = parse_row(bruto(data=data))["occurred_at"]
    assert horario.year == int(data[:4])
    horario.astimezone(UTC)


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
