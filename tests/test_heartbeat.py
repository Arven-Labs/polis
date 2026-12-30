"""Ping de saída do agendador (P-29, ADR 0043, Sessão 271).

`ping(url)` faz um GET na URL do serviço que avisa pela AUSÊNCIA do sinal. O que mais importa,
como no webhook: só `https` por padrão (o servidor de teste é http, então os testes pedem
`allowed_schemes` de propósito), redirecionamento recusado, tempo limite curto, e NENHUM erro cita
a URL (ela é o segredo: quem a tem mantém o aviso verde com o servidor caído). Servidor local, sem
rede externa. O que o serviço real responde (Healthchecks) não é exercido aqui.
"""

import http.client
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
        tamanho = resposta.get("declared_length", "0")
        self.send_header("Content-Length", str(tamanho))
        self.end_headers()
        if resposta.get("declared_length") is not None:
            self.close_connection = True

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


@pytest.mark.parametrize("status", [200, 204, 299])
def test_resposta_2xx_e_sucesso_sem_retorno(server, status):
    server.script = [{"status": status}]

    assert _pingar(_url(server)) is None
    assert len(server.requests) == 1


@pytest.mark.parametrize("status", [300, 404, 429, 500, 503])
def test_erro_do_servico_levanta_heartbeaterror_com_o_status_e_sem_a_url(server, status):
    from apps.sources.heartbeat import HeartbeatError

    server.script = [{"status": status}]

    with pytest.raises(HeartbeatError) as erro:
        _pingar(_url(server))

    assert len(server.requests) == 1
    assert str(erro.value) == f"o serviço respondeu {status}"
    assert SEGREDO not in str(erro.value)
    assert "127.0.0.1" not in str(erro.value)
    assert erro.value.__cause__ is None
    assert erro.value.__context__ is None


@pytest.mark.parametrize("variavel", ["http_proxy", "HTTP_PROXY"])
def test_o_proxy_do_ambiente_e_ignorado(server, monkeypatch, variavel):
    # Um proxy morto no ambiente (o `~/.docker/config.json` do host pode injetá-lo nos contêineres)
    # não pode interceptar o ping: o opener não tem `ProxyHandler`.
    for nome in ("http_proxy", "HTTP_PROXY", "no_proxy", "NO_PROXY"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv(variavel, "http://127.0.0.1:9")

    assert _pingar(_url(server)) is None
    assert len(server.requests) == 1


@pytest.mark.parametrize("status", [403, 500])
def test_status_com_content_length_gigante_chega_ao_erro_do_servico(server, status):
    # P-57: no 3.14.11 o `HTTPResponse` padrão perde o status com `Content-Length` de mais de
    # 4300 dígitos e `ping` dizia "falha de rede"; o status tem de chegar como no 3.14.10.
    from apps.sources.heartbeat import HeartbeatError

    server.script = [{"status": status, "declared_length": "9" * 5000}]

    with pytest.raises(HeartbeatError) as erro:
        _pingar(_url(server))

    assert str(erro.value) == f"o serviço respondeu {status}"
    assert SEGREDO not in str(erro.value)
    assert erro.value.__cause__ is None
    assert erro.value.__context__ is None


def test_200_com_content_length_gigante_e_sucesso(server):
    server.script = [{"status": 200, "declared_length": "9" * 5000}]

    assert _pingar(_url(server)) is None
    assert len(server.requests) == 1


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


def test_o_tempo_limite_padrao_e_menor_que_a_espera_de_8_s_do_trap_do_agendador():
    # `scripts/agendador.sh` espera até 8 s no `stop`. Os 5 s valem POR OPERAÇÃO do socket, não
    # para o ping inteiro (DNS, vários endereços e resposta gotejada passam disso): este teste só
    # fixa o padrão, e o limite real está em `heartbeat.py`, no ADR 0043 e no runbook.
    from apps.sources import heartbeat

    assert heartbeat.DEFAULT_TIMEOUT == 5.0


@pytest.mark.parametrize(
    "erro",
    [
        http.client.InvalidURL(f"nonnumeric port: '{SEGREDO}'"),
        http.client.BadStatusLine(SEGREDO),
        OSError(SEGREDO),
        ValueError(SEGREDO),
        UnicodeError(SEGREDO),
    ],
    ids=["InvalidURL", "BadStatusLine", "OSError", "ValueError", "UnicodeError"],
)
def test_excecao_do_opener_vira_heartbeaterror_sem_o_texto_nem_a_cadeia(monkeypatch, erro):
    # Premissa do teste: a exceção cita o segredo (o `http.client` real faz isso com `InvalidURL`).
    # O que impede o vazamento é o `except` que não guarda a exceção e o `raise` fora dele.
    from apps.sources import heartbeat

    assert SEGREDO in str(erro) or SEGREDO in repr(erro)

    class OpenerQueFalha:
        def open(self, request, timeout=None):
            raise erro

    monkeypatch.setattr(heartbeat, "build_opener", OpenerQueFalha)

    with pytest.raises(heartbeat.HeartbeatError) as capturado:
        heartbeat.ping("https://hc-ping.example.org/x")

    assert str(capturado.value) == "falha de rede"
    assert SEGREDO not in repr(capturado.value)
    assert capturado.value.__cause__ is None
    assert capturado.value.__context__ is None


def test_sem_timeout_explicito_o_ping_passa_o_padrao_ao_opener(monkeypatch):
    # `DEFAULT_TIMEOUT == 5.0` (teste acima) não basta: um `timeout=None` na assinatura deixaria o
    # ping de produção sem prazo e todos os outros testes verdes (passam `timeout=` à mão).
    from apps.sources import heartbeat

    vistos = []

    class OpenerQueRegistra:
        def open(self, request, timeout=None):
            vistos.append(timeout)
            raise OSError("sem rede")

    monkeypatch.setattr(heartbeat, "build_opener", OpenerQueRegistra)

    with pytest.raises(heartbeat.HeartbeatError):
        heartbeat.ping("https://hc-ping.example.org/x")

    assert vistos == [heartbeat.DEFAULT_TIMEOUT]


def test_tempo_limite_estoura_em_heartbeaterror(server):
    from apps.sources.heartbeat import HeartbeatError

    server.script = [{"status": 200, "delay": 3}]
    antes = time.monotonic()

    with pytest.raises(HeartbeatError) as erro:
        _pingar(_url(server), timeout=0.3)

    assert len(server.requests) == 1
    assert str(erro.value) == "falha de rede"
    assert time.monotonic() - antes < 2.5


# --- Formato da URL, conferido ANTES de conectar ---
# Sondado (Python 3.14.10): porta não numérica e espaço no caminho dão `InvalidURL` com o texto da
# URL, e colchete sem fechar dá `ValueError`; o `except` do `ping` os captura sem vazar, mas sem o
# pré-check o texto seria "falha de rede". Já `@`, `\` e `%` no host o `http.client` aceita e o
# nome iria ao DNS como está.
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
    (f"https://hc-ping.com/ping/{SEGREDO}\x7f", False),
    (f"https://[{SEGREDO}/ping", False),
    ("https://hc-ping.com:65536/x", False),
    # Revisão da Sessão 271. Destes, alguns o `http.client` aceita e o nome iria ao DNS (`S@host`,
    # `host\S`, `h%0aS`: erro de digitação do dono, como `https://hc-ping.com\<uuid>`); outros ele
    # recusaria com `InvalidURL` (`user:S@host`), que sairia como `falha de rede`.
    ("https://hç-ping.com/x", False),
    (f"https://user:{SEGREDO}@hc-ping.com/x", False),
    (f"https://{SEGREDO}@hc-ping.com/x", False),
    ("https://@hc-ping.com/x", False),
    (f"https://hc-ping.com\\{SEGREDO}/x", False),
    (f"https://hc-ping.com%3A{SEGREDO}/x", False),
    (f"https://h%0a{SEGREDO}.example/x", False),
    (f"https://{SEGREDO}%40hc-ping.com/x", False),
    (f"https://hc-ping.com/{SEGREDO}\xe1", False),
    (f"https://hc-ping.com/{SEGREDO}\u200b", False),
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
        # Sem esquema (o dono esqueceu o `https://`): o `Request(...)` levantaria `ValueError` com a
        # URL inteira se o pré-check não a recusasse antes (sondado na revisão da Sessão 271).
        f"127.0.0.1/{SEGREDO}",
        f"hc-ping.com/{SEGREDO}",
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
