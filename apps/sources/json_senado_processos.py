"""Coleta dos processos do Senado citados pelas votações (`/processo.json`, ADR 0036).

O universo são os processos que as votações citam: os `idProcesso` saem do BRUTO da última carga
bem-sucedida de `senado/votacoes` (dentro de `apps.sources`, sem importar `apps.legislature`) e são
pedidos por `?idProcesso=` repetido, em blocos de `BLOCK_SIZE`, em série (o `PoliteClient` faz a
pausa de 3 s, ADR 0008). A resposta de cada bloco é uma LISTA de processos; aqui ela vira o arquivo
`{"dados": [...]}` ordenado pelo `id`, e o resto do pipeline é o mesmo do Senado (`JsonListReader`:
leitura por nome, só a allowlist, tolerância zero, ADR 0005). O mesmo conteúdo dá o mesmo SHA-256.

Falha fechada: sem carga de votações ou sem ids, `idProcesso` que não é inteiro ASCII, ids demais,
bloco sem nenhum processo, corpo que não é lista de objetos, item sem `id` inteiro, item que não
foi pedido, `id` repetido, arquivo grande ou valor longo recusam a carga (`JsonListError`), em vez
de gravar um recorte silenciosamente menor. Um id pedido que a fonte não devolve, num bloco que
devolveu outros, NÃO derruba a carga (limite conhecido: o processo apagado na fonte não pode travar
a coleta de todos os outros). As mensagens de erro nunca citam valores.
"""

import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode

from .http_client import DownloadResult
from .json_list import DuplicateItemError, InvalidJsonError, _refuse_constant
from .models import IngestionRun, RawRecord

BLOCK_SIZE = 20
MAX_BYTES = 5 * 1024 * 1024
MAX_IDS = 5_000
# A `ementa` mede até 5.104 caracteres (ADR 0036): 4 vezes o maior, como o ADR 0033.
MAX_VALUE_CHARS = 20_000
# Ausentes em parte dos processos (ADR 0036, decisão 4); ausentes em TODOS recusam a carga.
OPTIONAL_COLUMNS = ("situacaoAtual", "dataSituacaoAtual", "urlDocumento", "dataUltimaAtualizacao")
ID_FIELD = "id"
_ID_MAX_DIGITS = 12


def voting_process_ids():
    """Os `idProcesso` do bruto da última carga bem-sucedida de `senado/votacoes`, sem repetição."""
    run = (
        IngestionRun.objects.filter(
            dataset__source__slug="senado",
            dataset__slug="votacoes",
            state=IngestionRun.State.SUCCEEDED,
            rows_loaded__gt=0,
        )
        .order_by("-started_at", "-pk")
        .first()
    )
    if run is None:
        raise InvalidJsonError("sem carga de votações do Senado")
    ids = set()
    values = RawRecord.objects.filter(run=run).values_list("values__idProcesso", flat=True)
    for value in values.iterator():
        valid = isinstance(value, str) and value.isascii() and value.isdigit()
        if not valid or len(value) > _ID_MAX_DIGITS or int(value) == 0:
            raise InvalidJsonError("idProcesso inválido no bruto das votações")
        ids.add(int(value))
    if not ids:
        raise InvalidJsonError("sem idProcesso no bruto das votações")
    return ids


def votings_ready(dataset):
    """Esqueleto: sempre pronto."""
    return True


def _load_list(path):
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise InvalidJsonError("arquivo grande demais")
    try:
        body = json.loads(path.read_bytes(), parse_constant=_refuse_constant)
    except ValueError, RecursionError:
        raise InvalidJsonError("JSON inválido") from None
    if not isinstance(body, list) or not all(isinstance(item, dict) for item in body):
        raise InvalidJsonError("esperava uma lista de processos")
    return body


def _process_id(item):
    key = item.get(ID_FIELD)
    if isinstance(key, bool) or not isinstance(key, int):
        raise InvalidJsonError("item sem identificador inteiro")
    return key


def fetch_senate_processes(client, url, destination, ids):
    """Baixa os processos de `ids` em blocos e grava em `destination` o arquivo `{"dados": ...}`."""
    wanted = sorted(set(ids))
    if not wanted:
        raise InvalidJsonError("sem ids para pedir")
    if len(wanted) > MAX_IDS:
        raise InvalidJsonError("ids demais")
    destination = Path(destination)
    raw_file = destination.with_name(destination.name + ".bruto")
    found = {}
    for start in range(0, len(wanted), BLOCK_SIZE):
        block = wanted[start : start + BLOCK_SIZE]
        query = urlencode([("idProcesso", key) for key in block])
        client.download(f"{url}?{query}", raw_file, max_bytes=MAX_BYTES)
        try:
            items = _load_list(raw_file)
        finally:
            raw_file.unlink(missing_ok=True)
        if not items:
            raise InvalidJsonError("bloco sem nenhum processo")
        asked = set(block)
        for item in items:
            key = _process_id(item)
            if key not in asked:
                raise InvalidJsonError("processo que não foi pedido")
            if key in found:
                raise DuplicateItemError("identificador repetido")
            found[key] = item
    data = json.dumps(
        {"dados": [found[key] for key in sorted(found)]},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    destination.write_bytes(data)
    return DownloadResult(
        path=destination,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        etag="",
        last_modified="",
    )
