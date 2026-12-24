"""Leitura de uma linha do bruto de `camara/deputados-identidade` (`deputados.csv`; ADR 0047).

Parsing de dado externo é código crítico: o que sai daqui já cabe nos campos internos de
`Deputy`, para que o banco nunca seja a primeira defesa. Falha fechada (ADR 0005, decisão 6):
campo obrigatório ausente ou fora do formato recusa a linha; o erro cita só o NOME da coluna do
bruto, nunca o valor, e é levantado fora de qualquer `except`, para não encadear a exceção
original.

Formatos medidos no arquivo público em 2026-12-24 (`project/fontes/camara.md`): 7.891 linhas; o
id está no fim da `uri` (não há coluna `id`); `nomeCivil` preenchido em todas (máximo 63
caracteres); `dataNascimento` em `aaaa-mm-dd` (7.007 preenchidas, menor ano 1753, maior 2001; 884
vazias); `ufNascimento` em duas letras maiúsculas (28 valores distintos, 1 fora das 27 UFs em 6
linhas; 965 vazias). Como no parser do TSE, o texto é aparado nas pontas antes do formato
(`_text`); o arquivo real medido não tem espaços nas pontas.
"""

import re
import unicodedata
from datetime import date

from .models import Deputy

INT32 = 2**31 - 1
URI_PREFIX = "https://dadosabertos.camara.leg.br/api/v2/deputados/"
_ID = re.compile(r"[0-9]{1,10}")
_DATE = re.compile(r"([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})")
_UF = re.compile(r"[A-Z]{2}")


class RowError(Exception):
    """Linha recusada. Guarda só o nome da coluna."""

    def __init__(self, column):
        super().__init__(f"coluna inválida: {column}")
        self.column = column


def camara_id_from_uri(value):
    """Inteiro positivo no fim da `uri` (prefixo exato, sem espaço), ou `None` se malformada."""
    if type(value) is not str or not value.startswith(URI_PREFIX):
        return None
    suffix = value[len(URI_PREFIX) :]
    if not _ID.fullmatch(suffix):
        return None
    camara_id = int(suffix)
    if not 0 < camara_id <= INT32:
        return None
    return camara_id


def _camara_id(values):
    """Inteiro positivo que cabe no int32, lido do fim da `uri` (prefixo exato, sem espaço)."""
    camara_id = camara_id_from_uri(values.get("uri"))
    if camara_id is None:
        raise RowError("uri")
    return camara_id


def _text(values, column, max_length, *, required):
    value = values.get(column)
    if value is None and not required:
        return ""
    if type(value) is not str:
        raise RowError(column)
    value = value.strip()
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise RowError(column)
    if (required and not value) or len(value) > max_length:
        raise RowError(column)
    return value


def _optional_date(values, column):
    """Data opcional no formato `aaaa-mm-dd`; vazio vira `None`.

    Confere só o calendário: não limita o ano a uma faixa plausível (o menor ano real medido é
    1753).
    """
    value = _text(values, column, 10, required=False)
    if not value:
        return None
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
    """UF opcional: vazio vira "". Confere `[A-Z]{2}`, não a lista das 27 UFs.

    O arquivo real tem 1 código de duas letras fora das 27 UFs em 6 linhas; restringir recusaria
    dado real.
    """
    value = _text(values, column, 2, required=False)
    if not value:
        return ""
    if not _UF.fullmatch(value):
        raise RowError(column)
    return value


def parse_row(values):
    """Devolve os campos de identidade de `Deputy` de uma linha do bruto, ou levanta `RowError`."""
    civil_max = Deputy._meta.get_field("civil_name").max_length
    return {
        "camara_id": _camara_id(values),
        "civil_name": _text(values, "nomeCivil", civil_max, required=True),
        "birth_date": _optional_date(values, "dataNascimento"),
        "birth_state": _optional_uf(values, "ufNascimento"),
    }
