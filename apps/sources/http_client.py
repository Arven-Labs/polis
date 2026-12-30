"""Cliente HTTP com etiqueta de rede para a coleta (ADR 0008, decisões 4 e 5).

Regras que este módulo aplica:
- `User-Agent` próprio e honesto, fixo (`USER_AGENT`), sem parâmetro para trocá-lo (decisão 4);
- só os esquemas permitidos (https por padrão): `urllib` abriria `file:` e `ftp:` sozinho;
- redirecionamento (3xx) recusado: seguir um redirecionamento furaria a regra por host e a URL
  cadastrada no `Dataset`;
- em série, com pausa mínima entre requisições ao mesmo host (decisão 5);
- 429 e 503: recuo exponencial respeitando `Retry-After`, com teto e número máximo de tentativas;
- 403, 401 e 451: `BlockedError`, sem nova tentativa; a instância recusa novas requisições ao
  host (a coleta daquele host para; nunca se tenta de novo com outra identidade);
- qualquer outro erro HTTP ou de rede: `DownloadError`, sem nova tentativa;
- download em fluxo para um arquivo temporário ao lado do destino, conferindo `Content-Length` e
  `max_bytes` (o do cliente, que cada chamada pode só reduzir); `Content-Length` presente e
  ilegível (ou repetido) é recusado (não vira "sem tamanho declarado"); só depois de íntegro é
  renomeado.
  Falha não deixa arquivo parcial nem altera um arquivo anterior (ADR 0005, decisão 9: falha
  técnica nunca apaga);
- `Content-Length` de mais de 4300 dígitos (até o limite de linha do `http.client`, ~64 KiB) no
  Python 3.14.11 não perde o status nem a resposta: `_WatchedResponse` deixa o comprimento
  desconhecido (ou zero em 204/304/1xx/HEAD), como o 3.14.10 fazia, e o caminho normal de
  `_open_blocking`/`_save` decide (P-51);
- prazo total por download (`total_timeout`, padrão 1800 s; `inf` o desliga). O `timeout` por
  operação de socket não basta: um host que manda 1 byte a cada 29 s nunca o estoura. O prazo é
  medido com o `clock` injetado e começa a contar ANTES da abertura da resposta (conexão, TLS e
  cabeçalhos entram na conta); as pausas de cortesia e a espera de 429 e 503 não contam (cada
  tentativa recomeça). O que o prazo cobre e o que NÃO cobre:
  - corpo com `Content-Length` (ou sem enquadramento): o corpo é lido por `read1` (uma leitura de
    socket por volta, em vez de `read`, que encadeia leituras) e o prazo é conferido depois de cada
    leitura, inclusive a que devolve o fim. O corte vem na primeira checagem depois do prazo, então
    pode vir até um `timeout` por operação depois dele. Um download completo cuja leitura final
    passa do prazo falha (intencional). Com `Content-Length`, o `read1` que completa o corpo já
    fecha a conexão e o seguinte devolve `b""` sem I/O, então um "fim lento" só ocorre em
    resposta chunked ou sem `Content-Length`;
  - watchdog (P-20): o `readline` do `http.client` (status, cabeçalhos, linha do tamanho de cada
    pedaço `chunked`, extensões e trailers) lê várias vezes por chamada e não devolve o controle
    a cada leitura. Por isso cada tentativa tem uma thread (`_Watchdog`, tempo REAL, não o `clock`
    injetado) que, ao vencer o prazo, faz `shutdown` do socket (o público `conn.sock`, registrado
    pela conexão ao ficar pronta); a leitura bloqueada acorda e o erro vira o do prazo. Vale para
    tudo depois que a conexão (e o TLS) fica pronta; a thread nasce antes da abertura e, se vencer
    antes, o socket é cortado ao ser registrado;
  - abertura (DNS, conexão TCP, aperto de mão TLS e cabeçalhos): o `opener.open` roda numa thread
    de trabalho (`_Handoff`, nome `polis-abertura`) e a principal espera no máximo `total_timeout`
    em tempo real. Estourou: o watchdog marca o prazo, corta o socket se já existir, e a thread é
    ABANDONADA (o `getaddrinfo` não tem timeout nem cancelamento; ela só termina quando o
    resolvedor do SO desistir, dezenas de segundos). Se ela terminar depois com uma resposta, é
    ela quem a fecha. Custo: uma thread a mais por download. O aperto de mão TLS, sozinho, já
    era limitado pelo `timeout` do socket como prazo ÚNICO do handshake inteiro (CPython; o teste
    de CI o confirma), então o ganho real desta thread é o DNS e a conexão TCP com vários
    endereços (N x `timeout`), que antes só tinham o teto do resolvedor do SO.

Segurança dos erros: as mensagens citam só o host e o status (e, quando o limite de bytes recusa,
o número do limite), nunca a URL completa (a query pode ter token), o corpo da resposta nem o
texto da exceção original. Os erros são levantados fora de qualquer `except`, então não carregam
`__context__`.

O módulo não importa Django nem toca no banco. Ligar o cliente ao `Dataset` e ao `IngestionRun`
(e mapear os erros para `error_code`) é da camada que o usa.

Atenção para quem consome:
- Use uma instância por thread: as pausas por host e o bloqueio de host (`_last_request`,
  `_blocked_hosts`) não têm trava. O watchdog é por tentativa e viaja na requisição
  (`request.watchdog`), então uma thread de abertura abandonada que acorda durante o `download`
  seguinte registra o socket no watchdog velho (já vencido, que o corta antes do envio), nunca
  no novo. Threads abandonadas se acumulam enquanto o resolvedor demora (cada uma ainda tenta os
  endereços depois de acordar, mas o socket é cortado ao ser registrado).
- Uma exceção inesperada na thread de abertura (não `OSError`, `HTTPException` ou `ValueError`)
  é relançada na thread principal; se a thread já foi abandonada, ela se perde.
- O bloqueio de host vale só para a instância; a persistência (`blocked` no `IngestionRun`) é de
  quem chama.
- Não há proxy do ambiente nem verificação de IP privado: a URL vem do cadastro do `Dataset`.
"""

import functools
import hashlib
import http.client
import math
import os
import socket
import tempfile
import threading
import time
import urllib.request
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit

USER_AGENT = "polis-coletor (+https://github.com/masterlxz/polis)"

BLOCKED_STATUSES = frozenset({401, 403, 451})
BACKOFF_STATUSES = frozenset({429, 503})
CHUNK_SIZE = 1024 * 1024
WATCHDOG_THREAD_NAME = "polis-prazo-total"
OPEN_THREAD_NAME = "polis-abertura"


class _Watchdog:
    """Prazo de tempo real de UM download (uma tentativa): ao vencer, desliga o socket.

    O `shutdown` acorda qualquer leitura bloqueada em outra thread (o `recv` devolve fim de
    arquivo), inclusive as que o `http.client` faz sozinho (status, cabeçalhos, tamanho do pedaço,
    trailers). Chama-se o método da classe base `socket.socket`: o `SSLSocket.shutdown` zera o
    objeto TLS enquanto a thread de leitura ainda está dentro dele. Sem prazo finito, não cria
    thread.
    """

    def __init__(self, seconds):
        self.expired = False
        self._lock = threading.Lock()
        self._sock = None
        self._timer = None
        if seconds != math.inf:
            self._timer = threading.Timer(min(seconds, threading.TIMEOUT_MAX), self.expire)
            self._timer.name = WATCHDOG_THREAD_NAME
            self._timer.daemon = True
            self._timer.start()

    def register(self, sock):
        """Chamado quando a conexão fica pronta; se o prazo já venceu, corta de uma vez."""
        with self._lock:
            self._sock = sock
            expired = self.expired
        if expired:
            self._cut(sock)

    def expire(self):
        """O prazo venceu: marca e corta o socket, se a conexão já existir."""
        with self._lock:
            self.expired = True
            sock = self._sock
        if sock is not None:
            self._cut(sock)

    @staticmethod
    def _cut(sock):
        try:
            socket.socket.shutdown(sock, socket.SHUT_RDWR)
        except OSError:
            pass  # já fechado ou desligado: o que se queria

    def stop(self):
        if self._timer is not None:
            self._timer.cancel()
            self._timer.join()


class _Handoff:
    """Entrega o resultado de uma thread de trabalho à principal, que pode desistir de esperar.

    `getaddrinfo` (DNS) é uma chamada de C bloqueante, sem timeout e sem como cancelar de fora:
    só dá para parar de esperar por ela. A principal chama `wait`; se o prazo estoura, a thread é
    marcada como abandonada e, se ela terminar depois com uma resposta, é ela quem a fecha (senão
    a conexão vazaria). A decisão "terminou a tempo" ou "foi abandonada" é tomada sob o mesmo lock.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._abandoned = False
        self._result = None
        self._error = None

    def run(self, function, *args):
        try:
            result = function(*args)
        except Exception as error:  # a principal relança: um erro inesperado não some
            with self._lock:
                self._error = error
                self._done.set()
            return
        with self._lock:
            self._result = result
            abandoned = self._abandoned
            self._done.set()
        if abandoned and result[0] is not None:
            result[0].close()

    def wait(self, timeout):
        """True se a thread terminou a tempo; False se estourou (e agora está abandonada).

        Uma interrupção da principal (Ctrl-C) durante a espera também abandona a thread, para ela
        fechar a resposta que trouxer depois.
        """
        try:
            self._done.wait(timeout)
        except BaseException:
            with self._lock:
                self._abandoned = True
            raise
        with self._lock:
            if self._done.is_set():
                return True
            self._abandoned = True
            return False

    def result(self):
        if self._error is not None:
            raise self._error
        return self._result


class _WatchedResponse(http.client.HTTPResponse):
    """Preserva status e cabeçalhos quando `begin()` não converte o `Content-Length`.

    No Python 3.14.11 o `begin()` do `http.client` chama `int()` no `Content-Length` só de
    dígitos sem o `try` que o 3.14.10 tinha: de 4301 dígitos até o limite de linha do
    `http.client` (~64 KiB), o `ValueError` sobe depois de status e cabeçalhos já lidos, e a
    abertura perde o status (403 vira "Falha de rede", 429 não recua; P-51). Aqui o comprimento
    fica desconhecido, como no 3.14.10 (com zero em 204/304/1xx/HEAD) e `will_close` segue a
    regra do stdlib (comprimento desconhecido fecha a conexão); status e cabeçalhos seguem para
    `_open_blocking`/`_save`.
    """

    def begin(self):
        try:
            super().begin()
        except LookupError:
            if (
                self.headers is None
                or type(getattr(self, "status", None)) is not int
                or type(getattr(self, "chunked", None)) is not bool
                or type(getattr(self, "will_close", None)) is not bool
            ):
                raise
            self.length = None
            if (
                self.status in (http.client.NO_CONTENT, http.client.NOT_MODIFIED)
                or 100 <= self.status < 200
                or self._method == "HEAD"
            ):
                self.length = 0
            if not self.will_close and not self.chunked and self.length is None:
                self.will_close = True


class _WatchedConnectionMixin:
    """Avisa o watchdog quando o socket (já com TLS, se houver) fica pronto."""

    response_class = _WatchedResponse

    def __init__(self, *args, on_connect, **kwargs):
        super().__init__(*args, **kwargs)
        self._on_connect = on_connect

    def connect(self):
        super().connect()
        self._on_connect(self.sock)


class _WatchedHTTPConnection(_WatchedConnectionMixin, http.client.HTTPConnection):
    pass


class _WatchedHTTPSConnection(_WatchedConnectionMixin, http.client.HTTPSConnection):
    pass


def _watched(connection_class, request):
    """A conexão avisa o watchdog DESTA requisição (`request.watchdog`), não um da instância.

    Uma thread de abertura abandonada pode acordar durante o `download` seguinte; se o registro
    fosse feito num watchdog da instância, ela registraria o socket velho no watchdog novo.
    """
    return functools.partial(connection_class, on_connect=request.watchdog.register)


class _WatchedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_watched(_WatchedHTTPConnection, req), req)


class _WatchedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        # `context` é o padrão do urllib (o de `http.client`, com ALPN http/1.1 e verificação de
        # certificado e de nome), o mesmo que o `https_open` original usa.
        return self.do_open(_watched(_WatchedHTTPSConnection, req), req, context=self._context)


class DownloadError(Exception):
    """Falha de download. A mensagem cita só host e status."""


class BlockedError(DownloadError):
    """A fonte recusou o coletor (403, 401, 451). Quem decide o que fazer é o dono."""


@dataclass(frozen=True)
class DownloadResult:
    path: Path
    sha256: str
    size_bytes: int
    etag: str
    last_modified: str


class PoliteClient:
    def __init__(
        self,
        *,
        min_interval=3.0,
        max_attempts=4,
        backoff_base=3.0,
        backoff_cap=300.0,
        timeout=30.0,
        total_timeout=1800.0,
        max_bytes=2 * 1024**3,
        allowed_schemes=("https",),
        sleep=time.sleep,
        clock=time.monotonic,
        wall_clock=time.time,
    ):
        # `timeout` vai ao socket (finito) e `min(timeout, total_timeout)` precisa de números:
        # validar aqui mantém `_open` sem levantar. `total_timeout=inf` desliga o prazo.
        if type(timeout) not in (int, float) or not 0 < timeout < math.inf:
            raise ValueError("timeout deve ser um número positivo e finito (segundos).")
        if type(total_timeout) not in (int, float) or not total_timeout > 0:
            raise ValueError("total_timeout deve ser um número positivo (segundos).")
        self._min_interval = min_interval
        self._max_attempts = max_attempts
        self._backoff_base = backoff_base
        self._backoff_cap = backoff_cap
        self._timeout = timeout
        self._total_timeout = total_timeout
        self._max_bytes = max_bytes
        self._allowed_schemes = tuple(allowed_schemes)
        self._sleep = sleep
        self._clock = clock
        self._wall_clock = wall_clock
        self._last_request = {}
        self._blocked_hosts = set()
        self._opener = self._build_opener()

    @staticmethod
    def _build_opener():
        # Sem HTTPRedirectHandler (3xx vira erro), sem ProxyHandler, sem File/FTP.
        opener = urllib.request.OpenerDirector()
        for handler in (
            _WatchedHTTPHandler(),
            _WatchedHTTPSHandler(),
            urllib.request.HTTPDefaultErrorHandler(),
            urllib.request.HTTPErrorProcessor(),
        ):
            opener.add_handler(handler)
        return opener

    def download(self, url, destination, *, max_bytes=None):
        """Baixa `url` para `destination`.

        `max_bytes` (opcional) é o limite desta chamada; o efetivo é o menor entre ele e o teto do
        cliente, então a chamada só pode reduzir o teto, nunca alargá-lo. `None` usa o do cliente.
        """
        if max_bytes is not None and (type(max_bytes) is not int or max_bytes <= 0):
            raise ValueError("max_bytes deve ser um inteiro positivo ou None.")
        limit = self._max_bytes if max_bytes is None else min(max_bytes, self._max_bytes)
        try:
            parts = urlsplit(url)
            host = parts.hostname
        except ValueError:
            parts = host = None
        if parts is None:
            raise DownloadError("URL malformada.")
        if parts.scheme not in self._allowed_schemes:
            raise DownloadError(f"Esquema não permitido: {parts.scheme!r}.")
        if not host:
            raise DownloadError("URL sem host.")
        if host in self._blocked_hosts:
            raise BlockedError(f"{host} bloqueou o coletor; a coleta deste host está parada.")

        for attempt in range(1, self._max_attempts + 1):
            self._pause(host)
            started = self._clock()
            watchdog = _Watchdog(self._total_timeout)
            try:
                response, status, retry_after, network_failed = self._open(url, watchdog)
                if response is not None:
                    return self._save(response, host, Path(destination), limit, started, watchdog)
            finally:
                watchdog.stop()
            if watchdog.expired:
                raise DownloadError(self._deadline_message(host))
            if network_failed:
                raise DownloadError(f"Falha de rede ao acessar {host}.")
            if status in BLOCKED_STATUSES:
                self._blocked_hosts.add(host)
                raise BlockedError(f"{host} respondeu {status}; a coleta deste host parou.")
            if status in BACKOFF_STATUSES and attempt < self._max_attempts:
                self._sleep(self._wait(attempt, retry_after))
                continue
            raise DownloadError(f"{host} respondeu {status} (tentativa {attempt}).")
        raise DownloadError(f"Sem tentativas disponíveis para {host}.")

    def _pause(self, host):
        last = self._last_request.get(host)
        if last is not None:
            wait = self._min_interval - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_request[host] = self._clock()

    def _open(self, url, watchdog):
        """Abre `url` numa thread e espera no máximo o prazo total (DNS, TCP, TLS e cabeçalhos).

        Estourou: o watchdog marca o prazo (e corta o socket, se já existir) e a thread é
        abandonada; `download` converte isso na mensagem do prazo.
        """
        handoff = _Handoff()
        worker = threading.Thread(
            target=handoff.run,
            args=(self._open_blocking, url, watchdog),
            name=OPEN_THREAD_NAME,
            daemon=True,
        )
        try:
            worker.start()
        except RuntimeError:  # "can't start new thread": falta de recurso é falha de rede
            return None, None, None, True
        total = None if self._total_timeout == math.inf else self._total_timeout
        if not handoff.wait(None if total is None else min(total, threading.TIMEOUT_MAX)):
            watchdog.expire()
            return None, None, None, True
        return handoff.result()

    @staticmethod
    def _new_request(url, watchdog):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
        request.watchdog = watchdog  # lido por `_watched`: o registro do socket é desta tentativa
        return request

    def _open_blocking(self, url, watchdog):
        """Devolve (resposta, status, Retry-After, falha de rede); só levanta o inesperado."""
        request = self._new_request(url, watchdog)
        response = status = retry_after = None
        network_failed = False
        try:
            response = self._opener.open(request, timeout=min(self._timeout, self._total_timeout))
        except HTTPError as error:
            status = error.code
            retry_after = error.headers.get("Retry-After")
            error.close()
        except OSError, http.client.HTTPException, ValueError:
            network_failed = True
        return response, status, retry_after, network_failed

    def _wait(self, attempt, retry_after):
        backoff = self._backoff_base * 2 ** (attempt - 1)
        requested = self._parse_retry_after(retry_after)
        wait = backoff if requested is None else max(backoff, requested)
        return min(wait, self._backoff_cap)

    def _parse_retry_after(self, value):
        if not value:
            return None
        value = value.strip()
        if value.isascii() and value.isdigit():
            return float(value)
        try:
            moment = parsedate_to_datetime(value)
        except TypeError, ValueError:
            return None
        return max(0.0, moment.timestamp() - self._wall_clock())

    def _deadline_message(self, host):
        # `.15g`: sem notação científica até 1e15 (`:g` daria "1e+06").
        return f"Download de {host} acima do prazo de {self._total_timeout:.15g} segundos."

    def _save(self, response, host, destination, limit, started, watchdog):
        content_lengths = response.headers.get_all("Content-Length") or []
        content_length = content_lengths[0] if len(content_lengths) == 1 else None
        declared = _parse_length(content_length)
        etag = response.headers.get("ETag", "")
        last_modified = response.headers.get("Last-Modified", "")
        if len(content_lengths) > 1 or (content_length is not None and declared is None):
            response.close()
            raise DownloadError(f"Download de {host} recusado: Content-Length inválido.")
        if declared is not None and declared > limit:
            response.close()
            raise DownloadError(f"{host} anunciou arquivo acima do limite de {limit} bytes.")

        digest = hashlib.sha256()
        received = 0
        problem = None
        handle, temporary_name = tempfile.mkstemp(
            dir=destination.parent, prefix=f".{destination.name}.", suffix=".part"
        )
        temporary = Path(temporary_name)
        saved = False
        try:
            try:
                with response, os.fdopen(handle, "wb") as file:
                    while True:
                        # `read1`: no máximo uma leitura de socket por volta. `read(CHUNK_SIZE)`
                        # só volta com 1 MiB ou no fim e encadearia leituras: um host de 1 byte a
                        # cada 29 s nunca estouraria o `timeout` nem devolveria o controle aqui.
                        chunk = response.read1(CHUNK_SIZE)
                        if self._clock() - started > self._total_timeout:
                            problem = "prazo"
                            break
                        if not chunk:
                            break
                        received += len(chunk)
                        if received > limit:
                            problem = f"acima do limite de {limit} bytes"
                            break
                        digest.update(chunk)
                        file.write(chunk)
            except OSError, http.client.HTTPException:
                problem = "interrompido"
            if watchdog.expired and problem in (None, "interrompido"):
                # O watchdog desligou o socket: o fim da leitura (limpo ou com erro) é do prazo.
                # Vale também para o download que terminou no mesmo instante, como a regra do
                # relógio (a leitura final que passa do prazo falha).
                problem = "prazo"
            if problem is None and declared is not None and received != declared:
                problem = "cortado"
            if problem is None:
                temporary.replace(destination)
                saved = True
        finally:
            if not saved:
                temporary.unlink(missing_ok=True)
        if problem == "prazo":
            raise DownloadError(self._deadline_message(host))
        if problem is not None:
            raise DownloadError(f"Download de {host} {problem}.")
        return DownloadResult(
            path=destination,
            sha256=digest.hexdigest(),
            size_bytes=received,
            etag=etag,
            last_modified=last_modified,
        )


def _parse_length(value):
    if value is None:
        return None
    value = value.strip()
    if not (value.isascii() and value.isdigit()):
        return None
    # O `int()` recusa mais de 4300 dígitos (`ValueError`). Sem os zeros à esquerda, 20 dígitos já
    # passam de qualquer limite, então cortar ali mantém a recusa por tamanho. No Python 3.14.11 o
    # `int()` do `http.client` também levanta `ValueError` na abertura (até o limite de linha do
    # cabeçalho, ~64 KiB); `_WatchedResponse` (P-51) o converte em comprimento desconhecido e o
    # valor chega aqui como nas outras versões.
    return int(value.lstrip("0")[:20] or "0")
