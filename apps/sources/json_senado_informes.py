"""Coleta dos informes legislativos dos processos do Senado (`/processo/{id}.json`, ADR 0037).

O universo são os processos que as votações citam: quem chama (`ingestion._execute`) passa os ids
de `json_senado_processos.voting_process_ids`, tirados do BRUTO da última carga bem-sucedida de
`senado/votacoes`; este módulo não importa `apps.legislature`. Cada processo é UMA requisição
`GET <url>/<id>.json`, em série (o `PoliteClient` faz a pausa de 3 s, ADR 0008). A `url` do
conjunto é a BASE, sem query, fragmento nem `/` final: o id entra depois dela, no caminho, e a URL
nunca é um template (recusa antes de qualquer requisição). O detalhe é um objeto com `autuacoes`
(lista de 1) e, dentro da autuação, `informesLegislativos`. Aqui cada informe vira uma linha PLANA
só com texto, e o arquivo `{"dados": [...]}` sai ordenado por (processo, id) como números; o resto
do pipeline é o do Senado (`JsonListReader`: leitura por nome, só a allowlist, tolerância zero,
ADR 0005). O mesmo conteúdo dá o mesmo SHA-256.

A linha tem `processo`, `id`, `data`, `ente_sigla` e, SE a fonte as tem, `colegiado_sigla` e
`situacao_sigla`: a chave ausente é omitida, nunca `""` nem `null` (as duas são colunas opcionais do
leitor, `JsonListReader`: a falta em TODOS os itens recusa a carga). Ficam de fora, de propósito,
`descricao`, `documentosAssociados` e `idSituacaoIniciada`, e os nomes dos objetos `colegiado` e
`enteAdministrativo` (ADR 0037, decisão 6). Chave nova de informe, fora das conhecidas, entra só
pelo NOME, como a coluna `?<nome>` com valor vazio: o leitor a registra em `dropped_columns` (o
alerta de coluna nova do ADR 0005) e nunca a grava. Nome fora de `[A-Za-z0-9_]{1,40}` é IGNORADO
(decisão do dono, 2026-11-29): vira a coluna fixa `?_nome_invalido`, uma vez, e nem o nome nem o
valor vão ao arquivo. Até 8 chaves novas por informe BRUTO (a linha final junta as chaves das
cópias do mesmo `id`, então pode ter mais de 8 colunas `?`) e 32 colunas novas na carga.

MEDIDO em 2026-11-29 (1.594 informes de 70 processos, só contagens): `colegiado` é objeto em 1.594;
nos 183 cujo `colegiado` não tem sigla, a chave `sigla` está AUSENTE (nenhum `null`; as 1.411
siglas presentes são todas texto); `enteAdministrativo` é objeto com `sigla` texto em 1.594 de
1.594; `siglaSituacaoIniciada` ausente em 754 e texto em 840, NUNCA `null`; 0 chaves JSON repetidas
nos 70 detalhes; chaves do informe: id, data, colegiado, enteAdministrativo, descricao,
idSituacaoIniciada, siglaSituacaoIniciada, documentosAssociados. Nenhum dos 70 tem zero informes.
Por isso as regras são estritas: ente obrigatório e `null` em qualquer sigla recusa.

Falha fechada: ids que não são inteiros até o INT32, lista vazia ou mais de `MAX_PROCESSES`
(recusados ANTES de qualquer requisição), corpo que não é objeto JSON válido (constante
`NaN`/`Infinity`, chave repetida, arquivo acima de `MAX_BYTES`), `id` do corpo diferente do pedido,
`autuacoes` que não tem exatamente 1, `informesLegislativos` presente e que não é lista, informe ou
objeto de sigla fora do formato, data fora de 1988 a 2100, `id` repetido com campo projetado
diferente na mesma resposta, informes demais por processo (contados brutos) ou linhas demais na
carga (`MAX_ITEMS`, o teto real da coleta) e "nenhum informe" (ADR 0037, decisão 9, duas
cláusulas: NENHUM processo com a chave `informesLegislativos`, porque a fonte pode tê-la renomeado;
ou zero informes na carga com `MIN_PROCESSES_FOR_EMPTY_REFUSAL` processos ou mais, a leitura de
"dezenas") recusam a carga (`JsonListError`), em vez de gravar um recorte silenciosamente menor.
`informesLegislativos` AUSENTE ou `[]` vale zero linhas (requerimento sem informes, medido em
2026-11-29), desde que a carga não caia numa das duas cláusulas. Erro de download (inclusive o 404
de um processo) e bloqueio passam sem mudança: o `ingest` já os mapeia (`ingestion._execute`:
`DownloadError` vira `download`; `BlockedError` vira `blocked` e `ingest` pausa a fonte). As
mensagens de erro nunca citam valores, nem ids: só contagens.
"""

import hashlib
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from .http_client import DownloadResult
from .json_list import DuplicateItemError, InvalidJsonError, _refuse_constant
from .json_senado_processos import MAX_ID

MAX_BYTES = 5 * 1024 * 1024
MAX_PROCESSES = 300
MAX_STEPS_PER_PROCESS = 2_000
# Teto REAL de linhas da carga (e o que o ingest passa ao leitor): 300 x 2.000 informes distintos
# (cópias exatas viram uma linha) não cabe.
MAX_ITEMS = 50_000
# ADR 0037, decisão 9, 2ª cláusula: zero informes com "dezenas" de processos recusa (lido como 10).
MIN_PROCESSES_FOR_EMPTY_REFUSAL = 10
# A sigla (até 40) e a data (19) são limitadas antes: o teto do leitor nunca é atingido.
MAX_VALUE_CHARS = 64
# ADR 0037, decisão 6, e o modelo do T2: 40 depois do NFC (o maior medido tem 16).
MAX_ACRONYM_CHARS = 40
MAX_NEW_KEYS_PER_STEP = 8
MAX_NEW_KEYS_PER_LOAD = 32
FIRST_YEAR = 1988
LAST_YEAR = 2100
OPTIONAL_COLUMNS = ("colegiado_sigla", "situacao_sigla")
INVALID_NAME_COLUMN = "?_nome_invalido"
STEPS_KEY = "informesLegislativos"

# O que a coleta lê do informe e o que ela descarta de propósito (ADR 0037, decisão 6): o resto é
# chave nova e vira alerta.
READ_KEYS = frozenset({"id", "data", "colegiado", "enteAdministrativo", "siglaSituacaoIniciada"})
IGNORED_KEYS = frozenset({"descricao", "documentosAssociados", "idSituacaoIniciada"})

_DATE_TIME = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2}) ([0-9]{2}):([0-9]{2}):([0-9]{2})")
_NEW_KEY = re.compile(r"[A-Za-z0-9_]{1,40}")
_ACRONYM_SYMBOLS = frozenset("_-()")
_ASCII_DIGITS = frozenset("0123456789")


def _is_latin_letter(char):
    return unicodedata.category(char).startswith("L") and unicodedata.name(char, "").startswith(
        "LATIN"
    )


def _acronym(value):
    """A sigla institucional (ADR 0037, decisão 6), ou `InvalidJsonError` (sem citar o valor).

    A mesma regra da leitura em `apps/legislature/senate_step_parsing.py`, arquivo do PR #449 (não
    está nesta branch; lido em `origin/informes-modelo`), com o mesmo teto de 40: normaliza para
    NFC ANTES de validar e devolve o valor normalizado; só letras do alfabeto LATINO (inclusive
    acentuadas), dígitos ASCII, `_`, `-`, `(` e `)`, com ao menos uma letra (só dígitos, como um
    CPF ou CNPJ, recusa), de 1 a `MAX_ACRONYM_CHARS` depois da normalização, sem aparar espaço.
    """
    if not isinstance(value, str):
        raise InvalidJsonError("sigla fora do formato")
    value = unicodedata.normalize("NFC", value)
    if not 1 <= len(value) <= MAX_ACRONYM_CHARS:
        raise InvalidJsonError("sigla fora do formato")
    has_letter = False
    for char in value:
        if char in _ACRONYM_SYMBOLS or char in _ASCII_DIGITS:
            continue
        if not _is_latin_letter(char):
            raise InvalidJsonError("sigla fora do formato")
        has_letter = True
    if not has_letter:
        raise InvalidJsonError("sigla fora do formato")
    return value


def _date_time(value):
    """`aaaa-mm-dd hh:mm:ss` (sem fuso), de `FIRST_YEAR` a `LAST_YEAR`, e um instante que existe."""
    match = _DATE_TIME.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise InvalidJsonError("data fora do formato")
    parts = [int(part) for part in match.groups()]
    if not FIRST_YEAR <= parts[0] <= LAST_YEAR:
        raise InvalidJsonError("data fora da faixa")
    try:
        datetime(*parts)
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


def _new_columns(step):
    """As colunas `?<nome>` das chaves novas do informe; o nome inseguro vira uma coluna fixa."""
    keys = [key for key in step if key not in READ_KEYS and key not in IGNORED_KEYS]
    if len(keys) > MAX_NEW_KEYS_PER_STEP:
        raise InvalidJsonError("chaves novas demais num informe")
    return {f"?{key}" if _NEW_KEY.fullmatch(key) else INVALID_NAME_COLUMN for key in keys}


def _project(step):
    """Os campos de um informe que a coleta grava, e as colunas das chaves novas dele."""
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
    return projected, _new_columns(step)


def _process_rows(body, process_id):
    """As linhas planas do detalhe `body` de `process_id` e se a chave dos informes veio nele."""
    body_id = body.get("id")
    if not isinstance(body_id, int) or body_id != process_id:
        raise InvalidJsonError("o detalhe não é do processo pedido")
    autuacoes = body.get("autuacoes")
    if not isinstance(autuacoes, list) or len(autuacoes) != 1:
        raise InvalidJsonError("esperava exatamente 1 autuação")
    autuacao = _object(autuacoes[0])
    steps = autuacao.get(STEPS_KEY, [])
    if not isinstance(steps, list):
        raise InvalidJsonError("os informes não são uma lista")
    if len(steps) > MAX_STEPS_PER_PROCESS:
        raise InvalidJsonError("informes demais num processo")
    seen = {}
    columns = {}
    for step in steps:
        projected, found = _project(_object(step))
        if seen.setdefault(projected["id"], projected) != projected:
            raise DuplicateItemError("informe repetido com campos diferentes")
        columns.setdefault(projected["id"], set()).update(found)
    rows = [
        {"processo": str(process_id), **projected, **{name: "" for name in columns[step_id]}}
        for step_id, projected in seen.items()
    ]
    return rows, STEPS_KEY in autuacao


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


def _check_base_url(url):
    if "?" in url or "#" in url or url.endswith("/"):
        raise InvalidJsonError("a URL do conjunto deve ser a base, sem query, fragmento nem barra")


def fetch_senate_steps(client, url, destination, ids):
    """Baixa o detalhe de cada processo de `ids` e grava em `destination` as linhas dos informes."""
    _check_base_url(url)
    wanted = _validated_ids(ids)
    destination = Path(destination)
    raw_file = destination.with_name(destination.name + ".bruto")
    rows = []
    new_columns = set()
    with_key = 0
    for process_id in wanted:
        client.download(f"{url}/{process_id}.json", raw_file, max_bytes=MAX_BYTES)
        try:
            body = _load_object(raw_file)
        finally:
            raw_file.unlink(missing_ok=True)
        process_rows, has_key = _process_rows(body, process_id)
        if has_key:
            with_key += 1
        rows.extend(process_rows)
        if len(rows) > MAX_ITEMS:
            raise InvalidJsonError("linhas demais na carga")
        new_columns.update(name for row in process_rows for name in row if name.startswith("?"))
        if len(new_columns) > MAX_NEW_KEYS_PER_LOAD:
            raise InvalidJsonError("colunas novas demais na carga")
    if not with_key:
        # A fonte pode ter renomeado a chave: sem isto a carga fecharia `succeeded` com 0 linhas.
        raise InvalidJsonError(f"{len(wanted)} processos e nenhum com a chave dos informes")
    if not rows and len(wanted) >= MIN_PROCESSES_FOR_EMPTY_REFUSAL:
        # A fonte devolve `[]` para todos: o mesmo `succeeded` com 0 linhas e "Em dia" no painel.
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
