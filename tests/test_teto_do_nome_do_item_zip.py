"""Teto do nome do item nos leitores de ZIP de CSV (P-37, caminho 5). Sem rede.

O nome do item vai em cada `RawRecord.item_name` (`varchar(255)`) e o teto evita que um nome hostil
chegue ao banco (onde falharia como `other`) ou se repita pelas linhas gravadas. Decisão do dono
(2026-12-30): 255 caracteres, contados como `len` (o que o `varchar(255)` guarda).
"""

import warnings
import zipfile

import pytest

from apps.sources import zip_csv
from apps.sources.models import RawRecord
from apps.sources.zip_csv import InvalidFormatError, ZipCsvReader

ALLOW = ["SQ_CANDIDATO"]
CONTEUDO = "SQ_CANDIDATO\n1\n"
NOMES_REAIS = [
    "receitas_candidatos_doador_originario_2024_BRASIL.csv",
    "receitas_candidatos_doador_originario_2026_BRASIL.csv",
    "votacao_candidato_munzona_2026_BRASIL.csv",
    "consulta_cand_2026_BRASIL.csv",
]


def _recusa(teto):
    return f"ZIP ou CSV inválido: nome de item do ZIP com mais de {teto} caracteres."


def _nome(tamanho, base="a"):
    return base * (tamanho - 4) + ".csv"


def _zip(path, itens):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for nome, conteudo in itens.items():
            zf.writestr(nome, conteudo)
    return path


def _zip_ok(tmp_path, nome, conteudo=CONTEUDO):
    return _zip(tmp_path / "a.zip", {nome: conteudo})


def _recusado(path, **opcoes):
    leitor = ZipCsvReader(path, ALLOW, **opcoes)
    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())
    return str(erro.value), leitor


def test_nome_de_item_acima_do_teto_recusa_com_o_texto_novo(tmp_path):
    caminho = _zip_ok(tmp_path, _nome(256))

    mensagem, leitor = _recusado(caminho)

    assert mensagem == _recusa(255)
    assert leitor.rows_read == 0


def test_nome_de_item_exatamente_no_teto_e_aceito(tmp_path):
    nome = _nome(255)
    reader = ZipCsvReader(_zip_ok(tmp_path, nome), ALLOW)

    assert list(reader.rows()) == [(nome, {"SQ_CANDIDATO": "1"})]
    assert reader.rows_read == 1


def test_o_teto_conta_caracteres_e_nao_bytes(tmp_path):
    # 255 caracteres acentuados têm 506 bytes em UTF-8; o `varchar(255)` guarda os 255 caracteres.
    no_teto = _nome(255, "é")
    assert len(no_teto) == 255 and len(no_teto.encode("utf-8")) > 255
    reader = ZipCsvReader(_zip_ok(tmp_path / "ok", no_teto), ALLOW)
    assert [name for name, _ in reader.rows()] == [no_teto]

    acima = _nome(256, "é")
    mensagem, _ = _recusado(_zip_ok(tmp_path / "ruim", acima))
    assert mensagem == _recusa(255)


@pytest.mark.parametrize("nome", NOMES_REAIS)
def test_nome_de_item_das_fontes_cabe_no_teto_padrao(tmp_path, nome):
    # Caracterização: os maiores nomes medidos nas fontes (2026-12-30), 29 a 53 caracteres.
    assert 29 <= len(nome) <= 53
    reader = ZipCsvReader(_zip_ok(tmp_path, nome), ALLOW)

    assert [item_name for item_name, _ in reader.rows()] == [nome]


def test_nome_longo_e_recusado_antes_do_cabecalho_ausente(tmp_path):
    caminho = _zip_ok(tmp_path, _nome(256), conteudo="SQ_CANDIDATO\n1\n")

    with pytest.raises(InvalidFormatError) as erro:
        list(ZipCsvReader(caminho, ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]).rows())

    assert str(erro.value) == _recusa(255)


def test_nome_longo_e_recusado_antes_do_nome_repetido(tmp_path):
    nome = _nome(256)
    caminho = tmp_path / "a.zip"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with zipfile.ZipFile(caminho, "w") as zf:
            zf.writestr(nome, CONTEUDO)
            zf.writestr(nome, CONTEUDO)

    mensagem, _ = _recusado(caminho)

    assert mensagem == _recusa(255)


def test_nome_longo_de_item_nao_csv_e_ignorado(tmp_path):
    longo = "x" * 1000 + ".pdf"
    caminho = _zip(tmp_path / "a.zip", {"dados.csv": CONTEUDO, longo: b""})

    assert list(ZipCsvReader(caminho, ALLOW).rows()) == [("dados.csv", {"SQ_CANDIDATO": "1"})]


@pytest.mark.parametrize("ordem", ["curto-depois-longo", "longo-depois-curto"])
def test_nome_longo_em_qualquer_item_csv_e_recusado(tmp_path, ordem):
    curto, longo = "ok.csv", _nome(256)
    itens = (
        {curto: CONTEUDO, longo: CONTEUDO}
        if ordem == "curto-depois-longo"
        else {longo: CONTEUDO, curto: CONTEUDO}
    )

    mensagem, _ = _recusado(_zip(tmp_path / "a.zip", itens))

    assert mensagem == _recusa(255)


def test_o_teto_do_nome_e_configuravel(tmp_path):
    no_teto = _zip_ok(tmp_path / "ok", _nome(10))
    assert list(ZipCsvReader(no_teto, ALLOW, max_item_name_chars=10).rows()) == [
        (_nome(10), {"SQ_CANDIDATO": "1"})
    ]

    mensagem, _ = _recusado(_zip_ok(tmp_path / "ruim", _nome(11)), max_item_name_chars=10)
    assert mensagem == _recusa(10)


@pytest.mark.parametrize("teto", [0, -1])
def test_o_teto_do_nome_invalido_e_recusado(tmp_path, teto):
    with pytest.raises(ValueError, match="inteiros positivos"):
        ZipCsvReader(tmp_path / "a.zip", ALLOW, max_item_name_chars=teto)


def test_o_teto_padrao_e_255_igual_ao_campo_do_banco():
    assert zip_csv.MAX_ITEM_NAME_CHARS == 255
    assert RawRecord._meta.get_field("item_name").max_length == zip_csv.MAX_ITEM_NAME_CHARS
