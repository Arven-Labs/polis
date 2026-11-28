"""Coleta dos processos do Senado citados pelas votações (`/processo.json`, ADR 0036).

O universo são os processos que as votações citam: os `idProcesso` saem do BRUTO da última carga
bem-sucedida de `senado/votacoes` (dentro de `apps.sources`, sem importar `apps.legislature`) e são
pedidos por `?idProcesso=` repetido, em blocos de `BLOCK_SIZE`, em série (o `PoliteClient` faz a
pausa de 3 s, ADR 0008). A resposta de cada bloco é uma LISTA de processos; aqui ela vira o arquivo
`{"dados": [...]}` ordenado pelo `id`, e o resto do pipeline é o mesmo do Senado (`JsonListReader`:
leitura por nome, só a allowlist, tolerância zero, ADR 0005). O mesmo conteúdo dá o mesmo SHA-256.

Falha fechada: sem carga de votações ou sem ids, `idProcesso` que não é inteiro ASCII até o INT32,
ids demais, corpo que não é lista de objetos, item sem `id` inteiro, item que não foi pedido, `id`
repetido, QUALQUER id pedido que a fonte não devolveu (a mesma regra em qualquer posição do bloco),
texto que não é UTF-8 válido, arquivo grande ou valor longo recusam a carga (`JsonListError`), em
vez de gravar um recorte silenciosamente menor. Custo aceito (ADR 0036, decisão 6): um processo que
a fonte retire trava a coleta de todos os outros enquanto a votação que o cita estiver na janela;
se a 1ª coleta real mostrar que isso acontece, a regra muda por decisão do dono. As mensagens de
erro citam só contagens, nunca valores.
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
# O mesmo teto da normalização (`apps/legislature/parsing.py`, `INT32`): `sources` não importa
# `legislature`, então o valor é repetido aqui. Um id acima dele passaria a coleta e seria recusado
# só na normalização.
MAX_ID = 2**31 - 1
_ID_MAX_DIGITS = len(str(MAX_ID))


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
        if not valid or len(value) > _ID_MAX_DIGITS or not 0 < int(value) <= MAX_ID:
            raise InvalidJsonError("idProcesso inválido no bruto das votações")
        ids.add(int(value))
    if not ids:
        raise InvalidJsonError("sem idProcesso no bruto das votações")
    return ids


def votings_ready(dataset):
    """Há carga de `senado/votacoes` bem-sucedida mais nova que a última de `dataset`?

    O agendador só coleta os processos se isto for verdade (ADR 0036, decisão 2): o piso de hora
    do catálogo não ordena nada, e sem isso os processos leriam as votações de ontem (ou, na 1ª
    habilitação, falhariam por falta de carga). Sem carga de processos bem-sucedida, basta uma de
    votações. Vale qualquer carga bem-sucedida de votações, inclusive a de arquivo igual (0 linhas):
    os processos mudam de situação todo dia mesmo quando as votações não mudam. Execução de
    processos que falhou não conta: a nova tentativa (6 h) não fica presa por ela.
    """
    votings = IngestionRun.objects.filter(
        dataset__source=dataset.source_id,
        dataset__slug="votacoes",
        state=IngestionRun.State.SUCCEEDED,
        rows_loaded__gt=0,
    )
    last = (
        IngestionRun.objects.filter(dataset=dataset, state=IngestionRun.State.SUCCEEDED)
        .order_by("-started_at", "-pk")
        .first()
    )
    if last is not None:
        votings = votings.filter(finished_at__gt=last.started_at)
    return votings.exists()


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
        asked = set(block)
        for item in items:
            key = _process_id(item)
            if key not in asked:
                raise InvalidJsonError("processo que não foi pedido")
            if key in found:
                raise DuplicateItemError("identificador repetido")
            found[key] = item
    if len(found) < len(wanted):
        # Quantidades, nunca ids (as mensagens de erro não citam valores).
        raise InvalidJsonError(
            f"{len(wanted) - len(found)} de {len(wanted)} processos pedidos a fonte não devolveu"
        )
    text = json.dumps(
        {"dados": [found[key] for key in sorted(found)]},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    try:
        data = text.encode("utf-8")
    except UnicodeEncodeError:
        # `json.loads` aceita um surrogate solitário (`\ud800`); gravar em UTF-8 não.
        raise InvalidJsonError("texto que não é UTF-8 válido") from None
    destination.write_bytes(data)
    return DownloadResult(
        path=destination,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        etag="",
        last_modified="",
    )
