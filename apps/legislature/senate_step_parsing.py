"""Leitura de uma linha do bruto de `senado/informes`, sem banco (ADR 0037).

Mesmas regras de `senate_process_parsing` (dado externo, falha fechada, erro só com o NOME da
coluna; o bruto guarda tudo como TEXTO, e coluna opcional ausente chega como ""). O contrato da
linha é: `processo`, `id`, `data`, `ente_sigla` obrigatórias; `colegiado_sigla` e `situacao_sigla`
opcionais; colunas extras (como `?<nome>`, o alerta de coluna nova que vive no leitor) são
ignoradas. Diferenças em relação aos processos:
- `data` é `aaaa-mm-dd hh:mm:ss`, com ESPAÇO e sem fuso (medido em 2026-11-29): grava-se como
  horário de Brasília, **não verificado** (como o ADR 0034, decisão 7). O `_DATE_TIME` da Câmara
  exige `T` e recusaria todas as linhas;
- as siglas são hipótese de dado institucional (ADR 0037, decisão 6): só letras Unicode,
  dígitos ASCII, `_`, `-`, `(` e `)`, de 1 a 40 caracteres, sem aparar espaço (espaço recusa).
"""

import re
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

from .models import SenateProcessStep
from .parsing import RowError, _int

BRASILIA = ZoneInfo("America/Sao_Paulo")
_DATE_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}")
_ACRONYM_SYMBOLS = frozenset("_-()")
_ASCII_DIGITS = frozenset("0123456789")


def _occurred_at(values):
    value = values.get("data")
    if type(value) is not str or not _DATE_TIME.fullmatch(value):
        raise RowError("data")
    try:
        return datetime.fromisoformat(value).replace(tzinfo=BRASILIA)
    except ValueError:
        raise RowError("data") from None


def _acronym(values, column, max_length, *, required):
    value = values.get(column, "")
    if type(value) is not str:
        raise RowError(column)
    if not value:
        if required:
            raise RowError(column)
        return ""
    if len(value) > max_length:
        raise RowError(column)
    for char in value:
        if char in _ACRONYM_SYMBOLS or char in _ASCII_DIGITS:
            continue
        if not unicodedata.category(char).startswith("L"):
            raise RowError(column)
    return value


def parse_row(values):
    """Devolve os campos de `SenateProcessStep` de uma linha do bruto, ou levanta `RowError`."""
    field = SenateProcessStep._meta.get_field
    return {
        "process_id": _int(values, "processo"),
        "step_id": _int(values, "id"),
        "occurred_at": _occurred_at(values),
        "collegiate_acronym": _acronym(
            values, "colegiado_sigla", field("collegiate_acronym").max_length, required=False
        ),
        "entity_acronym": _acronym(
            values, "ente_sigla", field("entity_acronym").max_length, required=True
        ),
        "situation_acronym": _acronym(
            values, "situacao_sigla", field("situation_acronym").max_length, required=False
        ),
    }
