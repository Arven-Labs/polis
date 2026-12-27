"""Teto de chaves e de tamanho no leitor de soma de votos (P-37). Dados sintéticos, sem rede.

O leitor guarda uma entrada por `(SQ_CANDIDATO, NR_TURNO)` até o fim do arquivo: sem teto de
quantidade e de tamanho, um arquivo pequeno e hostil encheria a memória.
"""

import inspect
import io
import zipfile

import pytest

from apps.elections.models import CandidacyVotes
from apps.sources.zip_csv import InvalidFormatError
from apps.sources.zip_csv_sum import MAX_KEY_CHARS, REQUIRED_COLUMNS, ZipCsvSumReader

COLUNAS = list(REQUIRED_COLUMNS)
COLUNAS_DE_ID = ["SQ_CANDIDATO", "NR_TURNO", "CD_ELEICAO"]
COLUNAS_GUARDADAS = [*COLUNAS_DE_ID, "NM_TIPO_DESTINACAO_VOTOS", "DT_GERACAO", "HH_GERACAO"]
RECUSA_DE_PARES = "ZIP ou CSV inválido: mais de 3 pares (candidato, turno)."


def _linha(**troca):
    linha = {
        "DT_GERACAO": "01/12/2026",
        "HH_GERACAO": "08:31:46",
        "NR_TURNO": "1",
        "CD_ELEICAO": "6259",
        "SQ_CANDIDATO": "100",
        "QT_VOTOS_NOMINAIS": "10",
        "QT_VOTOS_NOMINAIS_VALIDOS": "10",
        "NM_TIPO_DESTINACAO_VOTOS": "Válido",
    }
    linha.update(troca)
    return linha


def _leitor(linhas, **opcoes):
    buffer = io.BytesIO()
    texto = "".join(";".join(f'"{linha[coluna]}"' for coluna in COLUNAS) + "\n" for linha in linhas)
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("um_BRASIL.csv", (";".join(COLUNAS) + "\n" + texto).encode("iso-8859-1"))
    buffer.seek(0)
    return ZipCsvSumReader(buffer, COLUNAS, **opcoes)


def _somas(leitor):
    return [
        (linha["SQ_CANDIDATO"], linha["NR_TURNO"], linha["QT_VOTOS_NOMINAIS"])
        for _, linha in leitor.rows()
    ]


def test_um_par_acima_do_teto_recusa_o_arquivo():
    leitor = _leitor([_linha(SQ_CANDIDATO=str(sq)) for sq in (1, 2, 3, 4)], max_keys=3)

    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())

    assert str(erro.value) == RECUSA_DE_PARES


def test_o_teto_exato_de_pares_e_aceito():
    leitor = _leitor([_linha(SQ_CANDIDATO=str(sq)) for sq in (1, 2, 3)], max_keys=3)

    assert _somas(leitor) == [("1", "1", "10"), ("2", "1", "10"), ("3", "1", "10")]


def test_o_teto_conta_pares_e_nao_linhas():
    linhas = [_linha(SQ_CANDIDATO=str(sq)) for _ in range(3) for sq in (1, 2, 3)]
    leitor = _leitor(linhas, max_keys=3)

    assert _somas(leitor) == [("1", "1", "30"), ("2", "1", "30"), ("3", "1", "30")]


def test_o_segundo_turno_conta_como_outro_par():
    leitor = _leitor([_linha(NR_TURNO="1"), _linha(NR_TURNO="2")], max_keys=1)

    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())

    assert str(erro.value) == "ZIP ou CSV inválido: mais de 1 pares (candidato, turno)."


@pytest.mark.parametrize("coluna", COLUNAS_GUARDADAS)
def test_texto_guardado_de_41_caracteres_recusa_sem_mostrar_o_valor(coluna):
    leitor = _leitor([_linha(**{coluna: "9" * 41})])

    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())

    assert str(erro.value) == f"{coluna} com mais de 40 caracteres."


@pytest.mark.parametrize("coluna", [*COLUNAS_DE_ID, "DT_GERACAO", "HH_GERACAO"])
def test_texto_e_medido_como_fica_guardado_com_os_espacos(coluna):
    leitor = _leitor([_linha(**{coluna: "9" + " " * 40})])

    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())

    assert str(erro.value) == f"{coluna} com mais de 40 caracteres."


def test_o_teto_de_caracteres_e_o_da_coluna_de_destinacao():
    assert CandidacyVotes._meta.get_field("destination").max_length == MAX_KEY_CHARS


def test_textos_guardados_de_40_caracteres_sao_aceitos():
    valores = {
        coluna: letra * 40 for coluna, letra in zip(COLUNAS_GUARDADAS, "áâãéêí", strict=True)
    }
    leitor = _leitor([_linha(**valores)])

    [(_, linha)] = list(leitor.rows())

    assert {coluna: linha[coluna] for coluna in COLUNAS_GUARDADAS} == valores


def test_o_teto_da_destinacao_vale_depois_de_aparar_as_pontas():
    leitor = _leitor([_linha(NM_TIPO_DESTINACAO_VOTOS="  " + "d" * 40 + "  ")])

    [(_, linha)] = list(leitor.rows())

    assert linha["NM_TIPO_DESTINACAO_VOTOS"] == "d" * 40


def test_o_teto_padrao_de_pares_e_200_mil():
    assert inspect.signature(ZipCsvSumReader).parameters["max_keys"].default == 200_000


@pytest.mark.parametrize("invalido", [0, None, "1"], ids=["zero", "none", "texto"])
def test_teto_de_pares_invalido_e_erro_de_programacao(invalido):
    with pytest.raises(ValueError, match="inteiros positivos"):
        _leitor([_linha()], max_keys=invalido)
