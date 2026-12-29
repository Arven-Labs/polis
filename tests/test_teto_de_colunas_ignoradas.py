"""Teto para os nomes de colunas ignoradas no leitor de ZIP (P-37, caminho 2). Sem rede.

Os nomes das colunas fora da allowlist ficam em memória até o fim da carga, e um ZIP pequeno com
muitos itens de cabeçalhos diferentes a enchia. O teto soma os nomes DISTINTOS de todos os itens.
"""

import io
import tracemalloc
import zipfile

import pytest

from apps.sources.zip_csv import InvalidFormatError, ZipCsvReader
from apps.sources.zip_csv_sum import REQUIRED_COLUMNS, ZipCsvSumReader

COLUNAS = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]


def _recusa(teto):
    return f"ZIP ou CSV inválido: nomes de colunas ignoradas com mais de {teto} caracteres."


def _zip(*cabecalhos, permitidas=COLUNAS):
    """Um item por cabeçalho: as colunas permitidas, as extras dele e uma linha."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for numero, extras in enumerate(cabecalhos):
            colunas = [*permitidas, *extras]
            texto = ";".join(colunas) + "\n" + ";".join(["1"] * len(colunas)) + "\n"
            zf.writestr(f"item{numero}_BRASIL.csv", texto.encode("iso-8859-1"))
    buffer.seek(0)
    return buffer


def _recusado(leitor):
    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())
    return str(erro.value)


def test_a_soma_dos_itens_acima_do_teto_recusa_o_arquivo():
    leitor = ZipCsvReader(_zip(["AAAA"], ["BBBB"]), COLUNAS, max_ignored_chars=7)

    assert _recusado(leitor) == _recusa(7)
    # O 1º item já tinha sido aceito: uma lista parcial não pode parecer a completa.
    assert leitor.ignored_columns == set()


def test_o_teto_conta_caracteres_como_vem_no_cabecalho():
    # 4 letras acentuadas são 4 caracteres (8 bytes em UTF-8).
    acentuado = ZipCsvReader(_zip(["çççç"]), COLUNAS, max_ignored_chars=4)
    assert len(list(acentuado.rows())) == 1

    # Os espaços ficam guardados, então contam.
    com_espacos = ZipCsvReader(_zip(["    A"]), COLUNAS, max_ignored_chars=4)
    assert _recusado(com_espacos) == _recusa(4)


def test_a_soma_exatamente_no_teto_e_aceita():
    leitor = ZipCsvReader(_zip(["AAAA"], ["BBBB"]), COLUNAS, max_ignored_chars=8)

    assert len(list(leitor.rows())) == 2
    assert leitor.ignored_columns == {"AAAA", "BBBB"}


def test_o_nome_repetido_entre_itens_conta_uma_vez():
    leitor = ZipCsvReader(_zip(["AAAA"], ["AAAA"], ["AAAA"]), COLUNAS, max_ignored_chars=4)

    assert len(list(leitor.rows())) == 3
    assert leitor.ignored_columns == {"AAAA"}


def test_as_colunas_permitidas_nao_contam():
    leitor = ZipCsvReader(_zip(["X"]), COLUNAS, max_ignored_chars=1)

    assert len(list(leitor.rows())) == 1


def test_um_item_sozinho_acima_do_teto_recusa_o_arquivo():
    leitor = ZipCsvReader(_zip(["ABCD", "E"]), COLUNAS, max_ignored_chars=4)

    assert _recusado(leitor) == _recusa(4)


def test_recusa_antes_de_ler_os_cabecalhos_seguintes(monkeypatch):
    lidos = []
    original = ZipCsvReader._read_layout

    def espiao(self, zf, info):
        lidos.append(info.filename)
        return original(self, zf, info)

    monkeypatch.setattr(ZipCsvReader, "_read_layout", espiao)
    leitor = ZipCsvReader(_zip(["AAAA"], ["BBBB"], ["CCCC"]), COLUNAS, max_ignored_chars=3)

    assert _recusado(leitor) == _recusa(3)
    assert lidos == ["item0_BRASIL.csv"]
    assert leitor.rows_read == 0
    assert leitor.ignored_columns == set()


def test_cabecalhos_iguais_em_muitos_itens_nao_se_acumulam_na_memoria():
    # 200 itens, 500 nomes de 100 caracteres iguais em todos: um conjunto só basta (P-54).
    extras = [f"{numero:0100d}" for numero in range(500)]
    arquivo = _zip(*[extras] * 200)
    leitor = ZipCsvReader(arquivo, COLUNAS)

    tracemalloc.start()
    try:
        linhas = sum(1 for _ in leitor.rows())
        pico = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert linhas == 200
    assert len(leitor.ignored_columns) == 500
    assert pico < 8 * 1024**2


def test_o_leitor_de_soma_tem_o_mesmo_teto():
    colunas = list(REQUIRED_COLUMNS)
    arquivo = _zip(["AAAA"], permitidas=colunas)
    leitor = ZipCsvSumReader(arquivo, colunas, max_ignored_chars=3)

    assert _recusado(leitor) == _recusa(3)


def test_o_teto_zero_e_recusado():
    with pytest.raises(ValueError, match="inteiros positivos"):
        ZipCsvReader(_zip([]), COLUNAS, max_ignored_chars=0)


def test_o_teto_padrao_e_de_100_mil_caracteres():
    no_teto = ZipCsvReader(_zip(["A" * 100_000]), COLUNAS)

    assert len(list(no_teto.rows())) == 1
    assert _recusado(ZipCsvReader(_zip(["A" * 100_001]), COLUNAS)) == _recusa(100_000)
