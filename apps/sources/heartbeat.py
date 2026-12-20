"""Ping de saída para o serviço externo que avisa quando o agendador para (P-29, ADR 0043).

Um GET numa URL secreta, uma vez por volta do `collect_due`. O serviço avisa pela AUSÊNCIA do
sinal; por isso o ping vem depois do trabalho e não passa pelo `ALERT_WEBHOOK_URL`, que morre
junto com o agendador. Mesmas travas do webhook (`webhook.py`):
- só os esquemas permitidos (https por padrão);
- redirecionamento (3xx) recusado e sem proxy do ambiente (o opener é o mesmo);
- tempo limite curto.

Segurança dos erros: a URL é o segredo (quem a tem mantém o aviso verde com o servidor caído), então
nenhuma mensagem de `HeartbeatError` a cita: os textos são fixos (`URL inválida`, `falha de rede`,
`o serviço respondeu N`) e são levantados fora de qualquer `except`, sem `__context__`. O formato é
conferido ANTES de conectar: porta não numérica, espaço e caractere de controle fariam o
`http.client` levantar `InvalidURL` com a URL dentro da mensagem.

Limite: `timeout` vale POR OPERAÇÃO do socket, não para o ping inteiro; a resolução de DNS não tem
prazo e uma conexão com vários endereços pode passar dele (ver `http_client.py`). Por isso o padrão
(5 s) é menor que a espera de 8 s do `trap` do `agendador.sh`.

O módulo não importa Django nem toca no banco.
"""

import http.client
import urllib.request
from urllib.error import HTTPError
from urllib.parse import urlsplit

from .http_client import USER_AGENT
from .webhook import build_opener

DEFAULT_TIMEOUT = 5.0


class HeartbeatError(Exception):
    """O ping falhou. A mensagem nunca cita a URL."""


def is_valid_url(url, *, allowed_schemes=("https",)):
    """Confere o formato inteiro da URL, sem conectar e sem nunca levantar nem citar o valor."""
    if not isinstance(url, str) or not url:
        return False
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # noqa: B018  # levanta ValueError com porta não numérica ou fora da faixa
    except ValueError:
        return False
    return parts.scheme in allowed_schemes and bool(host)


def ping(url, *, allowed_schemes=("https",), timeout=DEFAULT_TIMEOUT):
    """Faz GET em `url`. Devolve `None` em 2xx; senão levanta `HeartbeatError`."""
    if not is_valid_url(url, allowed_schemes=allowed_schemes):
        raise HeartbeatError("URL inválida")

    request = urllib.request.Request(  # noqa: S310
        url, method="GET", headers={"User-Agent": USER_AGENT}
    )
    status = None
    network_failed = False
    try:
        with build_opener().open(request, timeout=timeout) as response:
            status = response.status
    except HTTPError as error:
        status = error.code
        error.close()
    except OSError, http.client.HTTPException, ValueError:
        network_failed = True

    if network_failed:
        raise HeartbeatError("falha de rede")
    if status is None or not 200 <= status < 300:
        raise HeartbeatError(f"o serviço respondeu {status}")
