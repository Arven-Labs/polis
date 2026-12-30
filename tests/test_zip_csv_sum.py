"""Testes de contrato do leitor que soma votos por candidato e turno (ADR 0039).

Dado sintético, no formato do `votacao_candidato_munzona_2026` do TSE medido em 2026-12-01
(`project/fontes/tse-votacao.md`): 50 colunas, uma linha por candidato × município × zona, e um
item `_BRASIL.csv` que repete as UFs e o `_BR`. O nome do candidato é um canário que nunca pode
aparecer na saída, nos contadores nem nas mensagens de erro.
"""

import csv
import inspect
import io
import zipfile

import pytest

from apps.sources.zip_csv import DuplicateColumnError, InvalidFormatError, MissingColumnError
from apps.sources.zip_csv_sum import ZipCsvSumReader

ALLOW = [
    "DT_GERACAO",
    "HH_GERACAO",
    "NR_TURNO",
    "CD_ELEICAO",
    "SQ_CANDIDATO",
    "QT_VOTOS_NOMINAIS",
    "QT_VOTOS_NOMINAIS_VALIDOS",
    "NM_TIPO_DESTINACAO_VOTOS",
]
HEADER = [
    "DT_GERACAO",
    "HH_GERACAO",
    "NR_TURNO",
    "CD_ELEICAO",
    "CD_MUNICIPIO",
    "NR_ZONA",
    "SQ_CANDIDATO",
    "NM_CANDIDATO",
    "QT_VOTOS_NOMINAIS",
    "QT_VOTOS_NOMINAIS_VALIDOS",
    "NM_TIPO_DESTINACAO_VOTOS",
]
BRASIL = "votacao_candidato_munzona_2026_BRASIL.csv"
CANARY = "CANARIO-NAO-VAZAR"
VALIDO = "Válido"
SUB_JUDICE = "Anulado sub judice"
ANULADO = "Anulado"
DESTINO_CANARIO = "DESTINO-CANARIO-NAO-VAZAR"


def linha(
    sq="100",
    turno="1",
    eleicao="6259",
    mun="1",
    zona="1",
    nom="300",
    val="300",
    dest=VALIDO,
    **extra,
):
    """Uma linha do arquivo, na ordem de HEADER."""
    campos = {
        "DT_GERACAO": "01/12/2026",
        "HH_GERACAO": "08:31:46",
        "NR_TURNO": turno,
        "CD_ELEICAO": eleicao,
        "CD_MUNICIPIO": mun,
        "NR_ZONA": zona,
        "SQ_CANDIDATO": sq,
        "NM_CANDIDATO": CANARY,
        "QT_VOTOS_NOMINAIS": nom,
        "QT_VOTOS_NOMINAIS_VALIDOS": val,
        "NM_TIPO_DESTINACAO_VOTOS": dest,
    }
    campos.update(extra)
    return [campos[coluna] for coluna in HEADER]


def csv_bytes(header, rows):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=";", quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("iso-8859-1")


def build_zip(path, items, *, compression=zipfile.ZIP_DEFLATED):
    with zipfile.ZipFile(path, "w", compression) as zf:
        for name, content in items.items():
            zf.writestr(name, content)
    return path


def zip_brasil(tmp_path, rows, header=HEADER):
    return build_zip(tmp_path / "a.zip", {BRASIL: csv_bytes(header, rows)})


def ler(path, allow=ALLOW, **opcoes):
    leitor = ZipCsvSumReader(path, allow, **opcoes)
    return leitor, list(leitor.rows())


def valores(rows):
    return [values for _, values in rows]


# --- A soma ---


def test_soma_os_municipios_do_mesmo_candidato_e_turno(tmp_path):
    caminho = zip_brasil(
        tmp_path,
        [linha(mun="1", nom="300", val="300"), linha(mun="2", zona="5", nom="200", val="150")],
    )
    _, rows = ler(caminho)
    assert valores(rows) == [
        {
            "DT_GERACAO": "01/12/2026",
            "HH_GERACAO": "08:31:46",
            "NR_TURNO": "1",
            "CD_ELEICAO": "6259",
            "SQ_CANDIDATO": "100",
            "QT_VOTOS_NOMINAIS": "500",
            "QT_VOTOS_NOMINAIS_VALIDOS": "450",
            "NM_TIPO_DESTINACAO_VOTOS": "Válido",
            "LINHAS_SOMADAS": "2",
        }
    ]
    assert rows[0][0] == BRASIL


def test_o_mesmo_candidato_nos_dois_turnos_vira_duas_linhas(tmp_path):
    caminho = zip_brasil(
        tmp_path,
        [
            linha(sq="7", turno="1", eleicao="6257", nom="1000", val="1000"),
            linha(sq="7", turno="2", eleicao="6258", nom="4000", val="4000"),
        ],
    )
    _, rows = ler(caminho)
    assert [(v["NR_TURNO"], v["QT_VOTOS_NOMINAIS"]) for v in valores(rows)] == [
        ("1", "1000"),
        ("2", "4000"),
    ]


def test_candidatos_diferentes_nao_se_misturam_e_saem_na_ordem_da_primeira_linha(tmp_path):
    caminho = zip_brasil(
        tmp_path,
        [linha(sq="200", nom="10", val="10"), linha(sq="100", nom="5", val="5"), linha(sq="200")],
    )
    _, rows = ler(caminho)
    assert [(v["SQ_CANDIDATO"], v["QT_VOTOS_NOMINAIS"]) for v in valores(rows)] == [
        ("200", "310"),
        ("100", "5"),
    ]


def test_soma_acima_de_int32_sai_exata(tmp_path):
    caminho = zip_brasil(
        tmp_path,
        [linha(nom="2000000000", val="2000000000"), linha(mun="2", nom="2000000000", val="0")],
    )
    _, rows = ler(caminho)
    assert valores(rows)[0]["QT_VOTOS_NOMINAIS"] == "4000000000"
    assert valores(rows)[0]["QT_VOTOS_NOMINAIS_VALIDOS"] == "2000000000"


def test_anulado_sub_judice_guarda_os_nominais_e_zero_validos(tmp_path):
    caminho = zip_brasil(tmp_path, [linha(sq="9", nom="145244", val="0")])
    _, rows = ler(caminho)
    assert valores(rows)[0]["QT_VOTOS_NOMINAIS"] == "145244"
    assert valores(rows)[0]["QT_VOTOS_NOMINAIS_VALIDOS"] == "0"


# --- A destinação dos votos (ADR 0039, fatia 1.5) ---


@pytest.mark.parametrize("destino", [VALIDO, SUB_JUDICE, ANULADO, "Válido (legenda)"])
def test_a_destinacao_do_candidato_sai_junto_com_a_soma(tmp_path, destino):
    caminho = zip_brasil(
        tmp_path, [linha(mun="1", dest=destino), linha(mun="2", zona="5", dest=destino)]
    )
    _, rows = ler(caminho)
    assert [v["NM_TIPO_DESTINACAO_VOTOS"] for v in valores(rows)] == [destino]
    assert [v["LINHAS_SOMADAS"] for v in valores(rows)] == ["2"]


def test_cada_candidato_sai_com_a_sua_destinacao_e_nao_com_a_da_primeira_linha(tmp_path):
    caminho = zip_brasil(
        tmp_path,
        [
            linha(sq="100", dest=VALIDO),
            linha(sq="200", dest=SUB_JUDICE),
            linha(sq="100", mun="2", dest=VALIDO),
            linha(sq="300", dest=ANULADO),
            linha(sq="200", mun="2", dest=SUB_JUDICE),
        ],
    )
    _, rows = ler(caminho)
    assert [(v["SQ_CANDIDATO"], v["NM_TIPO_DESTINACAO_VOTOS"]) for v in valores(rows)] == [
        ("100", VALIDO),
        ("200", SUB_JUDICE),
        ("300", ANULADO),
    ]


def test_o_mesmo_candidato_pode_ter_destinacao_diferente_em_turnos_diferentes(tmp_path):
    caminho = zip_brasil(
        tmp_path,
        [
            linha(sq="7", turno="1", eleicao="6257", dest=VALIDO),
            linha(sq="7", turno="2", eleicao="6258", dest=SUB_JUDICE),
        ],
    )
    _, rows = ler(caminho)
    assert [(v["NR_TURNO"], v["NM_TIPO_DESTINACAO_VOTOS"]) for v in valores(rows)] == [
        ("1", VALIDO),
        ("2", SUB_JUDICE),
    ]


# --- Qual item é lido ---


def test_so_o_item_brasil_e_lido_e_os_outros_nao_duplicam_o_voto(tmp_path):
    caminho = build_zip(
        tmp_path / "a.zip",
        {
            "votacao_candidato_munzona_2026_AC.csv": csv_bytes(HEADER, [linha(nom="70", val="70")]),
            "votacao_candidato_munzona_2026_BR.csv": csv_bytes(HEADER, [linha(nom="30", val="30")]),
            BRASIL: csv_bytes(
                HEADER, [linha(nom="70", val="70"), linha(mun="2", nom="30", val="30")]
            ),
            "leiame.pdf": b"%PDF-1.4",
        },
    )
    leitor, rows = ler(caminho)
    assert [v["QT_VOTOS_NOMINAIS"] for v in valores(rows)] == ["100"]
    assert [v["LINHAS_SOMADAS"] for v in valores(rows)] == ["2"]
    assert leitor.rows_read == 2


def test_zip_sem_o_item_brasil_falha(tmp_path):
    caminho = build_zip(
        tmp_path / "a.zip",
        {"votacao_candidato_munzona_2026_AC.csv": csv_bytes(HEADER, [linha()])},
    )
    with pytest.raises(InvalidFormatError):
        ler(caminho)


def test_zip_com_dois_itens_brasil_falha_em_vez_de_somar_os_dois(tmp_path):
    caminho = build_zip(
        tmp_path / "a.zip",
        {
            "um/votacao_candidato_munzona_2026_BRASIL.csv": csv_bytes(HEADER, [linha()]),
            "dois/votacao_candidato_munzona_2026_BRASIL.csv": csv_bytes(HEADER, [linha()]),
        },
    )
    with pytest.raises(InvalidFormatError):
        ler(caminho)


def test_o_tamanho_dos_outros_itens_nao_conta_para_o_teto_do_descomprimido(tmp_path):
    caminho = build_zip(
        tmp_path / "a.zip",
        {
            "votacao_candidato_munzona_2026_AC.csv": csv_bytes(HEADER, [linha()] * 50),
            BRASIL: csv_bytes(HEADER, [linha()]),
        },
    )
    _, rows = ler(caminho, max_uncompressed_bytes=500)
    assert len(rows) == 1


def test_tamanho_declarado_do_item_brasil_acima_do_teto_falha(tmp_path):
    caminho = zip_brasil(tmp_path, [linha()] * 50)
    with pytest.raises(InvalidFormatError):
        ler(caminho, max_uncompressed_bytes=500)


def test_o_teto_padrao_do_descomprimido_do_item_e_de_5_gib():
    padrao = inspect.signature(ZipCsvSumReader).parameters["max_uncompressed_bytes"].default
    assert padrao == 5 * 1024**3


# --- Falha fechada (ADR 0005, decisão 6; ADR 0039, decisão 4) ---


@pytest.mark.parametrize(
    "voto",
    ["", "-1", "12a", "1.5", " 7", "+5", "1e3", "²", "0x10", "9" * 13, "9" * 5000],
    ids=[
        "vazio",
        "menos-um",
        "letra",
        "decimal",
        "espaco",
        "mais",
        "expoente",
        "potencia",
        "hexa",
        "treze-digitos",
        "cinco-mil-digitos",
    ],
)
def test_voto_que_nao_e_inteiro_sem_sinal_falha_sem_citar_o_valor(tmp_path, voto):
    caminho = zip_brasil(tmp_path, [linha(), linha(mun="2", nom=voto, val="0")])
    with pytest.raises(InvalidFormatError) as erro:
        ler(caminho)
    assert voto not in str(erro.value) or voto == ""


def test_voto_valido_maior_que_nominal_falha(tmp_path):
    caminho = zip_brasil(tmp_path, [linha(nom="100", val="101")])
    with pytest.raises(InvalidFormatError):
        ler(caminho)


def test_eleicao_diferente_para_o_mesmo_candidato_e_turno_falha(tmp_path):
    caminho = zip_brasil(tmp_path, [linha(eleicao="6259"), linha(mun="2", eleicao="6260")])
    with pytest.raises(InvalidFormatError):
        ler(caminho)


@pytest.mark.parametrize(
    "destinos",
    [
        [VALIDO, SUB_JUDICE],
        [SUB_JUDICE, VALIDO],
        [SUB_JUDICE, SUB_JUDICE, ANULADO],
        [ANULADO, "anulado"],
    ],
    ids=["valido-depois-anulado", "anulado-depois-valido", "so-a-terceira-linha", "so-a-caixa"],
)
def test_destinacao_diferente_para_o_mesmo_candidato_e_turno_falha_pela_coluna(tmp_path, destinos):
    linhas = [linha(mun=str(n), dest=destino) for n, destino in enumerate(destinos, start=1)]
    caminho = zip_brasil(tmp_path, linhas)
    with pytest.raises(InvalidFormatError, match="NM_TIPO_DESTINACAO_VOTOS") as erro:
        ler(caminho)
    assert not any(destino in str(erro.value) for destino in destinos)


@pytest.mark.parametrize(
    ("destinos", "esperado"),
    [
        ([VALIDO, f"{VALIDO} "], VALIDO),
        ([f"{VALIDO} ", VALIDO], VALIDO),
        ([f" {SUB_JUDICE}", SUB_JUDICE, f"{SUB_JUDICE}  "], SUB_JUDICE),
        ([VALIDO, f"{VALIDO}\t"], VALIDO),
        ([f"{VALIDO}\xa0", VALIDO], VALIDO),
        (["", "  ", "\t"], ""),
    ],
    ids=[
        "espaco-no-fim-na-2a",
        "espaco-no-fim-na-1a",
        "espaco-nas-pontas-em-tres",
        "tab-no-fim",
        "espaco-nao-separavel-no-fim",
        "vazio-e-so-espacos-sao-iguais",
    ],
)
def test_espaco_nas_pontas_nao_e_destinacao_diferente_e_sai_sem_o_espaco(
    tmp_path, destinos, esperado
):
    linhas = [linha(mun=str(n), dest=destino) for n, destino in enumerate(destinos, start=1)]
    caminho = zip_brasil(tmp_path, linhas)
    _, rows = ler(caminho)
    assert [v["NM_TIPO_DESTINACAO_VOTOS"] for v in valores(rows)] == [esperado]
    assert [v["LINHAS_SOMADAS"] for v in valores(rows)] == [str(len(destinos))]


@pytest.mark.parametrize(
    "destinos",
    [
        [VALIDO, ""],
        [VALIDO, "  "],
        [VALIDO, "\t"],
        ["", VALIDO],
        ["  ", VALIDO],
        [SUB_JUDICE, "Anulado  sub judice"],
    ],
    ids=[
        "valido-depois-vazio",
        "valido-depois-so-espacos",
        "valido-depois-so-tab",
        "vazio-depois-valido",
        "so-espacos-depois-valido",
        "espaco-no-meio",
    ],
)
def test_vazio_ou_espaco_no_meio_contra_valor_preenchido_continua_mistura(tmp_path, destinos):
    linhas = [linha(mun=str(n), dest=destino) for n, destino in enumerate(destinos, start=1)]
    caminho = zip_brasil(tmp_path, linhas)
    with pytest.raises(InvalidFormatError, match="NM_TIPO_DESTINACAO_VOTOS"):
        ler(caminho)


def test_o_erro_de_destinacao_mista_nao_cita_o_valor(tmp_path):
    caminho = zip_brasil(
        tmp_path, [linha(dest=DESTINO_CANARIO), linha(mun="2", dest="OUTRO-DESTINO-CANARIO")]
    )
    with pytest.raises(InvalidFormatError, match="NM_TIPO_DESTINACAO_VOTOS") as erro:
        ler(caminho)
    assert "CANARIO" not in str(erro.value)


def _motivo(tmp_path, linhas):
    with pytest.raises(InvalidFormatError) as erro:
        ler(zip_brasil(tmp_path, linhas))
    return str(erro.value)


def test_um_so_conflito_de_destinacao_e_contado_como_um(tmp_path):
    motivo = _motivo(tmp_path, [linha(), linha(mun="2", dest=ANULADO)])
    assert motivo == "NM_TIPO_DESTINACAO_VOTOS diferente em 1 (candidato, turno)."


def test_conflitos_de_eleicao_e_de_destinacao_sao_contados_por_candidato_e_turno(tmp_path):
    motivo = _motivo(
        tmp_path,
        [
            linha(sq="100"),
            linha(sq="100", mun="2", dest=ANULADO),  # 100: destinação
            linha(sq="200", dest=ANULADO),
            linha(sq="200", mun="2", dest=VALIDO),  # 200: destinação
            linha(sq="300"),
            linha(sq="300", mun="2", eleicao="6260"),  # 300: eleição
            linha(sq="400"),  # sem conflito
        ],
    )
    assert motivo == (
        "CD_ELEICAO diferente em 1 (candidato, turno); "
        "NM_TIPO_DESTINACAO_VOTOS diferente em 2 (candidato, turno)."
    )


def test_o_mesmo_candidato_em_conflito_em_varias_linhas_conta_uma_vez(tmp_path):
    motivo = _motivo(
        tmp_path,
        [linha(), linha(mun="2", dest=ANULADO), linha(mun="3", dest=SUB_JUDICE), linha(mun="4")],
    )
    assert motivo == "NM_TIPO_DESTINACAO_VOTOS diferente em 1 (candidato, turno)."


def test_o_mesmo_candidato_em_turnos_diferentes_conta_dois(tmp_path):
    motivo = _motivo(
        tmp_path,
        [
            linha(turno="1"),
            linha(turno="1", mun="2", dest=ANULADO),
            linha(turno="2"),
            linha(turno="2", mun="2", dest=ANULADO),
        ],
    )
    assert motivo == "NM_TIPO_DESTINACAO_VOTOS diferente em 2 (candidato, turno)."


def test_o_mesmo_candidato_com_eleicao_diferente_em_varias_linhas_conta_uma_vez(tmp_path):
    motivo = _motivo(
        tmp_path,
        [linha(), linha(mun="2", eleicao="6260"), linha(mun="3", eleicao="6261"), linha(mun="4")],
    )
    assert motivo == "CD_ELEICAO diferente em 1 (candidato, turno)."


def test_a_linha_que_difere_nas_duas_colunas_conta_nas_duas(tmp_path):
    motivo = _motivo(tmp_path, [linha(), linha(mun="2", eleicao="6260", dest=ANULADO)])
    assert motivo == (
        "CD_ELEICAO diferente em 1 (candidato, turno); "
        "NM_TIPO_DESTINACAO_VOTOS diferente em 1 (candidato, turno)."
    )


def test_data_de_geracao_diferente_depois_de_um_conflito_ainda_para_na_hora(tmp_path):
    motivo = _motivo(
        tmp_path,
        [linha(), linha(mun="2", dest=ANULADO), linha(sq="200", DT_GERACAO="02/12/2026")],
    )
    assert motivo == "DT_GERACAO ou HH_GERACAO diferente entre linhas."


def test_conflitos_em_candidatos_separados_por_linhas_sem_conflito_sao_ambos_contados(tmp_path):
    motivo = _motivo(
        tmp_path,
        [
            linha(sq="100"),
            linha(sq="100", mun="2", dest=ANULADO),
            linha(sq="200"),
            linha(sq="300"),
            linha(sq="300", mun="2", dest=ANULADO),
        ],
    )
    assert motivo == "NM_TIPO_DESTINACAO_VOTOS diferente em 2 (candidato, turno)."


def test_erro_de_formato_depois_de_um_conflito_ainda_para_na_hora(tmp_path):
    motivo = _motivo(
        tmp_path,
        [linha(), linha(mun="2", dest=ANULADO), linha(sq="200", nom="12a", val="0")],
    )
    assert motivo == "QT_VOTOS_NOMINAIS não é um inteiro sem sinal de até 12 dígitos."


@pytest.mark.parametrize(
    "outra",
    [{"HH_GERACAO": "09:00:00"}, {"DT_GERACAO": "02/12/2026"}],
    ids=["hora", "data"],
)
def test_data_ou_hora_de_geracao_diferente_entre_linhas_falha(tmp_path, outra):
    caminho = zip_brasil(tmp_path, [linha(), linha(mun="2", **outra)])
    with pytest.raises(InvalidFormatError):
        ler(caminho)


def test_voto_de_12_digitos_e_aceito_e_a_soma_sai_exata(tmp_path):
    caminho = zip_brasil(
        tmp_path,
        [linha(nom="999999999999", val="999999999999"), linha(mun="2", nom="1", val="1")],
    )
    _, rows = ler(caminho)
    assert valores(rows)[0]["QT_VOTOS_NOMINAIS"] == "1000000000000"


def test_allowlist_sem_uma_coluna_obrigatoria_e_recusada_na_criacao(tmp_path):
    caminho = zip_brasil(tmp_path, [linha()])
    sem_votos = [coluna for coluna in ALLOW if coluna != "QT_VOTOS_NOMINAIS_VALIDOS"]
    with pytest.raises(ValueError, match="QT_VOTOS_NOMINAIS_VALIDOS"):
        ZipCsvSumReader(caminho, sem_votos)


def test_allowlist_sem_a_destinacao_e_recusada_na_criacao(tmp_path):
    caminho = zip_brasil(tmp_path, [linha()])
    sem_destino = [coluna for coluna in ALLOW if coluna != "NM_TIPO_DESTINACAO_VOTOS"]
    with pytest.raises(ValueError, match="NM_TIPO_DESTINACAO_VOTOS"):
        ZipCsvSumReader(caminho, sem_destino)


def test_cabecalho_sem_a_coluna_de_destinacao_falha(tmp_path):
    sem_destino = [c for c in HEADER if c != "NM_TIPO_DESTINACAO_VOTOS"]
    caminho = build_zip(tmp_path / "a.zip", {BRASIL: csv_bytes(sem_destino, [])})
    with pytest.raises(MissingColumnError):
        ler(caminho)


def test_item_so_com_cabecalho_falha_em_vez_de_parecer_zero_votos(tmp_path):
    caminho = zip_brasil(tmp_path, [])
    with pytest.raises(InvalidFormatError):
        ler(caminho)


def test_item_com_mensagem_de_erro_no_lugar_do_csv_falha(tmp_path):
    caminho = build_zip(tmp_path / "a.zip", {BRASIL: b"Erro ao gerar o arquivo. Tente depois."})
    with pytest.raises((MissingColumnError, InvalidFormatError)):
        ler(caminho)


def test_coluna_da_allowlist_ausente_falha(tmp_path):
    sem_votos = [c for c in HEADER if c != "QT_VOTOS_NOMINAIS_VALIDOS"]
    caminho = build_zip(tmp_path / "a.zip", {BRASIL: csv_bytes(sem_votos, [])})
    with pytest.raises(MissingColumnError):
        ler(caminho)


def test_coluna_da_allowlist_duplicada_falha(tmp_path):
    caminho = build_zip(tmp_path / "a.zip", {BRASIL: csv_bytes([*HEADER, "SQ_CANDIDATO"], [])})
    with pytest.raises(DuplicateColumnError):
        ler(caminho)


def test_linha_com_numero_de_colunas_errado_e_rejeitada_contada_e_nao_entra_na_soma(tmp_path):
    caminho = zip_brasil(tmp_path, [linha(nom="10", val="10"), [*linha(nom="999", val="999"), "x"]])
    leitor, rows = ler(caminho)
    assert leitor.rejected_rows == 1
    assert valores(rows)[0]["QT_VOTOS_NOMINAIS"] == "10"
    assert valores(rows)[0]["LINHAS_SOMADAS"] == "1"


# --- Vazamento e contadores ---


def test_o_nome_do_candidato_nunca_aparece_na_saida_nem_no_leitor_nem_no_erro(tmp_path):
    caminho = zip_brasil(tmp_path, [linha(), linha(mun="2", nom="x", val="0")])
    leitor = ZipCsvSumReader(caminho, ALLOW)
    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())
    assert CANARY not in repr(vars(leitor)) + str(erro.value)
    bom, rows = ler(zip_brasil(tmp_path, [linha()]))
    assert CANARY not in repr(rows) + repr(vars(bom))


def test_rows_read_conta_as_linhas_lidas_e_nao_as_somadas(tmp_path):
    caminho = zip_brasil(tmp_path, [linha(mun="1"), linha(mun="2"), linha(sq="200")])
    leitor, rows = ler(caminho)
    assert len(rows) == 2
    assert leitor.rows_read == 3


def test_colunas_fora_da_allowlist_sao_ignoradas_e_listadas(tmp_path):
    leitor, _ = ler(zip_brasil(tmp_path, [linha()]))
    assert leitor.ignored_columns == {"CD_MUNICIPIO", "NR_ZONA", "NM_CANDIDATO"}


def test_o_leitor_e_de_uso_unico(tmp_path):
    leitor = ZipCsvSumReader(zip_brasil(tmp_path, [linha()]), ALLOW)
    list(leitor.rows())
    with pytest.raises(RuntimeError):
        leitor.rows()


# --- Teto do nome do item (P-37, caminho 5) ---


def test_nome_longo_do_item_brasil_e_recusado(tmp_path):
    nome = "x" * 245 + "_BRASIL.csv"
    assert len(nome) == 256
    caminho = build_zip(tmp_path / "a.zip", {nome: csv_bytes(HEADER, [linha()])})

    with pytest.raises(InvalidFormatError) as erro:
        ler(caminho)

    assert str(erro.value) == (
        "ZIP ou CSV inválido: nome de item do ZIP com mais de 255 caracteres."
    )


def test_nome_do_item_brasil_no_teto_e_aceito(tmp_path):
    nome = "x" * 244 + "_BRASIL.csv"
    assert len(nome) == 255
    caminho = build_zip(tmp_path / "a.zip", {nome: csv_bytes(HEADER, [linha()])})

    _, rows = ler(caminho)

    assert [item_name for item_name, _ in rows] == [nome]


def test_nome_longo_e_recusado_antes_do_teto_descomprimido(tmp_path, monkeypatch):
    nome = "x" * 245 + "_BRASIL.csv"
    caminho = build_zip(tmp_path / "a.zip", {nome: csv_bytes(HEADER, [linha()])})
    original = zipfile.ZipFile.infolist

    def declarando_demais(self):
        infos = original(self)
        for info in infos:
            info.file_size = 5 * 1024**3 + 1
        return infos

    monkeypatch.setattr(zipfile.ZipFile, "infolist", declarando_demais)

    with pytest.raises(InvalidFormatError) as erro:
        ler(caminho)

    assert str(erro.value) == (
        "ZIP ou CSV inválido: nome de item do ZIP com mais de 255 caracteres."
    )


def test_nome_longo_de_outro_item_e_ignorado_no_soma(tmp_path):
    outro = "x" * 1000 + "_AC.csv"
    caminho = build_zip(
        tmp_path / "a.zip",
        {BRASIL: csv_bytes(HEADER, [linha()]), outro: csv_bytes(HEADER, [linha()])},
    )

    _, rows = ler(caminho)

    assert [item_name for item_name, _ in rows] == [BRASIL]


# --- Método de compressão (P-52) ---


METODO_NAO_ACEITO = (
    "ZIP ou CSV inválido: item do ZIP com método de compressão não aceito: "
    "{nome} (só STORED e DEFLATED)."
)


@pytest.mark.parametrize(
    ("metodo", "nome"),
    [
        (zipfile.ZIP_BZIP2, "BZIP2"),
        (zipfile.ZIP_LZMA, "LZMA"),
        (zipfile.ZIP_ZSTANDARD, "ZSTD"),
    ],
    ids=["bzip2", "lzma", "zstd"],
)
def test_metodo_fora_de_stored_e_deflated_no_item_brasil_e_recusado(tmp_path, metodo, nome):
    caminho = build_zip(
        tmp_path / "a.zip",
        {BRASIL: csv_bytes(HEADER, [linha()])},
        compression=metodo,
    )

    with pytest.raises(InvalidFormatError) as erro:
        ler(caminho)

    assert str(erro.value) == METODO_NAO_ACEITO.format(nome=nome)
    assert erro.value.__context__ is None


def test_metodo_desconhecido_no_item_brasil_e_recusado_pelo_codigo(tmp_path):
    caminho = build_zip(
        tmp_path / "a.zip",
        {BRASIL: csv_bytes(HEADER, [linha()])},
        compression=zipfile.ZIP_STORED,
    )
    raw = bytearray(caminho.read_bytes())
    central = raw.find(b"PK\x01\x02")
    raw[central + 10 : central + 12] = (99).to_bytes(2, "little")
    caminho.write_bytes(bytes(raw))
    with zipfile.ZipFile(caminho) as zf:  # a premissa
        assert zf.infolist()[0].compress_type == 99

    with pytest.raises(InvalidFormatError) as erro:
        ler(caminho)

    assert str(erro.value) == METODO_NAO_ACEITO.format(nome="código 99")
    assert erro.value.__context__ is None


@pytest.mark.parametrize(
    "metodo", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED], ids=["stored", "deflated"]
)
def test_stored_e_deflated_no_item_brasil_continuam_aceitos(tmp_path, metodo):
    caminho = build_zip(
        tmp_path / "a.zip",
        {BRASIL: csv_bytes(HEADER, [linha()])},
        compression=metodo,
    )

    _, rows = ler(caminho)

    assert [item_name for item_name, _ in rows] == [BRASIL]


def test_metodo_proibido_em_outro_item_e_ignorado_no_soma(tmp_path):
    caminho = tmp_path / "a.zip"
    with zipfile.ZipFile(caminho, "w") as zf:
        zf.writestr(
            BRASIL,
            csv_bytes(HEADER, [linha()]),
            compress_type=zipfile.ZIP_DEFLATED,
        )
        zf.writestr(
            "votacao_candidato_munzona_2026_AC.csv",
            csv_bytes(HEADER, [linha()]),
            compress_type=zipfile.ZIP_BZIP2,
        )

    _, rows = ler(caminho)

    assert [item_name for item_name, _ in rows] == [BRASIL]


def test_nome_longo_e_recusado_antes_do_metodo_proibido_no_soma(tmp_path):
    nome = "x" * 245 + "_BRASIL.csv"
    assert len(nome) == 256
    caminho = build_zip(
        tmp_path / "a.zip",
        {nome: csv_bytes(HEADER, [linha()])},
        compression=zipfile.ZIP_BZIP2,
    )

    with pytest.raises(InvalidFormatError) as erro:
        ler(caminho)

    assert str(erro.value) == (
        "ZIP ou CSV inválido: nome de item do ZIP com mais de 255 caracteres."
    )


def test_metodo_proibido_e_recusado_antes_do_teto_descomprimido_no_soma(tmp_path, monkeypatch):
    caminho = build_zip(
        tmp_path / "a.zip",
        {BRASIL: csv_bytes(HEADER, [linha()])},
        compression=zipfile.ZIP_BZIP2,
    )
    original = zipfile.ZipFile.infolist

    def declarando_demais(self):
        infos = original(self)
        for info in infos:
            info.file_size = 5 * 1024**3 + 1
        return infos

    monkeypatch.setattr(zipfile.ZipFile, "infolist", declarando_demais)

    with pytest.raises(InvalidFormatError) as erro:
        ler(caminho)

    assert str(erro.value) == METODO_NAO_ACEITO.format(nome="BZIP2")
