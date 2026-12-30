"""Leitura e gravação do JSON bruto, compartilhadas pelos 5 leitores de `apps/sources` (P-24(e)).

Testes diretos dos dois helpers de `json_list.py`. O comportamento por fonte (forma do envelope,
ids, tetos de cada uma) continua nos `test_json_*.py` de cada leitor, que não mudam. Sem banco e sem
rede: só arquivos em `tmp_path`.
"""

import hashlib
import json
import tracemalloc

import pytest

from apps.sources import json_list
from apps.sources.json_list import DuplicateItemError, InvalidJsonError, load_json, write_dados

LIMITE = 20


def arquivo(tmp_path, conteudo):
    caminho = tmp_path / "bruto.json"
    caminho.write_bytes(conteudo)
    return caminho


def texto_json_com(tamanho):
    """Um JSON válido (uma string) com exatamente `tamanho` bytes."""
    return b'"' + b"a" * (tamanho - 2) + b'"'


def test_json_valido_devolve_o_objeto(tmp_path):
    assert load_json(arquivo(tmp_path, b'{"dados": [1, 2]}'), 1_000) == {"dados": [1, 2]}


def test_arquivo_com_exatamente_o_limite_e_lido(tmp_path):
    caminho = arquivo(tmp_path, texto_json_com(LIMITE))

    assert load_json(caminho, LIMITE) == "a" * (LIMITE - 2)


def test_arquivo_um_byte_acima_do_limite_e_recusado(tmp_path):
    caminho = arquivo(tmp_path, texto_json_com(LIMITE + 1))

    with pytest.raises(InvalidJsonError, match="grande demais"):
        load_json(caminho, LIMITE)


@pytest.mark.parametrize("corpo", [b'{"a": NaN}', b"[Infinity]", b"[-Infinity]"])
def test_constante_nao_padrao_do_python_e_recusada(tmp_path, corpo):
    with pytest.raises(InvalidJsonError, match="constante"):
        load_json(arquivo(tmp_path, corpo), 1_000)


def test_aninhamento_gigante_vira_erro_de_json_e_nao_recursion_error(tmp_path):
    # 200.000 níveis, como no teste do `informes`: com 100.000 o `json.loads` já dava um erro de
    # JSON comum, e o teste passava mesmo sem tratar o `RecursionError` (mutação M7 sobreviveu).
    with pytest.raises(InvalidJsonError, match="JSON inválido") as achado:
        load_json(arquivo(tmp_path, b"[" * 200_000), 1_000_000)

    assert isinstance(achado.value.__context__, RecursionError)


@pytest.mark.parametrize("corpo", [b'{"a": [1, 2', b"", b"nao e json"])
def test_json_quebrado_ou_vazio_e_recusado(tmp_path, corpo):
    with pytest.raises(InvalidJsonError, match="JSON inválido"):
        load_json(arquivo(tmp_path, corpo), 1_000)


def test_sem_gancho_a_chave_repetida_vale_a_ultima(tmp_path):
    assert load_json(arquivo(tmp_path, b'{"a": 1, "a": 2}'), 1_000) == {"a": 2}


def test_o_gancho_de_pares_e_repassado_ao_json(tmp_path):
    def sem_repetir(pares):
        nomes = [nome for nome, _ in pares]
        if len(set(nomes)) != len(nomes):
            raise DuplicateItemError("chave repetida")
        return dict(pares)

    caminho = arquivo(tmp_path, b'{"a": 1, "a": 2}')

    with pytest.raises(DuplicateItemError):
        load_json(caminho, 1_000, object_pairs_hook=sem_repetir)


def test_load_json_aceita_exatamente_o_teto_de_elementos(tmp_path, monkeypatch):
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 5)

    assert load_json(arquivo(tmp_path, b'{"a": [1, 2]}'), 1_000) == {"a": [1, 2]}


def test_load_json_recusa_um_elemento_acima_do_teto_com_texto_exato(tmp_path, monkeypatch):
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 5)

    with pytest.raises(InvalidJsonError) as erro:
        load_json(arquivo(tmp_path, b'{"a": [1, 2, 3]}'), 1_000)

    assert str(erro.value) == "JSON com elementos demais"


def test_load_json_nao_conta_pontuacao_nem_texto_das_strings(tmp_path, monkeypatch):
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 5)
    conteudo = '{"texto": "[[[{{{}}},,,::: ]]] \\"aspas\\" \\\\ açúcar 😀", "lista": []}'

    assert load_json(arquivo(tmp_path, conteudo.encode()), 1_000) == json.loads(conteudo)


def test_load_json_conta_cada_lista_vazia_como_um_elemento(tmp_path, monkeypatch):
    conteudo = b'{"a": [' + b",".join([b"[]"] * 10) + b"]}"
    caminho = arquivo(tmp_path, conteudo)
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 13)

    assert load_json(caminho, 1_000) == {"a": [[] for _ in range(10)]}

    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 12)
    with pytest.raises(InvalidJsonError, match="^JSON com elementos demais$"):
        load_json(caminho, 1_000)


def test_load_json_recusa_pelo_teto_sem_chamar_json_loads(tmp_path, monkeypatch):
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 100)
    caminho = arquivo(tmp_path, b"[" + b",".join([b"0"] * 101) + b"]")

    def nao_deveria(*args, **kwargs):
        raise AssertionError("json.loads foi chamado antes da checagem")

    monkeypatch.setattr(json_list.json, "loads", nao_deveria)
    with pytest.raises(InvalidJsonError, match="^JSON com elementos demais$"):
        load_json(caminho, 1_000)


def test_load_json_invalido_acima_do_teto_para_no_teto(tmp_path, monkeypatch):
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 5)

    with pytest.raises(InvalidJsonError, match="^JSON com elementos demais$"):
        load_json(arquivo(tmp_path, b"[" * 10), 1_000)


def test_load_json_string_sem_fechar_falha_sem_chamar_json_loads(tmp_path, monkeypatch):
    # Prova a recusa antes do json.loads; a linearidade do scanner fica na sonda da revisão.
    caminho = arquivo(tmp_path, b'"' + b'\\"' * 20_000)

    def nao_deveria(*args, **kwargs):
        raise AssertionError("json.loads foi chamado depois de string sem fechar")

    monkeypatch.setattr(json_list.json, "loads", nao_deveria)
    with pytest.raises(InvalidJsonError, match="^JSON inválido$"):
        load_json(caminho, 1_000_000)


def test_load_json_conta_booleanos_e_nulo(tmp_path, monkeypatch):
    caminho = arquivo(tmp_path, b"[true, false, null]")
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 4)

    assert load_json(caminho, 1_000) == [True, False, None]

    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 3)
    with pytest.raises(InvalidJsonError, match="^JSON com elementos demais$"):
        load_json(caminho, 1_000)


def test_load_json_nan_acima_do_teto_para_no_teto(tmp_path, monkeypatch):
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 1)

    with pytest.raises(InvalidJsonError, match="^JSON com elementos demais$"):
        load_json(arquivo(tmp_path, b"[NaN]"), 1_000)


def test_tamanho_acima_do_limite_vem_antes_dos_elementos(tmp_path, monkeypatch):
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 1)
    caminho = arquivo(tmp_path, b"[" + b",".join([b"0"] * 10) + b"]")

    with pytest.raises(InvalidJsonError, match="^arquivo grande demais$"):
        load_json(caminho, 10)


def test_teto_de_elementos_vem_da_constante_de_producao():
    assert json_list.MAX_JSON_ELEMENTS == 2_000_000


@pytest.mark.parametrize("pedaco", [b"a", b"\\n"], ids=["simples", "escape"])
def test_load_json_string_grande_nao_custa_memoria_na_checagem(tmp_path, pedaco):
    conteudo = b'"' + pedaco * (1024 * 1024 // len(pedaco)) + b'"'

    tracemalloc.start()
    try:
        resultado = load_json(arquivo(tmp_path, conteudo), 2 * 1024**2)
        pico = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert len(resultado) > 500_000
    assert pico < 16 * 1024**2


@pytest.mark.parametrize(
    "encoding",
    [
        "utf-8",
        "utf-8-sig",
        "utf-16",
        "utf-16-le",
        "utf-16-be",
        "utf-32",
        "utf-32-le",
        "utf-32-be",
    ],
)
def test_load_json_conta_elementos_no_mesmo_encoding_do_json_loads(tmp_path, monkeypatch, encoding):
    texto = '{"a": [1, 2]}'
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 5)

    assert load_json(arquivo(tmp_path, texto.encode(encoding)), 1_000) == json.loads(texto)


@pytest.mark.parametrize(
    "corpo", [b'"\xff"', b'\xff\xfe"'], ids=["utf-8-invalido", "utf-16-truncado"]
)
def test_load_json_bytes_invalidos_viram_json_invalido(tmp_path, corpo):
    with pytest.raises(InvalidJsonError, match="^JSON inválido$"):
        load_json(arquivo(tmp_path, corpo), 1_000)


@pytest.mark.parametrize(
    "encoding",
    ["utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le", "utf-32-be"],
)
def test_load_json_conta_elementos_no_texto_decodificado_sem_bypass(
    tmp_path, monkeypatch, encoding
):
    # Em UTF-16LE (e UTF-16/UTF-32) o byte 0x22 de "Ģ" virava aspas num scanner de bytes e
    # escondia as listas vazias.
    conteudo = json.dumps(["Ģ", [[] for _ in range(30)], "x"], ensure_ascii=False).encode(encoding)
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 20)

    with pytest.raises(InvalidJsonError, match="^JSON com elementos demais$"):
        load_json(arquivo(tmp_path, conteudo), 10_000)


def test_gravacao_embrulha_em_dados_compacto_e_devolve_sha_e_tamanho_do_arquivo(tmp_path):
    destino = tmp_path / "saida.json"

    resultado = write_dados(destino, [{"a": "x", "b": 1}])

    esperado = b'{"dados":[{"a":"x","b":1}]}'
    assert destino.read_bytes() == esperado
    assert resultado.path == destino
    assert resultado.sha256 == hashlib.sha256(esperado).hexdigest()
    assert resultado.size_bytes == len(esperado)
    assert resultado.etag == ""
    assert resultado.last_modified == ""


@pytest.mark.parametrize(
    "linhas",
    [[], [{"b": 1, "a": 'ação "com" aspas'}, {"a": None, "c": [1.5, {"d": True}]}]],
    ids=["vazio", "duas_linhas"],
)
def test_o_arquivo_e_o_json_compacto_de_sempre(tmp_path, linhas):
    # Mudar um byte mudaria o SHA-256 e releria toda carga igual.
    write_dados(tmp_path / "saida.json", linhas)

    esperado = json.dumps(
        {"dados": linhas}, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    assert (tmp_path / "saida.json").read_bytes() == esperado.encode("utf-8")


def test_o_teto_do_arquivo_vale_na_gravacao_no_mesmo_byte_do_leitor(tmp_path, monkeypatch):
    linhas = [{"a": "x"}, {"a": "y"}]
    tamanho = len(b'{"dados":[{"a":"x"},{"a":"y"}]}')
    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", tamanho)
    assert write_dados(tmp_path / "cabe.json", linhas).size_bytes == tamanho

    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", tamanho - 1)
    destino = tmp_path / "nao_cabe.json"
    with pytest.raises(InvalidJsonError, match="^arquivo grande demais$"):
        write_dados(destino, linhas)
    assert not destino.exists()


def test_recusa_o_arquivo_grande_sem_monta_lo_na_memoria(tmp_path, monkeypatch):
    # Como nas votações do Senado: um valor grande repetido em cada linha (P-37).
    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", 2 * 1024**2)
    ementa = "é" * 50_000
    linhas = [{"ementa": ementa, "codigo": numero} for numero in range(300)]

    tracemalloc.start()
    try:
        with pytest.raises(InvalidJsonError, match="^arquivo grande demais$"):
            write_dados(tmp_path / "saida.json", linhas)
        pico = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert pico < 8 * 1024**2
    assert not (tmp_path / "saida.json").exists()


def test_gravacao_que_da_certo_perto_do_teto_nao_multiplica_o_texto(tmp_path, monkeypatch):
    # Perto do teto, a gravação não pode manter as partes, o join e a concatenação ao mesmo tempo.
    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", 2 * 1024**2)
    linhas = [{"a": "x" * 14_100} for _ in range(100)]
    destino = tmp_path / "saida.json"

    tracemalloc.start()
    try:
        resultado = write_dados(destino, linhas)
        pico = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    conteudo = destino.read_bytes()
    assert 1_400_000 < len(conteudo) < 2 * 1024**2
    assert resultado.size_bytes == len(conteudo)
    assert resultado.sha256 == hashlib.sha256(conteudo).hexdigest()
    assert pico < 2 * 1024**2


def test_a_ordem_das_chaves_nao_muda_o_arquivo_nem_o_sha(tmp_path):
    uma = write_dados(tmp_path / "uma.json", [{"b": 1, "a": "x"}])
    outra = write_dados(tmp_path / "outra.json", [{"a": "x", "b": 1}])

    assert (tmp_path / "uma.json").read_bytes() == (tmp_path / "outra.json").read_bytes()
    assert uma.sha256 == outra.sha256


def test_acento_vai_em_utf8_sem_escape(tmp_path):
    destino = tmp_path / "saida.json"

    resultado = write_dados(destino, [{"nome": "ação"}])

    esperado = '{"dados":[{"nome":"ação"}]}'.encode()
    assert destino.read_bytes() == esperado
    assert resultado.size_bytes == len(esperado)
    assert resultado.sha256 == hashlib.sha256(esperado).hexdigest()


@pytest.mark.parametrize("texto", ["a\ud800b", "\udfff"])
def test_surrogate_solitario_vira_erro_de_json_e_nao_grava(tmp_path, texto):
    destino = tmp_path / "saida.json"

    with pytest.raises(InvalidJsonError, match="UTF-8"):
        write_dados(destino, [{"nome": texto}])

    assert not destino.exists()


def test_aninhamento_gigante_na_gravacao_vira_erro_de_json_e_nao_grava(tmp_path):
    destino = tmp_path / "saida.json"
    fundo = 1
    for _ in range(200_000):
        fundo = {"a": fundo}

    with pytest.raises(InvalidJsonError, match="^JSON aninhado demais$") as achado:
        write_dados(destino, [{"x": fundo}])

    assert isinstance(achado.value.__context__, RecursionError)
    assert not destino.exists()
