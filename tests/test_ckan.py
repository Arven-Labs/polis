"""Testes da leitura da licença declarada no CKAN (ADR 0008, decisão 2).

O cliente é falso: escreve o JSON combinado no destino ou levanta o erro combinado, sem rede.
"""

import json
from pathlib import Path

import pytest

from apps.sources.ckan import MAX_BYTES, CkanError, read_license_id
from apps.sources.http_client import BlockedError, DownloadError, DownloadResult

URL = "https://dadosabertos.tse.jus.br/api/3/action/package_show?id=candidatos-2026"


class FakeJsonClient:
    """Escreve o JSON combinado no destino ou levanta o erro combinado.

    Guarda o `max_bytes` de cada chamada, mas não o aplica: o limite em si é do `PoliteClient`
    (testado em `test_http_client.py` e, com o cliente real, em `test_ingestion.py`).
    """

    def __init__(self, conteudo=None, error=None):
        self.conteudo = conteudo
        self.error = error
        self.calls = []
        self.max_bytes_usados = []

    def download(self, url, destination, *, max_bytes=None):
        self.calls.append(url)
        self.max_bytes_usados.append(max_bytes)
        if self.error is not None:
            raise self.error
        if isinstance(self.conteudo, bytes):
            dados = self.conteudo
        else:
            dados = json.dumps(self.conteudo).encode()
        Path(destination).write_bytes(dados)
        return DownloadResult(
            path=Path(destination), sha256="x", size_bytes=len(dados), etag="", last_modified=""
        )


def pacote(**result):
    return {"success": True, "result": result}


def test_devolve_o_license_id_do_pacote(tmp_path):
    cliente = FakeJsonClient(pacote(license_id="cc-by", name="candidatos-2026"))
    assert read_license_id(cliente, URL, tmp_path) == "cc-by"
    assert cliente.calls == [URL]


def test_license_id_vazio_devolve_vazio(tmp_path):
    assert read_license_id(FakeJsonClient(pacote(license_id="")), URL, tmp_path) == ""


def test_pacote_sem_license_id_devolve_vazio(tmp_path):
    assert read_license_id(FakeJsonClient(pacote(name="x")), URL, tmp_path) == ""


def test_license_id_nulo_devolve_vazio(tmp_path):
    assert read_license_id(FakeJsonClient(pacote(license_id=None)), URL, tmp_path) == ""


@pytest.mark.parametrize(
    "conteudo",
    [
        {"success": False, "error": {"message": "Not found"}},
        {"success": True},
        {"success": True, "result": []},
        {"success": True, "result": {"license_id": 123}},
        [1, 2, 3],
        b"isto nao e json",
        b"",
    ],
)
def test_resposta_fora_do_formato_levanta_ckan_error(tmp_path, conteudo):
    with pytest.raises(CkanError):
        read_license_id(FakeJsonClient(conteudo), URL, tmp_path)


def test_aninhamento_gigante_vira_ckan_error_e_nao_recursion_error(tmp_path):
    with pytest.raises(CkanError, match="não é JSON") as achado:
        read_license_id(FakeJsonClient(b"[" * 200_000), URL, tmp_path)

    assert achado.value.__cause__ is None
    assert achado.value.__suppress_context__ is True
    assert not isinstance(achado.value.__context__, RecursionError)


def test_json_acima_do_teto_de_elementos_vira_ckan_error(tmp_path, monkeypatch):
    monkeypatch.setattr("apps.sources.json_list.MAX_JSON_ELEMENTS", 5)
    with pytest.raises(CkanError, match="não é JSON"):
        read_license_id(FakeJsonClient(pacote(license_id="cc-by")), URL, tmp_path)


@pytest.mark.parametrize("constante", [b"NaN", b"Infinity", b"-Infinity"])
def test_constante_nao_json_vira_ckan_error(tmp_path, constante):
    conteudo = b'{"success": true, "result": {"license_id": "cc-by", "extra": ' + constante + b"}}"
    with pytest.raises(CkanError, match="não é JSON"):
        read_license_id(FakeJsonClient(conteudo), URL, tmp_path)


def test_resposta_grande_demais_levanta_ckan_error(tmp_path):
    grande = pacote(license_id="cc-by", notes="x" * 2000)
    with pytest.raises(CkanError, match="passa do tamanho permitido"):
        read_license_id(FakeJsonClient(grande), URL, tmp_path, max_bytes=1000)


def test_tamanho_no_limite_e_aceito_e_um_byte_acima_e_recusado(tmp_path):
    conteudo = json.dumps(pacote(license_id="cc-by")).encode()
    limite = len(conteudo)

    assert read_license_id(FakeJsonClient(conteudo), URL, tmp_path, max_bytes=limite) == "cc-by"
    with pytest.raises(CkanError, match="passa do tamanho permitido"):
        read_license_id(FakeJsonClient(conteudo), URL, tmp_path, max_bytes=limite - 1)


@pytest.mark.parametrize(
    "encoding", ["utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32"]
)
def test_aceita_os_encodings_que_o_json_loads_aceitava(tmp_path, encoding):
    conteudo = json.dumps(pacote(license_id="cc-by")).encode(encoding)

    assert read_license_id(FakeJsonClient(conteudo), URL, tmp_path) == "cc-by"


def test_bytes_invalidos_viram_ckan_error(tmp_path):
    with pytest.raises(CkanError, match="não é JSON"):
        read_license_id(FakeJsonClient(b'"\xff"'), URL, tmp_path)


def test_erro_de_io_de_load_json_nao_vira_ckan_error(tmp_path, monkeypatch):
    from apps.sources import ckan

    def falha(destination, max_bytes):
        raise OSError("disco")

    monkeypatch.setattr(ckan, "load_json", falha, raising=False)
    with pytest.raises(OSError):
        read_license_id(FakeJsonClient(pacote(license_id="cc-by")), URL, tmp_path)


def test_load_json_recebe_o_mesmo_max_bytes_da_chamada(tmp_path, monkeypatch):
    from apps.sources import ckan

    visto = {}

    def registra(destination, max_bytes):
        visto["max_bytes"] = max_bytes
        return {"success": True, "result": {"license_id": "cc-by"}}

    monkeypatch.setattr(ckan, "load_json", registra, raising=False)
    assert (
        read_license_id(FakeJsonClient(pacote(license_id="cc-by")), URL, tmp_path, max_bytes=1234)
        == "cc-by"
    )
    assert visto == {"max_bytes": 1234}


def test_baixa_com_o_teto_padrao_do_leitor(tmp_path):
    cliente = FakeJsonClient(pacote(license_id="cc-by"))

    assert read_license_id(cliente, URL, tmp_path) == "cc-by"
    assert cliente.calls == [URL], "controle: o download aconteceu"
    assert cliente.max_bytes_usados == [MAX_BYTES]


def test_baixa_com_o_teto_que_o_chamador_passou(tmp_path):
    cliente = FakeJsonClient(pacote(license_id="cc-by"))

    assert read_license_id(cliente, URL, tmp_path, max_bytes=1000) == "cc-by"
    assert cliente.max_bytes_usados == [1000]


def test_erro_de_download_e_de_bloqueio_passam_sem_serem_engolidos(tmp_path):
    with pytest.raises(BlockedError):
        read_license_id(FakeJsonClient(error=BlockedError("bloqueio")), URL, tmp_path)
    with pytest.raises(DownloadError):
        read_license_id(FakeJsonClient(error=DownloadError("rede")), URL, tmp_path)


def test_a_mensagem_do_erro_nao_cita_o_conteudo_da_resposta(tmp_path):
    segredo = "VALOR-QUE-NAO-PODE-VAZAR"
    with pytest.raises(CkanError) as erro:
        read_license_id(FakeJsonClient({"success": False, "error": segredo}), URL, tmp_path)
    assert segredo not in str(erro.value)
