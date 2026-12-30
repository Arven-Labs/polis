"""Teto para os nomes de colunas ignoradas no JsonListReader (P-37 (5)). Sem rede.

Os nomes das colunas fora da allowlist ficam em memória até o fim da carga; o teto soma os nomes
DISTINTOS de todos os itens, como no ZipCsvReader (decisão do dono em 2026-12-27).
"""

import json

import pytest

from apps.sources import json_list, zip_csv
from apps.sources.json_list import InvalidJsonError, JsonListReader, MissingFieldError

PERMITIDAS = ["id", "nome"]


def _recusa(teto):
    return f"nomes de colunas ignoradas com mais de {teto} caracteres"


def _arquivo(tmp_path, itens):
    caminho = tmp_path / "dados.json"
    caminho.write_text(json.dumps({"dados": itens}, ensure_ascii=False), encoding="utf-8")
    return caminho


def _item(i, *extras):
    return {"id": i, "nome": f"Pessoa {i}", **{extra: "v" for extra in extras}}


def _recusado(leitor):
    with pytest.raises(InvalidJsonError) as erro:
        list(leitor.rows())
    return str(erro.value)


def test_a_soma_dos_itens_acima_do_teto_recusa_o_arquivo(tmp_path):
    leitor = JsonListReader(
        _arquivo(tmp_path, [_item(1, "AAAA"), _item(2, "BBBB")]),
        PERMITIDAS,
        max_ignored_chars=7,
    )

    assert _recusado(leitor) == _recusa(7)
    # O 1º item já tinha sido aceito: uma lista parcial não pode parecer a completa.
    assert leitor.ignored_columns == set()


def test_o_teto_conta_caracteres_como_vem_no_json(tmp_path):
    # 4 letras acentuadas são 4 caracteres (8 bytes em UTF-8).
    acentuado = JsonListReader(
        _arquivo(tmp_path, [_item(1, "çççç")]), PERMITIDAS, max_ignored_chars=4
    )
    assert len(list(acentuado.rows())) == 1

    # Os espaços ficam guardados, então contam.
    com_espacos = JsonListReader(
        _arquivo(tmp_path, [_item(1, "    A")]), PERMITIDAS, max_ignored_chars=4
    )
    assert _recusado(com_espacos) == _recusa(4)


def test_a_soma_exatamente_no_teto_e_aceita(tmp_path):
    leitor = JsonListReader(
        _arquivo(tmp_path, [_item(1, "AAAA"), _item(2, "BBBB")]),
        PERMITIDAS,
        max_ignored_chars=8,
    )

    assert len(list(leitor.rows())) == 2
    assert leitor.ignored_columns == {"AAAA", "BBBB"}


def test_o_nome_repetido_entre_itens_conta_uma_vez(tmp_path):
    leitor = JsonListReader(
        _arquivo(tmp_path, [_item(1, "AAAA"), _item(2, "AAAA"), _item(3, "AAAA")]),
        PERMITIDAS,
        max_ignored_chars=4,
    )

    assert len(list(leitor.rows())) == 3
    assert leitor.ignored_columns == {"AAAA"}


def test_as_colunas_permitidas_nao_contam(tmp_path):
    leitor = JsonListReader(_arquivo(tmp_path, [_item(1)]), PERMITIDAS, max_ignored_chars=1)

    assert len(list(leitor.rows())) == 1


def test_um_item_sozinho_acima_do_teto_recusa_o_arquivo(tmp_path):
    leitor = JsonListReader(
        _arquivo(tmp_path, [_item(1, "ABCD", "E")]), PERMITIDAS, max_ignored_chars=4
    )

    assert _recusado(leitor) == _recusa(4)


def test_a_recusa_para_no_item_que_cruza_sem_devolver_os_seguintes(tmp_path):
    leitor = JsonListReader(
        _arquivo(tmp_path, [_item(1, "AAAA"), _item(2, "BBBB"), _item(3, "CCCC")]),
        PERMITIDAS,
        max_ignored_chars=7,
    )
    gerador = leitor.rows()

    assert next(gerador)[0] == "dados"
    with pytest.raises(InvalidJsonError, match=f"^{_recusa(7)}$"):
        next(gerador)


def test_o_teto_padrao_e_de_100_mil_caracteres(tmp_path):
    no_teto = JsonListReader(_arquivo(tmp_path, [_item(1, "A" * 100_000)]), PERMITIDAS)
    assert len(list(no_teto.rows())) == 1

    acima = JsonListReader(_arquivo(tmp_path, [_item(1, "A" * 100_001)]), PERMITIDAS)
    assert _recusado(acima) == _recusa(100_000)


@pytest.mark.parametrize("teto", [0, -1])
def test_o_teto_invalido_e_recusado(tmp_path, teto):
    with pytest.raises(ValueError, match="inteiros positivos"):
        JsonListReader(_arquivo(tmp_path, [_item(1)]), PERMITIDAS, max_ignored_chars=teto)


def test_o_teto_e_o_mesmo_valor_do_leitor_de_zip():
    assert json_list.MAX_IGNORED_CHARS == zip_csv.MAX_IGNORED_CHARS == 100_000


def test_linha_rejeitada_com_nome_ignorado_ainda_conta_no_teto(tmp_path):
    # A contagem vem antes da validação do valor: uma linha rejeitada não escapa do teto.
    item_rejeitado = {"id": True, "nome": "Pessoa", "AAAA": "v"}
    leitor = JsonListReader(_arquivo(tmp_path, [item_rejeitado]), PERMITIDAS, max_ignored_chars=3)

    assert _recusado(leitor) == _recusa(3)


def test_linha_rejeitada_registra_o_nome_ignorado_dentro_do_teto(tmp_path):
    item_rejeitado = {"id": True, "nome": "Pessoa", "AAAA": "v"}
    leitor = JsonListReader(_arquivo(tmp_path, [item_rejeitado]), PERMITIDAS, max_ignored_chars=4)

    assert list(leitor.rows()) == []
    assert leitor.rejected_rows == 1
    assert leitor.ignored_columns == {"AAAA"}


def test_falha_de_campo_obrigatorio_nao_publica_lista_parcial(tmp_path):
    leitor = JsonListReader(_arquivo(tmp_path, [_item(1, "AAAA"), {"id": 2}]), PERMITIDAS)

    with pytest.raises(MissingFieldError, match="campo permitido ausente: nome"):
        list(leitor.rows())
    assert leitor.ignored_columns == set()


def test_campo_obrigatorio_ausente_vem_antes_do_teto(tmp_path):
    leitor = JsonListReader(
        _arquivo(tmp_path, [{"id": 1, "AAAA": "v"}]), PERMITIDAS, max_ignored_chars=3
    )

    with pytest.raises(MissingFieldError, match="campo permitido ausente: nome"):
        list(leitor.rows())
    assert leitor.ignored_columns == set()
