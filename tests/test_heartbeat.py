"""Ping de saída do agendador (P-29, ADR 0043, Sessão 271).

`ping(url)` faz um GET na URL do serviço que avisa pela AUSÊNCIA do sinal. O que mais importa,
como no webhook: só `https` por padrão (o servidor de teste é http, então os testes pedem
`allowed_schemes` de propósito), redirecionamento recusado, tempo limite curto, e NENHUM erro cita
a URL (ela é o segredo: quem a tem mantém o aviso verde com o servidor caído). Servidor local, sem
rede externa. O que o serviço real responde (Healthchecks) não é exercido aqui.
"""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

SEGREDO = "segredo-do-ping-123"


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _responder(self):
        self.server.requests.append(
            {"method": self.command, "path": self.path, "headers": dict(self.headers)}
        )
        resposta = self.server.script[0]
        if resposta.get("delay"):
            time.sleep(resposta["delay"])
        self.send_response(resposta["status"])
        for nome, valor in resposta.get("headers", {}).items():
            self.send_header(nome, valor)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_POST = do_HEAD = _responder


@pytest.fixture
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    srv.requests = []
    srv.script = [{"status": 200}]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _url(server, caminho=f"/{SEGREDO}"):
    return f"http://127.0.0.1:{server.server_address[1]}{caminho}"


def _pingar(url, **extra):
    from apps.sources import heartbeat

    return heartbeat.ping(url, allowed_schemes=("http",), **extra)


def test_manda_um_get_sem_corpo_com_o_user_agent_do_projeto(server):
    from apps.sources.http_client import USER_AGENT

    _pingar(_url(server))

    assert len(server.requests) == 1
    pedido = server.requests[0]
    assert pedido["method"] == "GET"
    assert pedido["path"] == f"/{SEGREDO}"
    assert pedido["headers"]["User-Agent"] == USER_AGENT
    assert "Content-Length" not in pedido["headers"]


def test_resposta_2xx_e_sucesso_sem_retorno(server):
    server.script = [{"status": 200}]

    assert _pingar(_url(server)) is None
    assert len(server.requests) == 1


@pytest.mark.parametrize("status", [404, 429, 500, 503])
def test_erro_do_servico_levanta_heartbeaterror_com_o_status_e_sem_a_url(server, status):
    from apps.sources.heartbeat import HeartbeatError

    server.script = [{"status": status}]

    with pytest.raises(HeartbeatError) as erro:
        _pingar(_url(server))

    assert len(server.requests) == 1
    assert str(erro.value) == f"o serviço respondeu {status}"
    assert SEGREDO not in str(erro.value)
    assert "127.0.0.1" not in str(erro.value)


def test_redirecionamento_e_recusado_e_o_destino_nao_recebe_nada(server):
    from apps.sources.heartbeat import HeartbeatError

    server.script = [{"status": 302, "headers": {"Location": _url(server, "/destino")}}]

    with pytest.raises(HeartbeatError) as erro:
        _pingar(_url(server))

    assert str(erro.value) == "o serviço respondeu 302"
    assert [pedido["path"] for pedido in server.requests] == [f"/{SEGREDO}"]


def test_so_https_por_padrao_e_nao_chega_a_conectar(server):
    from apps.sources import heartbeat

    with pytest.raises(heartbeat.HeartbeatError) as erro:
        heartbeat.ping(_url(server))

    assert str(erro.value) == "URL inválida"
    assert server.requests == []
    assert SEGREDO not in str(erro.value)


@pytest.mark.parametrize(
    "url", ["file:///etc/passwd", "ftp://example.org/x", "javascript:alert(1)"]
)
def test_outros_esquemas_sao_recusados(url):
    from apps.sources import heartbeat

    with pytest.raises(heartbeat.HeartbeatError) as erro:
        heartbeat.ping(url, allowed_schemes=("http", "https"))

    assert str(erro.value) == "URL inválida"


def test_falha_de_rede_levanta_heartbeaterror_sem_a_url():
    from apps.sources.heartbeat import HeartbeatError

    with pytest.raises(HeartbeatError) as erro:
        _pingar(f"http://127.0.0.1:9/{SEGREDO}")

    assert str(erro.value) == "falha de rede"
    assert SEGREDO not in str(erro.value)
    assert erro.value.__cause__ is None
    assert erro.value.__context__ is None


def test_o_tempo_limite_padrao_cabe_nos_8_s_do_trap_do_agendador():
    # `scripts/agendador.sh` espera até 8 s no `stop`; um ping preso não pode passar disso.
    from apps.sources import heartbeat

    assert heartbeat.DEFAULT_TIMEOUT == 5.0


def test_tempo_limite_estoura_em_heartbeaterror(server):
    from apps.sources.heartbeat import HeartbeatError

    server.script = [{"status": 200, "delay": 3}]
    antes = time.monotonic()

    with pytest.raises(HeartbeatError) as erro:
        _pingar(_url(server), timeout=0.3)

    assert len(server.requests) == 1
    assert str(erro.value) == "falha de rede"
    assert time.monotonic() - antes < 2.5


# --- Formato da URL: o que o `http.client` recusaria com a URL dentro da mensagem ---
# Sondado pelo auditor (Python 3.14.10): porta não numérica e espaço no caminho dão `InvalidURL`
# com o texto da URL; colchete sem fechar dá `ValueError`.
CASOS_DE_URL = [
    ("https://hc-ping.com/00000000-0000-0000-0000-000000000000", True),
    ("https://hc-ping.com:443/00000000-0000-0000-0000-000000000000", True),
    ("http://hc-ping.com/00000000-0000-0000-0000-000000000000", False),
    ("https:///00000000-0000-0000-0000-000000000000", False),
    ("ftp://hc-ping.com/00000000-0000-0000-0000-000000000000", False),
    (f"https://hc-ping.com:{SEGREDO}/ping", False),
    (f"https://hc-ping.com/ping/{SEGREDO} x", False),
    (f"https://hc-ping.com/ping/{SEGREDO}\n", False),
    (f"https://hc-ping.com/ping/{SEGREDO}\x00", False),
    (f"https://[{SEGREDO}/ping", False),
    ("", False),
]


def test_is_valid_url_confere_o_formato_inteiro():
    from apps.sources import heartbeat

    errados = [
        f"{url!r}: esperado {esperado}"
        for url, esperado in CASOS_DE_URL
        if heartbeat.is_valid_url(url) is not esperado
    ]

    assert errados == []


def test_url_malformada_e_recusada_sem_conectar_e_sem_citar_o_segredo(server):
    from apps.sources import heartbeat

    # Premissa: a mesma URL, bem formada, chega ao servidor (o teste não passa por falta de rede).
    _pingar(_url(server))
    assert len(server.requests) == 1

    malformadas = [
        f"http://127.0.0.1:{SEGREDO}/ping",
        f"http://127.0.0.1:{server.server_address[1]}/ping/{SEGREDO} x",
        f"http://[{SEGREDO}/ping",
    ]
    vazaram = []
    for url in malformadas:
        with pytest.raises(heartbeat.HeartbeatError) as erro:
            _pingar(url)
        textos = [str(erro.value), repr(erro.value), repr(erro.value.args)]
        if erro.value.__cause__ is not None or erro.value.__context__ is not None:
            vazaram.append(f"{url!r}: cadeia de exceção")
        if any(SEGREDO in texto for texto in textos):
            vazaram.append(f"{url!r}: segredo na mensagem")
        if str(erro.value) != "URL inválida":
            vazaram.append(f"{url!r}: texto {erro.value!s}")

    assert vazaram == []
    assert len(server.requests) == 1
