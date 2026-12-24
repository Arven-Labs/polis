"""Coleta do detalhe do senador em exercício (`GET /senador/{codigo}.json`, ADR 0047, fatia 1c).

O universo são os códigos do BRUTO da última carga bem-sucedida de `senado/senadores` (dentro de
`apps.sources`, sem importar `apps.legislature`). Cada código é uma requisição
`GET <url>/<codigo>.json`, em série (o `PoliteClient` faz a pausa de 3 s, ADR 0008). A `url` do
conjunto é a BASE, sem query, fragmento nem `/` final: o código entra depois dela, no caminho, e a
URL nunca é um template (recusa antes de qualquer requisição). O nome civil de cada linha é
copiado do bruto da lista (a allowlist de `senado/senadores` tem `NomeCompletoParlamentar`), e o
detalhe traz `DataNascimento` e, quando existe, `UfNaturalidade`.

A resposta é um OBJETO com `DetalheParlamentar.Parlamentar` e, dentro dele,
`IdentificacaoParlamentar.CodigoParlamentar` e `DadosBasicosParlamentar` (`DataNascimento`,
`UfNaturalidade`).
Aqui cada senador vira uma linha plana só com texto, e o arquivo `{"dados": [...]}` sai ordenado
pelo código como número; o resto do pipeline é o do Senado (`JsonListReader`: leitura por nome, só
a allowlist, tolerância zero, ADR 0005). O mesmo conteúdo dá o mesmo SHA-256.

Medido em 2026-12-24 (81 senadores em exercício, só contagens e formato): 81/81 respostas 200 com
`Parlamentar` e `DadosBasicosParlamentar`; `CodigoParlamentar` do detalhe igual ao pedido em
81/81; `DataNascimento` em 81/81 (`aaaa-mm-dd`, anos 1943 a 1984); `UfNaturalidade` em 73/81 (8
ausentes, 25 valores `[A-Z]{2}`). Ficam de fora, de propósito, `Naturalidade` (município),
endereço, sexo, e-mail, telefones e serviços (ADR 0005). Código inexistente responde 200 sem
`Parlamentar`: a coleta recusa a carga (`schema`), em vez de gravar zero linhas ou uma linha sem
campos.

Falha fechada: ids/nomes do bruto inválidos ou ausentes, bruto da lista sem
`NomeCompletoParlamentar`, códigos demais, base com query/fragmento/barra, JSON inválido ou grande
demais, resposta sem `DetalheParlamentar`/`Parlamentar`/`IdentificacaoParlamentar`/
`DadosBasicosParlamentar`, código do detalhe diferente do pedido, `DataNascimento` ou
`UfNaturalidade` que não seja texto, chave repetida e `NaN`/`Infinity` recusam a carga inteira
(`JsonListError`), sem gravar nada. Erro de download e bloqueio passam sem mudança (`ingest` os
mapeia). As mensagens de erro nunca citam valores, nem ids: só nomes fixos de campo.
"""

from pathlib import Path

from .json_list import DuplicateItemError, InvalidJsonError, load_json, write_dados
from .models import IngestionRun, RawRecord

MAX_BYTES = 5 * 1024 * 1024
MAX_SENATORS = 500
MAX_ID = 2**31 - 1
_ID_MAX_DIGITS = len(str(MAX_ID))
OPTIONAL_COLUMNS = ("UfNaturalidade",)
LIST_SLUG = "senadores"
SOURCE_SLUG = "senado"


def _no_repeated_key(pairs):
    names = [name for name, _ in pairs]
    if len(set(names)) != len(names):
        raise DuplicateItemError("chave repetida no objeto")
    return dict(pairs)


def _load_object(path):
    body = load_json(path, MAX_BYTES, object_pairs_hook=_no_repeated_key)
    if not isinstance(body, dict):
        raise InvalidJsonError("esperava um objeto JSON no detalhe")
    return body


def _validated_code(value):
    if type(value) is not str or not value.isascii() or not value.isdigit():
        raise InvalidJsonError("CodigoParlamentar inválido")
    if len(value) > _ID_MAX_DIGITS:
        raise InvalidJsonError("CodigoParlamentar inválido")
    code = int(value)
    if not 0 < code <= MAX_ID or str(code) != value:
        raise InvalidJsonError("CodigoParlamentar inválido")
    return code


def senator_names():
    """`{codigo: nome civil}` do bruto da última carga bem-sucedida que gravou linhas da lista."""
    run = (
        IngestionRun.objects.filter(
            dataset__source__slug=SOURCE_SLUG,
            dataset__slug=LIST_SLUG,
            state=IngestionRun.State.SUCCEEDED,
            rows_loaded__gt=0,
        )
        .order_by("-started_at", "-pk")
        .first()
    )
    if run is None:
        raise InvalidJsonError("sem carga de senadores")
    names = {}
    rows = RawRecord.objects.filter(run=run).values_list("values", flat=True)
    for values in rows.iterator():
        if not isinstance(values, dict):
            raise InvalidJsonError("linha do bruto da lista fora do formato")
        code = _validated_code(values.get("CodigoParlamentar"))
        if "NomeCompletoParlamentar" not in values:
            raise InvalidJsonError("bruto da lista sem NomeCompletoParlamentar")
        name = values.get("NomeCompletoParlamentar")
        if type(name) is not str:
            raise InvalidJsonError("NomeCompletoParlamentar inválido no bruto da lista")
        if code in names and names[code] != name:
            raise InvalidJsonError("NomeCompletoParlamentar conflitante no bruto da lista")
        names[code] = name
    if not names:
        raise InvalidJsonError("sem códigos de senador no bruto da lista")
    if len(names) > MAX_SENATORS:
        raise InvalidJsonError("senadores demais na carga")
    return names


def senators_ready(dataset):
    """Há carga de `senado/senadores` bem-sucedida mais nova que a última de `dataset`?

    Como `votings_ready` dos processos e informes: o agendador só coleta o detalhe depois de uma
    carga da lista, para a coleta não falhar por falta do bruto nem ler uma composição velha. A
    execução da lista que falhou não conta; a da identidade que falhou não trava a nova tentativa.
    """
    lists = IngestionRun.objects.filter(
        dataset__source=dataset.source_id,
        dataset__slug=LIST_SLUG,
        state=IngestionRun.State.SUCCEEDED,
    )
    last = (
        IngestionRun.objects.filter(dataset=dataset, state=IngestionRun.State.SUCCEEDED)
        .order_by("-started_at", "-pk")
        .first()
    )
    if last is not None:
        lists = lists.filter(finished_at__gt=last.started_at)
    return lists.exists()


def _check_base_url(url):
    if "?" in url or "#" in url or url.endswith("/"):
        raise InvalidJsonError("a URL do conjunto deve ser a base, sem query, fragmento nem barra")


def _validated_names(names):
    if not isinstance(names, dict) or not names:
        raise InvalidJsonError("sem códigos para pedir")
    if len(names) > MAX_SENATORS:
        raise InvalidJsonError("senadores demais na carga")
    valid = {}
    for code, name in names.items():
        if type(code) is not int or isinstance(code, bool) or not 0 < code <= MAX_ID:
            raise InvalidJsonError("código de senador inválido")
        if type(name) is not str:
            raise InvalidJsonError("nome civil inválido")
        valid[code] = name
    return valid


def _detail_row(body, code):
    detalhe = body.get("DetalheParlamentar")
    if not isinstance(detalhe, dict):
        raise InvalidJsonError("detalhe sem DetalheParlamentar")
    parlamentar = detalhe.get("Parlamentar")
    if not isinstance(parlamentar, dict):
        raise InvalidJsonError("detalhe sem Parlamentar")
    identificacao = parlamentar.get("IdentificacaoParlamentar")
    if not isinstance(identificacao, dict):
        raise InvalidJsonError("detalhe sem IdentificacaoParlamentar")
    detail_code = identificacao.get("CodigoParlamentar")
    if type(detail_code) is not str or detail_code != str(code):
        raise InvalidJsonError("o detalhe não é do senador pedido")
    dados = parlamentar.get("DadosBasicosParlamentar")
    if not isinstance(dados, dict):
        raise InvalidJsonError("detalhe sem DadosBasicosParlamentar")
    birth = dados.get("DataNascimento")
    if type(birth) is not str:
        raise InvalidJsonError("DataNascimento fora do formato")
    row = {"CodigoParlamentar": detail_code, "DataNascimento": birth}
    if "UfNaturalidade" in dados:
        state = dados["UfNaturalidade"]
        if type(state) is not str:
            raise InvalidJsonError("UfNaturalidade fora do formato")
        row["UfNaturalidade"] = state
    return row


def fetch_senate_senators(client, url, destination, names):
    """Baixa o detalhe de cada senador de `names` e grava em `destination` o arquivo canônico."""
    _check_base_url(url)
    valid = _validated_names(names)
    destination = Path(destination)
    raw_file = destination.with_name(destination.name + ".bruto")
    rows = []
    for code in sorted(valid):
        client.download(f"{url}/{code}.json", raw_file, max_bytes=MAX_BYTES)
        try:
            body = _load_object(raw_file)
        finally:
            raw_file.unlink(missing_ok=True)
        row = _detail_row(body, code)
        row["NomeCompletoParlamentar"] = valid[code]
        rows.append(row)
    return write_dados(destination, rows)
