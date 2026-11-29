"""Leitura de uma linha do bruto de `senado/informes`, sem banco (ADR 0037).

Mesmas regras de `senate_process_parsing` (dado externo, falha fechada, erro só com o NOME da
coluna; o bruto guarda tudo como TEXTO). A coleta (T1) OMITE a chave opcional ausente e o leitor a
converte em "" (`apps/sources/json_list.py`, `rows` e `_text`), então coluna opcional ausente chega
aqui como "". O contrato da linha é: `processo`, `id`, `data`, `ente_sigla` obrigatórias;
`colegiado_sigla` e `situacao_sigla` opcionais; colunas extras (como `?<nome>`) são ignoradas: o
`?<nome>` é contrato com a coleta (T1), e o leitor só registra a coluna fora da allowlist em
`ignored_columns`. Diferenças em relação aos processos:
- `data` é `aaaa-mm-dd hh:mm:ss`, com ESPAÇO e sem fuso (medido em 2026-11-29): grava-se como
  horário de Brasília (`America/Sao_Paulo`), **não verificado** (como o ADR 0034, decisão 7).
  Informes vão até 2009 e o horário de verão existiu até 2019 (ADR 0037, decisão 12): um horário
  da hora repetida (fim do verão) ou da hora que não existiu (início) é lido com `fold=0`, sem
  verificar se a fonte quis a primeira ou a segunda ocorrência. O `_DATE_TIME` da Câmara exige
  `T` e recusaria todas as linhas. O ano tem faixa de sanidade, de 1988 a 2100 inclusive (recusa
  fora): `9999-12-31 23:59:59` passa no regex e, em Brasília, estoura `OverflowError` no
  `astimezone(UTC)` a partir das 21:00. A faixa é decisão do coordenador, e a coleta (T1) aplica
  a mesma;
- as siglas são hipótese de dado institucional (ADR 0037, decisão 6), na leitura mais restritiva:
  o texto é normalizado para NFC ANTES de validar (e é o valor normalizado que se grava); só
  letras do alfabeto LATINO (inclusive acentuadas), dígitos ASCII, `_`, `-`, `(` e `)`, com ao
  menos uma letra (só dígitos, como um CPF ou CNPJ, recusa), de 1 a 40 caracteres contados depois
  da normalização, sem aparar espaço (espaço recusa).
"""

import re
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

from .models import SenateProcessStep
from .parsing import RowError, _int

BRASILIA = ZoneInfo("America/Sao_Paulo")
_DATE_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}")
_FIRST_YEAR = 1988
_LAST_YEAR = 2100
_ACRONYM_SYMBOLS = frozenset("_-()")
_ASCII_DIGITS = frozenset("0123456789")


def _occurred_at(values):
    value = values.get("data")
    if type(value) is not str or not _DATE_TIME.fullmatch(value):
        raise RowError("data")
    # `fromisoformat` (Python 3.14) lê "24:00:00" como a meia-noite do dia seguinte; a coleta a
    # recusa (decisão do dono, 2026-11-29), e as duas cópias da regra têm de concordar.
    if int(value[10:12]) > 23:
        raise RowError("data")
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        raise RowError("data") from None
    if not _FIRST_YEAR <= moment.year <= _LAST_YEAR:
        raise RowError("data")
    return moment.replace(tzinfo=BRASILIA)


def _is_latin_letter(char):
    return unicodedata.category(char).startswith("L") and unicodedata.name(char, "").startswith(
        "LATIN"
    )


def _acronym(values, column, max_length, *, required):
    value = values.get(column, "")
    if type(value) is not str:
        raise RowError(column)
    value = unicodedata.normalize("NFC", value)
    if not value:
        if required:
            raise RowError(column)
        return ""
    if len(value) > max_length:
        raise RowError(column)
    has_letter = False
    for char in value:
        if char in _ACRONYM_SYMBOLS or char in _ASCII_DIGITS:
            continue
        if not _is_latin_letter(char):
            raise RowError(column)
        has_letter = True
    if not has_letter:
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
