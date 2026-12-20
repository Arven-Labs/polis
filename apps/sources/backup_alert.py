"""Aviso do backup parado (Etapa 0; ADR 0025, atualização da Sessão 270).

ESQUELETO: ainda não faz nada. A implementação vem depois da rodada vermelha dos testes.
"""

from datetime import timedelta

from .alerts import Result

STALE_AFTER = timedelta(hours=26)


def is_stale(path, now):
    return False


def send_pending(path, now, sender):
    return Result()
