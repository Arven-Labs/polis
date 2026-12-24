"""Leitura de uma linha do bruto do TSE (`consulta_cand`), sem banco.

Parsing de dado externo é código crítico: tudo que sai daqui já cabe nos campos dos modelos, para
que o banco nunca seja a primeira defesa (a mensagem de um erro de banco cita valores da linha,
onde há dado pessoal). Falha fechada (ADR 0005, decisão 6): coluna ausente, valor fora do formato
ou marcador num campo obrigatório recusam a linha. O erro cita só o NOME da coluna, nunca o valor,
e é levantado fora de qualquer `except`, para não encadear a exceção original.

Marcadores do TSE (`leiame.pdf`, medido na Sessão 39): `#NULO`/`#NE` (e `-1`/`-3`/`-4` nos
campos numéricos) e `NÃO DIVULGÁVEL` valem "ausente" nos campos opcionais.

Não tratado: caracteres de formatação Unicode (por exemplo inversão de direção); são questão da
camada de exibição. O fuso de `DT_GERACAO` e `HH_GERACAO` (Brasília) é suposição.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from apps.sources.zip_csv_sum import COUNT_COLUMN

from .models import Candidacy, CandidacyVotes, Election, Person

SOURCE_TIMEZONE = ZoneInfo("America/Sao_Paulo")
MARKERS = frozenset({"#NULO", "#NULO#", "#NE", "#NE#", "-1", "-3", "-4", "NÃO DIVULGÁVEL", ""})
COALITION_COMPOSITION_MAX = 2000
INT16, INT32 = 2**15 - 1, 2**31 - 1
# Teto da rota do perfil (`urls.py`, `[1-9][0-9]{0,11}`). Medido: 12 dígitos no ciclo 2026,
# 42.034 linhas (project/fontes/tse.md, Sessão 39); outros ciclos não medidos.
SQ_MAX = 10**12 - 1
# Faixa de ano de `DT_GERACAO` do bruto de votos: suposição (não medida na fonte), só para barrar
# data absurda (ex.: 01/01/0001) que a página mostraria como "gerado em".
GENERATED_YEAR_MIN, GENERATED_YEAR_MAX = 2000, 2100

_DIGITS = re.compile(r"[0-9]{1,18}")
_DATE = re.compile(r"([0-9]{2})/([0-9]{2})/([0-9]{4})")
_TIME = re.compile(r"([0-9]{2}):([0-9]{2}):([0-9]{2})")
_UF = re.compile(r"[A-Za-z]{2}")


class RowError(Exception):
    """Linha recusada. Guarda só o nome da coluna."""

    def __init__(self, column):
        super().__init__(f"coluna inválida: {column}")
        self.column = column


@dataclass(frozen=True)
class ParsedRow:
    election: dict
    person: dict
    candidacy: dict


def _limit(model, field):
    return model._meta.get_field(field).max_length


def _text(values, column):
    value = values.get(column)
    if type(value) is not str:
        raise RowError(column)
    value = value.strip()
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise RowError(column)
    return value


def _required_text(values, column, limit):
    value = _text(values, column)
    if value in MARKERS or len(value) > limit:
        raise RowError(column)
    return value


def _optional_text(values, column, limit):
    value = _text(values, column)
    if value in MARKERS:
        return ""
    if len(value) > limit:
        raise RowError(column)
    return value


def _integer(value, column, maximum, minimum=0):
    if not _DIGITS.fullmatch(value) or not minimum <= int(value) <= maximum:
        raise RowError(column)
    return int(value)


def _required_int(values, column, maximum, minimum=0):
    return _integer(_text(values, column), column, maximum, minimum)


def _optional_int(values, column, maximum):
    value = _text(values, column)
    return None if value in MARKERS else _integer(value, column, maximum)


def _date(values, column):
    match = _DATE.fullmatch(_text(values, column))
    parsed = None
    if match:
        day, month, year = (int(group) for group in match.groups())
        try:
            parsed = date(year, month, day)
        except ValueError:
            parsed = None
    if parsed is None:
        raise RowError(column)
    return parsed


def _optional_date(values, column):
    """Data opcional: marcador do TSE (comparado sem caixa) ou vazio vira `None`.

    Confere só o calendário: não limita o ano a uma faixa plausível (o TSE não foi medido para
    faixa de ano de nascimento).
    """
    value = _text(values, column)
    if not value or value.upper() in MARKERS:
        return None
    return _date(values, column)


def _optional_uf(values, column):
    """UF opcional: marcador do TSE (comparado sem caixa) ou vazio vira `""`.

    Confere só o formato `[A-Z]{2}`, não a lista das 27 UFs (o TSE usa `BR` em outras colunas;
    o domínio real de `SG_UF_NASCIMENTO` não foi conferido).
    """
    value = _text(values, column)
    if not value or value.upper() in MARKERS:
        return ""
    if not _UF.fullmatch(value):
        raise RowError(column)
    return value


def _generated_date(values, column):
    parsed = _date(values, column)
    if not GENERATED_YEAR_MIN <= parsed.year <= GENERATED_YEAR_MAX:
        raise RowError(column)
    return parsed


def _time(values, column):
    match = _TIME.fullmatch(_text(values, column))
    parsed = None
    if match:
        hour, minute, second = (int(group) for group in match.groups())
        try:
            parsed = time(hour, minute, second)
        except ValueError:
            parsed = None
    if parsed is None:
        raise RowError(column)
    return parsed


def parse_row(values):
    """Converte uma linha do bruto em campos de `Election`, `Person` e `Candidacy`."""
    year = _required_int(values, "ANO_ELEICAO", INT16)
    election = {
        "tse_code": _required_int(values, "CD_ELEICAO", INT32),
        "round": _required_int(values, "NR_TURNO", INT16),
        "year": year,
        "kind_code": _required_int(values, "CD_TIPO_ELEICAO", INT16),
        "kind_name": _required_text(values, "NM_TIPO_ELEICAO", _limit(Election, "kind_name")),
        "description": _required_text(values, "DS_ELEICAO", _limit(Election, "description")),
        "date": _date(values, "DT_ELEICAO"),
    }
    person = {
        "cycle_year": year,
        # Faixa 1..SQ_MAX: a rota do perfil (`urls.py`) só casa SQ nela; fora dela não teria página.
        "tse_candidate_id": _required_int(values, "SQ_CANDIDATO", SQ_MAX, minimum=1),
        "public_name": _required_text(values, "NM_URNA_CANDIDATO", _limit(Person, "public_name")),
        "social_name": _optional_text(values, "NM_SOCIAL_CANDIDATO", _limit(Person, "social_name")),
        "civil_name": _required_text(values, "NM_CANDIDATO", _limit(Person, "civil_name")),
        "birth_date": _optional_date(values, "DT_NASCIMENTO"),
        "birth_state": _optional_uf(values, "SG_UF_NASCIMENTO"),
    }
    generated_date = _date(values, "DT_GERACAO")
    generated_time = _time(values, "HH_GERACAO")
    candidacy = {
        "ballot_number": _required_int(values, "NR_CANDIDATO", INT32),
        "office_code": _required_int(values, "CD_CARGO", INT16),
        "office_name": _required_text(values, "DS_CARGO", _limit(Candidacy, "office_name")),
        "scope": _required_text(values, "TP_ABRANGENCIA", _limit(Candidacy, "scope")),
        "state": _required_text(values, "SG_UF", _limit(Candidacy, "state")),
        "electoral_unit_code": _required_text(
            values, "SG_UE", _limit(Candidacy, "electoral_unit_code")
        ),
        "electoral_unit_name": _required_text(
            values, "NM_UE", _limit(Candidacy, "electoral_unit_name")
        ),
        "party_number": _required_int(values, "NR_PARTIDO", INT16),
        "party_acronym": _required_text(values, "SG_PARTIDO", _limit(Candidacy, "party_acronym")),
        "party_name": _required_text(values, "NM_PARTIDO", _limit(Candidacy, "party_name")),
        "federation_acronym": _optional_text(
            values, "SG_FEDERACAO", _limit(Candidacy, "federation_acronym")
        ),
        "federation_name": _optional_text(
            values, "NM_FEDERACAO", _limit(Candidacy, "federation_name")
        ),
        "coalition_name": _optional_text(
            values, "NM_COLIGACAO", _limit(Candidacy, "coalition_name")
        ),
        "coalition_composition": _optional_text(
            values, "DS_COMPOSICAO_COLIGACAO", COALITION_COMPOSITION_MAX
        ),
        "status_code": _optional_int(values, "CD_SITUACAO_CANDIDATURA", INT16),
        "status_name": _optional_text(
            values, "DS_SITUACAO_CANDIDATURA", _limit(Candidacy, "status_name")
        ),
        "result_code": _optional_int(values, "CD_SIT_TOT_TURNO", INT16),
        "result_name": _optional_text(values, "DS_SIT_TOT_TURNO", _limit(Candidacy, "result_name")),
        "source_generated_at": datetime.combine(
            generated_date, generated_time, tzinfo=SOURCE_TIMEZONE
        ),
    }
    return ParsedRow(election=election, person=person, candidacy=candidacy)


# Mesmo teto do leitor de soma (`apps/sources/zip_csv_sum.py`): voto de até 12 dígitos.
VOTES_MAX = 10**12 - 1


@dataclass(frozen=True)
class ParsedVotes:
    election_code: int
    round: int
    candidate_id: int
    votes: dict


def parse_votes_row(values):
    """Converte uma linha do bruto de votos (já somada pelo leitor) em campos de `CandidacyVotes`.

    A chave é `CD_ELEICAO`, `NR_TURNO` e `SQ_CANDIDATO`, a mesma que liga a `Candidacy`. Votos
    válidos acima dos nominais recusam a linha (o banco também recusa, mas o erro dele cita
    valores).
    """
    nominal = _required_int(values, "QT_VOTOS_NOMINAIS", VOTES_MAX)
    valid = _required_int(values, "QT_VOTOS_NOMINAIS_VALIDOS", VOTES_MAX)
    if valid > nominal:
        raise RowError("QT_VOTOS_NOMINAIS_VALIDOS")
    return ParsedVotes(
        election_code=_required_int(values, "CD_ELEICAO", INT32),
        round=_required_int(values, "NR_TURNO", INT16, minimum=1),
        candidate_id=_required_int(values, "SQ_CANDIDATO", SQ_MAX, minimum=1),
        votes={
            "nominal_votes": nominal,
            "valid_votes": valid,
            "destination": _required_text(
                values, "NM_TIPO_DESTINACAO_VOTOS", _limit(CandidacyVotes, "destination")
            ),
            "rows_summed": _required_int(values, COUNT_COLUMN, INT32, minimum=1),
            "source_generated_at": datetime.combine(
                _generated_date(values, "DT_GERACAO"),
                _time(values, "HH_GERACAO"),
                tzinfo=SOURCE_TIMEZONE,
            ),
        },
    )
