"""Coleta dos informes legislativos dos processos do Senado (`/processo/{id}.json`, ADR 0037).

O universo são os processos que as votações citam: os ids saem do BRUTO da última carga
bem-sucedida de `senado/votacoes` (`json_senado_processos.voting_process_ids`, sem importar
`apps.legislature`). Cada processo é UMA requisição `GET <url>/<id>.json`, em série (o
`PoliteClient` faz a pausa de 3 s, ADR 0008). O detalhe é um objeto com `autuacoes` (lista de 1) e,
dentro da autuação, `informesLegislativos`. Aqui cada informe vira uma linha PLANA só com texto, e
o arquivo `{"dados": [...]}` sai ordenado por (processo, id) como números; o resto do pipeline é
o do Senado (`JsonListReader`: leitura por nome, só a allowlist, tolerância zero, ADR 0005). O
mesmo conteúdo dá o mesmo SHA-256.

A linha tem `processo`, `id`, `data`, `ente_sigla` e, SE a fonte as tem, `colegiado_sigla` e
`situacao_sigla`: a chave ausente é omitida, nunca `""` nem `null` (as duas são colunas opcionais do
leitor, `JsonListReader`: a falta em TODOS os itens recusa a carga). Ficam de fora, de propósito,
`descricao`, `documentosAssociados` e `idSituacaoIniciada`, e os nomes dos objetos `colegiado` e
`enteAdministrativo` (ADR 0037, decisão 6). Chave nova de informe, fora das conhecidas, entra só
pelo NOME, como a coluna `?<nome>` com valor vazio: o leitor a registra em `dropped_columns` (o
alerta de coluna nova do ADR 0005) e nunca a grava. O valor nunca vai ao arquivo.

Falha fechada: ids que não são inteiros até o INT32, lista vazia ou mais de `MAX_PROCESSES`
(recusados ANTES de qualquer requisição), corpo que não é objeto JSON válido (constante
`NaN`/`Infinity`, chave repetida), `id` do corpo diferente do pedido, `autuacoes` que não tem
exatamente 1, `informesLegislativos` presente e que não é lista, informe ou objeto de sigla fora do
formato, `id` repetido com campo projetado diferente na mesma resposta, informes demais (contados
brutos) e carga de dezenas de processos sem nenhum informe recusam a carga (`JsonListError`), em vez
de gravar um recorte silenciosamente menor. `informesLegislativos` AUSENTE ou `[]` vale zero linhas
(requerimento sem informes, medido em 2026-11-29). Erro de download (inclusive o 404 de um processo)
e bloqueio passam sem mudança: o `ingest` já os mapeia (`ingestion._execute`: `DownloadError` vira
`download`, `BlockedError` pausa a fonte). As mensagens de erro nunca citam valores, nem ids.
"""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from .http_client import DownloadResult
from .json_list import DuplicateItemError, InvalidJsonError, _refuse_constant
from .json_senado_processos import MAX_ID

MAX_BYTES = 5 * 1024 * 1024
MAX_PROCESSES = 300
MAX_STEPS_PER_PROCESS = 2_000
MIN_PROCESSES_FOR_EMPTY_REFUSAL = 10
MAX_ITEMS = 50_000
# Sigla de até 40 caracteres (o maior medido tem 16); a data tem 19.
MAX_VALUE_CHARS = 64
MAX_ACRONYM_CHARS = 40
COLUMNS = ("processo", "id", "data", "colegiado_sigla", "ente_sigla", "situacao_sigla")
OPTIONAL_COLUMNS = ("colegiado_sigla", "situacao_sigla")

# O que a coleta lê do informe e o que ela descarta de propósito (ADR 0037, decisão 6): o resto é
# chave nova e vira alerta.
READ_KEYS = frozenset({"id", "data", "colegiado", "enteAdministrativo", "siglaSituacaoIniciada"})
IGNORED_KEYS = frozenset({"descricao", "documentosAssociados", "idSituacaoIniciada"})

_DATE_TIME = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2}) ([0-9]{2}):([0-9]{2}):([0-9]{2})")
_NEW_KEY = re.compile(r"[A-Za-z0-9_]{1,40}")
# Além das letras (`str.isalpha`, inclusive as acentuadas), só estes: dígitos ASCII, `_`, `-`, `(`
# e `)`. Espaço, controle, NUL, surrogate, dígito de outro alfabeto e separador Unicode ficam fora.
_ACRONYM_SYMBOLS = frozenset("0123456789_-()")


def _acronym(value):
    """A sigla institucional (ADR 0037, decisão 6), ou `InvalidJsonError` (sem citar o valor)."""
    valid = (
        isinstance(value, str)
        and 1 <= len(value) <= MAX_ACRONYM_CHARS
        and all(char.isalpha() or char in _ACRONYM_SYMBOLS for char in value)
    )
    if not valid:
        raise InvalidJsonError("sigla fora do formato")
    return value


def _date_time(value):
    """`aaaa-mm-dd hh:mm:ss` (sem fuso) e um instante que existe."""
    match = _DATE_TIME.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise InvalidJsonError("data fora do formato")
    try:
        datetime(*(int(part) for part in match.groups()))
    except ValueError:
        raise InvalidJsonError("data inexistente") from None
    return value


def _step_id(value):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value <= MAX_ID:
        raise InvalidJsonError("informe sem identificador inteiro válido")
    return value


def _object(value):
    if not isinstance(value, dict):
        raise InvalidJsonError("esperava um objeto")
    return value


def _no_repeated_key(pairs):
    names = [name for name, _ in pairs]
    if len(set(names)) != len(names):
        raise DuplicateItemError("chave repetida no objeto")
    return dict(pairs)


def _load_object(path):
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise InvalidJsonError("arquivo grande demais")
    try:
        body = json.loads(
            path.read_bytes(), parse_constant=_refuse_constant, object_pairs_hook=_no_repeated_key
        )
    except ValueError, RecursionError:
        raise InvalidJsonError("JSON inválido") from None
    return _object(body)


def _project(step):
    """Os campos de um informe que a coleta grava, e os NOMES das chaves novas dele."""
    projected = {"id": str(_step_id(step.get("id"))), "data": _date_time(step.get("data"))}
    if "colegiado" in step:
        collegiate = _object(step["colegiado"])
        if "sigla" in collegiate:
            projected["colegiado_sigla"] = _acronym(collegiate["sigla"])
    entity = _object(step.get("enteAdministrativo"))
    if "sigla" not in entity:
        raise InvalidJsonError("informe sem a sigla do ente")
    projected["ente_sigla"] = _acronym(entity["sigla"])
    if "siglaSituacaoIniciada" in step:
        projected["situacao_sigla"] = _acronym(step["siglaSituacaoIniciada"])
    new_keys = [key for key in step if key not in READ_KEYS and key not in IGNORED_KEYS]
    if not all(_NEW_KEY.fullmatch(key) for key in new_keys):
        raise InvalidJsonError("chave nova de informe com nome fora do formato")
    return projected, new_keys


def _process_rows(body, process_id):
    """As linhas planas dos informes do detalhe `body` do processo `process_id`."""
    body_id = body.get("id")
    if type(body_id) is not int or body_id != process_id:
        raise InvalidJsonError("o detalhe não é do processo pedido")
    autuacoes = body.get("autuacoes")
    if not isinstance(autuacoes, list) or len(autuacoes) != 1:
        raise InvalidJsonError("esperava exatamente 1 autuação")
    steps = _object(autuacoes[0]).get("informesLegislativos", [])
    if not isinstance(steps, list):
        raise InvalidJsonError("os informes não são uma lista")
    if len(steps) > MAX_STEPS_PER_PROCESS:
        raise InvalidJsonError("informes demais num processo")
    seen = {}
    new_keys = {}
    for step in steps:
        projected, found = _project(_object(step))
        if seen.setdefault(projected["id"], projected) != projected:
            raise DuplicateItemError("informe repetido com campos diferentes")
        new_keys.setdefault(projected["id"], set()).update(found)
    return [
        {"processo": str(process_id), **projected, **{f"?{key}": "" for key in new_keys[step_id]}}
        for step_id, projected in seen.items()
    ]


def _validated_ids(ids):
    ids = list(ids)
    if not all(type(i) is int and 0 < i <= MAX_ID for i in ids):
        raise InvalidJsonError("id de processo inválido")
    wanted = sorted(set(ids))
    if not wanted:
        raise InvalidJsonError("sem ids para pedir")
    if len(wanted) > MAX_PROCESSES:
        raise InvalidJsonError("processos demais")
    return wanted


def fetch_senate_steps(client, url, destination, ids):
    """Baixa o detalhe de cada processo de `ids` e grava em `destination` as linhas dos informes."""
    wanted = _validated_ids(ids)
    destination = Path(destination)
    raw_file = destination.with_name(destination.name + ".bruto")
    rows = []
    for process_id in wanted:
        client.download(f"{url}/{process_id}.json", raw_file, max_bytes=MAX_BYTES)
        try:
            body = _load_object(raw_file)
        finally:
            raw_file.unlink(missing_ok=True)
        rows.extend(_process_rows(body, process_id))
    if len(wanted) >= MIN_PROCESSES_FOR_EMPTY_REFUSAL and not rows:
        # A fonte pode ter renomeado a chave: sem isto a carga fecharia `succeeded` com 0 linhas.
        raise InvalidJsonError(f"{len(wanted)} processos e nenhum informe")
    rows.sort(key=lambda row: (int(row["processo"]), int(row["id"])))
    # Todo texto gravado passou por `_acronym`, `_date_time` ou `_NEW_KEY`: nenhum surrogate chega
    # aqui, então o `encode` não falha.
    data = json.dumps(
        {"dados": rows}, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    destination.write_bytes(data)
    return DownloadResult(
        path=destination,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        etag="",
        last_modified="",
    )
