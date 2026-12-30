"""Ping de saída para o serviço externo que avisa quando o agendador para (P-29, ADR 0043).

Um GET numa URL secreta, uma vez por volta do `collect_due`. O serviço avisa pela AUSÊNCIA do
sinal; por isso o ping vem depois do trabalho e não passa pelo `ALERT_WEBHOOK_URL`, que morre
junto com o agendador. Mesmas travas do webhook (`webhook.py`):
- só os esquemas permitidos (https por padrão);
- redirecionamento (3xx) recusado e sem proxy do ambiente (o opener é o mesmo);
- tempo limite curto;
- resposta com `Content-Length` de mais de 4300 dígitos (até o limite de linha do `http.client`,
  ~64 KiB) no Python 3.14.11 preserva o status (o opener usa `_WatchedResponse`, P-57).

Segurança dos erros: a URL é o segredo (quem a tem mantém o aviso verde com o servidor caído), então
nenhuma mensagem de `HeartbeatError` a cita: os textos são fixos (`URL inválida`, `falha de rede`,
`o serviço respondeu N`) e são levantados fora de qualquer `except`, sem `__context__`: isso impede
o vazamento de tudo que acontece DENTRO do `try` (`InvalidURL` e afins, sondado). O formato também
é conferido ANTES de conectar, e esse pré-check TAMBÉM protege: o `urllib.request.Request(...)` fica
fora do `try` e, numa URL sem esquema (`hc-ping.com/<uuid>`, o dono esqueceu o `https://`), levanta
`ValueError("unknown url type: '<url inteira>'")`; sem o pré-check a exceção escaparia citando a
URL (sondado na revisão). Ele ainda dá o texto certo (`URL inválida`, e não `falha de rede`) e
evita mandar ao DNS um trecho da URL com `@` ou `\\` no host (erro de digitação). Não evita tudo:
outros símbolos no host e um `.` no lugar da `/` (`hc-ping.com.<uuid>`) passam e iriam ao
resolvedor.

Limite: `timeout` vale POR OPERAÇÃO do socket, não para o ping inteiro. DNS (sem prazo), vários
endereços, handshake e leitura se somam, e um servidor que manda a resposta aos poucos nunca o
estoura (medido: 1 byte a cada 0,4 s, com `timeout` de 1 s, levou 14,8 s e terminou em sucesso;
ver `http_client.py`). O ping é sequencial dentro do `collect_due`, então um serviço lento atrasa a
volta seguinte; um ping travado deixa de chegar e o serviço externo avisa. O padrão (5 s) mantém o
caso comum abaixo da espera de 8 s do `trap` do `agendador.sh`. Decisão do dono (2026-12-20): só
documentar este limite, sem prazo total.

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
    if not isinstance(url, str) or not url or not url.isascii():
        return False  # host Unicode: use a forma punycode (`xn--`)
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # noqa: B018  # levanta ValueError com porta não numérica ou fora da faixa
    except ValueError:
        return False
    if any(c in parts.netloc for c in "@\\%"):
        return False  # usuário e senha, barra invertida e %xx no host: erro de digitação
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
