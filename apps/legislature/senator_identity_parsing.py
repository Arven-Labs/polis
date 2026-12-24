"""Leitura de uma linha do bruto de `senado/senadores-identidade` (ADR 0047, fatia 1c).

Parsing de dado externo é código crítico: o que sai daqui já cabe nos campos internos de
`Senator`, para que o banco nunca seja a primeira defesa. Falha fechada (ADR 0005, decisão 6):
campo obrigatório ausente ou fora do formato recusa a linha; o erro cita só o NOME da coluna do
bruto, nunca o valor, e é levantado fora de qualquer `except`, para não encadear a exceção
original.

Formatos medidos na API pública em 2026-12-24 (`project/fontes/senado.md`): 81/81 com
`NomeCompletoParlamentar` (13 a 39 caracteres), 81/81 com `DataNascimento` em `aaaa-mm-dd` (anos
1943 a 1984) e 73/81 com `UfNaturalidade` em duas letras maiúsculas (25 valores distintos, 8
ausentes). Como no parser do TSE, o texto é aparado nas pontas antes do formato; o bruto real
medido não tem espaços nas pontas.
"""

import re
from datetime import date

from .models import Senator
from .parsing import INT32, RowError, _text

_CODE = re.compile(r"[0-9]{1,10}")
_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_UF = re.compile(r"[A-Z]{2}")


def _code(values, column):
    """Inteiro positivo que cabe no int32, lido do texto do bruto (sem sinal, ponto ou espaço)."""
    value = values.get(column)
    if type(value) is not str or not _CODE.fullmatch(value):
        raise RowError(column)
    code = int(value)
    if not 0 < code <= INT32 or str(code) != value:
        raise RowError(column)
    return code


def _required_date(values, column):
    """Data no formato `aaaa-mm-dd`; confere só o calendário, sem faixa de ano."""
    value = _text(values, column, 10, required=True)
    found = _DATE.fullmatch(value)
    if found is None:
        raise RowError(column)
    year, month, day = (int(part) for part in found.groups())
    try:
        parsed = date(year, month, day)
    except ValueError:
        parsed = None
    if parsed is None:
        raise RowError(column)
    return parsed


def _optional_uf(values, column):
    """UF opcional: vazio vira "". Confere `[A-Z]{2}`, não a lista das 27 UFs."""
    value = _text(values, column, 2, required=False)
    if not value:
        return ""
    if not _UF.fullmatch(value.upper()):
        raise RowError(column)
    return value


def parse_row(values):
    """Devolve os campos de identidade de `Senator` de uma linha do bruto, ou `RowError`."""
    civil_max = Senator._meta.get_field("civil_name").max_length
    return {
        "senate_id": _code(values, "CodigoParlamentar"),
        "civil_name": _text(values, "NomeCompletoParlamentar", civil_max, required=True),
        "birth_date": _required_date(values, "DataNascimento"),
        "birth_state": _optional_uf(values, "UfNaturalidade"),
    }
