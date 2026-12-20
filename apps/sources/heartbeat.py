"""Ping de saída para o serviço externo que avisa quando o agendador para (P-29, ADR 0043).

ESQUELETO (Sessão 271): compila e não faz nada, para a rodada vermelha dos testes falhar por
asserção. A implementação vem no commit seguinte.
"""

DEFAULT_TIMEOUT = 10.0


class HeartbeatError(Exception):
    """O ping falhou. A mensagem nunca cita a URL."""


def is_valid_url(url, *, allowed_schemes=("https",)):
    return True


def ping(url, *, allowed_schemes=("https",), timeout=DEFAULT_TIMEOUT):
    return None
