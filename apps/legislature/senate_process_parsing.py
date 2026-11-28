"""Leitura de uma linha do bruto de `senado/processos`, sem banco (ADR 0036).

Mesmas regras de `senate_voting_parsing` (dado externo, falha fechada, erro só com o NOME da
coluna; o bruto guarda tudo como TEXTO, e coluna opcional ausente chega como ""). Diferenças que
vêm dos dados medidos em 2026-11-28:
- `ementa` tem quebra de linha, CR e TAB (388, 313 e 5 processos): cada um vira um espaço, como na
  Câmara (ADR 0033, decisão 7); qualquer outro caractere de controle recusa a linha; o teto é
  20.000 caracteres (o maior medido foi 5.104);
- `situacaoAtual`, `dataSituacaoAtual`, `urlDocumento` e `dataUltimaAtualizacao` faltam em parte
  dos processos: vazios viram "" ou `None`;
- `dataUltimaAtualizacao` é `aaaa-mm-ddThh:mm:ss` com fração de 0 a 6 dígitos e SEM fuso: grava-se
  como horário de Brasília, **não verificado** (como o ADR 0034, decisão 7);
- `urlDocumento` só aceita `http://` ou `https://` sem espaço (a página futura vai ligá-la).
"""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from .camara_proposition_parsing import _BREAK_OR_TAB
from .models import SenateProcess
from .parsing import RowError, _int, _text
from .senate_voting_parsing import _date

BRASILIA = ZoneInfo("America/Sao_Paulo")
_SUMMARY_MAX = 20_000
_URL = re.compile(r"https?://\S+")
_DATETIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?")


def _summary(values):
    value = values.get("ementa")
    if type(value) is str:
        value = _BREAK_OR_TAB.sub(" ", value)
    return _text({"ementa": value}, "ementa", _SUMMARY_MAX, required=False)


def _optional_date(values, column):
    return None if values.get(column) == "" else _date(values, column)


def _updated_at(values):
    value = values.get("dataUltimaAtualizacao")
    if value == "":
        return None
    if type(value) is not str or not _DATETIME.fullmatch(value):
        raise RowError("dataUltimaAtualizacao")
    try:
        return datetime.fromisoformat(value).replace(tzinfo=BRASILIA)
    except ValueError:
        raise RowError("dataUltimaAtualizacao") from None


def _url(values, max_length):
    value = _text(values, "urlDocumento", max_length, required=False)
    if value and not _URL.fullmatch(value):
        raise RowError("urlDocumento")
    return value


def parse_row(values):
    """Devolve os campos de `SenateProcess` de uma linha do bruto, ou levanta `RowError`."""
    field = SenateProcess._meta.get_field
    return {
        "process_id": _int(values, "codigoMateria"),
        "matter_id": _int(values, "codigoMateria"),
        "identification": _text(
            values, "identificacao", field("identification").max_length, required=True
        ),
        "summary": _summary(values),
        "document_type": _text(
            values, "tipoDocumento", field("document_type").max_length, required=True
        ),
        "presented_on": _date(values, "dataApresentacao"),
        "situation": _text(values, "situacaoAtual", field("situation").max_length, required=False),
        "situation_on": _optional_date(values, "dataSituacaoAtual"),
        "updated_at_source": _updated_at(values),
        "document_url": _url(values, field("document_url").max_length),
    }
