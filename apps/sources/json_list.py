"""Coleta de listas JSON paginadas (API da Câmara, `/deputados`) para a camada bruta.

Mesmo desenho do `ZipCsvReader`, para o `ingest` não mudar: as páginas viram **um arquivo** com
um SHA-256 (não reler carga igual, retenção, falha que não apaga a anterior) e o leitor devolve
`(item, {coluna: texto})` só com as colunas da allowlist (ADR 0005).

- `fetch_pages`: baixa as páginas em série pelo `PoliteClient` (pausa, recuo e parada em 403 são
  dele; `itens` ≤ 100, ADR 0008), junta tudo num arquivo ordenado pelo id (o mesmo conteúdo dá o
  mesmo SHA-256 mesmo se a fonte trocar a ordem) e para na primeira página incompleta. Falha
  fechada: página fora do formato, id repetido, páginas demais (`MAX_PAGES`) ou soma das linhas
  acima de `MAX_FILE_BYTES` (recusa na página em que estoura, sem baixar as seguintes).
- `JsonListReader`: leitura por **nome** de campo; campo permitido que falta é erro (exceto os
  declarados em `optional_columns`, que podem faltar em alguns itens mas não em todos); campo novo é
  ignorado e contado (acima de `max_ignored_chars` caracteres de nomes distintos, somando os itens,
  a carga é recusada); valor que não seja texto, número ou nulo, ou texto com o caractere NUL,
  rejeita a linha (tolerância zero, quem decide é o `ingest`). Arquivo `{"dados": []}` sai com
  `rows_read == 0`; a ingestão recusa essa carga como esquema (P-55). As mensagens de erro nunca
  citam valores, só nomes de campo.
"""

import hashlib
import json
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .http_client import DownloadResult

PAGE_SIZE = 100
MAX_PAGES = 20
MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_ITEMS = 10_000
MAX_VALUE_CHARS = 2_000
MAX_JSON_ELEMENTS = 2_000_000

# Teto dos caracteres dos nomes DISTINTOS de colunas ignoradas, somando os itens (P-37 (5)): eles
# ficam em memória até o fim da carga. Mesmo valor e mesma decisão do dono (2026-12-27) do leitor
# de ZIP (`zip_csv.MAX_IGNORED_CHARS`).
MAX_IGNORED_CHARS = 100_000

_JSON_SCAN = re.compile(r'[ \t\r\n]+|"(?:[^"\\]++|\\.)*+"|[\[\{]|[,:\]}]+|[^\s\[\]{},:"]+')
_JSON_SKIP = " \t\r\n,:]}"

ITEM_NAME = "dados"


class JsonListError(Exception):
    """Base dos erros de formato da lista JSON. A mensagem nunca cita valores."""


class InvalidJsonError(JsonListError):
    pass


class MissingFieldError(JsonListError):
    pass


class DuplicateItemError(JsonListError):
    pass


class TooManyPagesError(JsonListError):
    pass


def _refuse_constant(_name):
    raise InvalidJsonError("constante JSON não permitida")


def _row_bytes(row):
    """Uma linha como `write_dados` grava: JSON compacto, chaves ordenadas, UTF-8."""
    try:
        text = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except RecursionError:
        raise InvalidJsonError("JSON aninhado demais") from None
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidJsonError("texto que não é UTF-8 válido") from None


class DadosSize:
    """Tamanho que `write_dados` vai gravar, linha a linha, com o teto `MAX_FILE_BYTES`.

    A conta é a mesma de `write_dados`: o envelope `{"dados":[]}` mais cada linha e as vírgulas
    entre elas. `fetch_pages` e `fetch_senate_processes` usam para recusar enquanto ainda baixam
    (P-37), sem acumular o que já passou do teto; a linha não é guardada aqui. `add` devolve a
    linha codificada (bytes) para `write_dados` gravar; os dois `fetch_*` usam só a conta.
    """

    def __init__(self):
        self.count = 0
        self.size = len(b'{"dados":[]}')

    def add(self, row):
        part = _row_bytes(row)
        size = self.size + len(part) + bool(self.count)
        if size > MAX_FILE_BYTES:
            raise InvalidJsonError("arquivo grande demais")
        self.size = size
        self.count += 1
        return part


def _check_json_elements(text):
    """Recusa `text` antes do `json.loads` se tiver mais de `MAX_JSON_ELEMENTS` elementos.

    Conta strings (valores e nomes de campo), números, `true`/`false`/`null` e cada lista ou
    objeto aberto; pontuação e espaços não contam. O teto de bytes não limita a memória do
    `json.loads`: `[]` ocupa 3 bytes no arquivo e ~64 bytes ou mais na memória (P-37). O laço é
    ancorado e a regex de string usa quantificadores possessivos: entrada inválida não re-tenta a
    partir de cada aspa nem aloca estado de backtracking por caractere. A mensagem nunca cita
    valores.
    """
    elements = 0
    pos = 0
    end = len(text)
    while pos < end:
        token = _JSON_SCAN.match(text, pos)
        if token is None:
            raise InvalidJsonError("JSON inválido")
        if text[pos] not in _JSON_SKIP:
            elements += 1
            if elements > MAX_JSON_ELEMENTS:
                raise InvalidJsonError("JSON com elementos demais")
        pos = token.end()


def load_json(path, max_bytes, *, object_pairs_hook=None):
    """Lê o JSON de `path` (até `max_bytes`), recusando `NaN`/`Infinity` e JSON inválido.

    Compartilhado pelos leitores de `apps/sources`: cada um valida a forma do que recebe. Todo erro
    é `InvalidJsonError`, sem citar valores. O número de elementos é conferido no texto já
    decodificado (o mesmo encoding que o `json.loads` usaria) antes do `json.loads`
    (`MAX_JSON_ELEMENTS`).
    """
    path = Path(path)
    if path.stat().st_size > max_bytes:
        raise InvalidJsonError("arquivo grande demais")
    raw = path.read_bytes()
    try:
        text = raw.decode(json.detect_encoding(raw), "surrogatepass")
    except UnicodeDecodeError:
        raise InvalidJsonError("JSON inválido") from None
    del raw
    _check_json_elements(text)
    try:
        return json.loads(
            text,
            parse_constant=_refuse_constant,
            object_pairs_hook=object_pairs_hook,
        )
    except ValueError, RecursionError:
        raise InvalidJsonError("JSON inválido") from None


def write_dados(destination, rows):
    """Grava `{"dados": rows}` em `destination` (compacto, UTF-8, chaves ordenadas).

    O mesmo conteúdo dá o mesmo SHA-256, mesmo se a fonte trocar a ordem das chaves. Devolve o
    `DownloadResult` do arquivo gravado (sem ETag). Um texto que não vira UTF-8 é recusado como
    `InvalidJsonError` antes de gravar qualquer coisa: `json.loads` aceita um surrogate solitário
    (`\\ud800`), gravar em UTF-8 não, e sem isto a carga cairia em `other` e não em `schema`.
    Pelo mesmo motivo, um aninhamento de objetos que o `json.loads` aceita e o `json.dumps` não
    grava (o limite da gravação é menor e depende da pilha) é recusado.

    O teto `MAX_FILE_BYTES`, o mesmo do leitor, é conferido linha a linha: um valor repetido em
    milhares de linhas não chega a virar um texto de centenas de MB em memória (P-37). Depois de
    validar tudo, grava e alimenta o SHA-256 parte a parte, sem juntar o arquivo inteiro de novo.
    """
    tamanho = DadosSize()
    parts = [tamanho.add(row) for row in rows]
    size = tamanho.size
    inicio = b'{"dados":['
    fim = b"]}"
    digest = hashlib.sha256()
    with destination.open("wb") as arquivo:
        arquivo.write(inicio)
        digest.update(inicio)
        for indice, part in enumerate(parts):
            if indice:
                arquivo.write(b",")
                digest.update(b",")
            arquivo.write(part)
            digest.update(part)
        arquivo.write(fim)
        digest.update(fim)
    return DownloadResult(
        path=destination,
        sha256=digest.hexdigest(),
        size_bytes=size,
        etag="",
        last_modified="",
    )


def _load_items(path, max_bytes):
    """Lê `{"dados": [objeto, ...]}` de `path`; qualquer outra forma é `InvalidJsonError`."""
    body = load_json(path, max_bytes)
    if not isinstance(body, dict) or not isinstance(body.get("dados"), list):
        raise InvalidJsonError('esperava um objeto com a lista "dados"')
    items = body["dados"]
    if not all(isinstance(item, dict) for item in items):
        raise InvalidJsonError("os itens da lista precisam ser objetos")
    return items


def _page_url(url, number):
    parts = urlparse(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "pagina"]
    query.append(("pagina", str(number)))
    return urlunparse(parts._replace(query=urlencode(query)))


def fetch_pages(
    client, url, destination, *, page_size=PAGE_SIZE, max_pages=None, unique_field="id"
):
    """Baixa as páginas de `url` e grava um arquivo único em `destination`.

    Devolve um `DownloadResult` do arquivo juntado (SHA-256 e tamanho dele, sem ETag). Erros de
    download e bloqueio do cliente passam sem mudança; erros de formato são `JsonListError`.
    """
    destination = Path(destination)
    limit = MAX_PAGES if max_pages is None else max_pages
    page_file = destination.with_name(destination.name + ".pagina")
    items = {}
    tamanho = DadosSize()
    for number in range(1, limit + 1):
        client.download(_page_url(url, number), page_file, max_bytes=MAX_PAGE_BYTES)
        try:
            page = _load_items(page_file, MAX_PAGE_BYTES)
        finally:
            page_file.unlink(missing_ok=True)
        for item in page:
            key = item.get(unique_field)
            if not isinstance(key, str | int) or isinstance(key, bool):
                raise InvalidJsonError("item sem identificador escalar")
            if key in items:
                raise DuplicateItemError("identificador repetido entre as páginas")
            tamanho.add(item)
            items[key] = item
        if len(page) < page_size:
            break
    else:
        raise TooManyPagesError("mais páginas do que o teto")

    return write_dados(destination, [items[key] for key in sorted(items, key=str)])


class JsonListReader:
    def __init__(
        self,
        path,
        allowed_columns,
        *,
        max_items=MAX_ITEMS,
        max_value_chars=MAX_VALUE_CHARS,
        max_ignored_chars=MAX_IGNORED_CHARS,
        optional_columns=(),
    ):
        if isinstance(allowed_columns, str):
            raise ValueError("A allowlist deve ser uma lista de nomes, não um texto.")
        columns = list(allowed_columns)
        if not columns:
            raise ValueError("A allowlist de campos não pode ser vazia (ADR 0005, decisão 1).")
        if not all(isinstance(column, str) and column for column in columns):
            raise ValueError("A allowlist deve ter só nomes de campo não vazios.")
        if len(set(columns)) != len(columns):
            raise ValueError("A allowlist de campos tem nomes repetidos.")
        limits = (max_items, max_value_chars, max_ignored_chars)
        if not all(isinstance(limit, int) and limit > 0 for limit in limits):
            raise ValueError("Os limites devem ser inteiros positivos.")
        self.path = path
        self.allowed_columns = columns
        self.max_items = max_items
        self.max_value_chars = max_value_chars
        self.max_ignored_chars = max_ignored_chars
        optional = list(optional_columns)  # um texto vira letras soltas e cai no teste abaixo
        if len(set(optional)) != len(optional) or not set(optional) <= set(columns):
            raise ValueError("As colunas opcionais devem ser nomes únicos da allowlist.")
        self.optional_columns = optional
        self.rows_read = 0
        self.rejected_rows = 0
        self.ignored_columns = set()

    def rows(self) -> Iterator[tuple[str, dict[str, str]]]:
        """Gera `(ITEM_NAME, {campo: texto})` só com os campos da allowlist.

        `ignored_columns` só é publicado ao esgotar a leitura com sucesso: recusa ou consumo
        parcial do gerador não expõe lista parcial.
        """
        items = _load_items(self.path, MAX_FILE_BYTES)
        if len(items) > self.max_items:
            raise InvalidJsonError("itens demais")
        allowed = set(self.allowed_columns)
        # Coluna opcional: pode faltar em alguns itens, mas não em todos. Se a fonte a retirou da
        # carga inteira, é mudança de esquema e falha fechada (ADR 0005, decisão 6).
        for column in self.optional_columns:
            if items and not any(column in item for item in items):
                raise MissingFieldError(f"campo permitido ausente: {column}")
        required = [c for c in self.allowed_columns if c not in self.optional_columns]
        ignored = set()
        ignored_chars = 0
        for item in items:
            self.rows_read += 1
            missing = [column for column in required if column not in item]
            if missing:
                raise MissingFieldError(f"campo permitido ausente: {missing[0]}")
            new = set(item).difference(allowed, ignored)
            ignored_chars += sum(len(column) for column in new)
            if ignored_chars > self.max_ignored_chars:
                raise InvalidJsonError(
                    f"nomes de colunas ignoradas com mais de {self.max_ignored_chars} caracteres"
                )
            ignored |= new
            values = {column: self._text(item.get(column)) for column in self.allowed_columns}
            if any(value is None for value in values.values()):
                self.rejected_rows += 1
                continue
            yield ITEM_NAME, values
        self.ignored_columns = ignored

    def _text(self, value):
        """Texto do valor escalar; `None` se inaceitável (objeto, lista, booleano, NUL, longo)."""
        if value is None:
            return ""
        if isinstance(value, bool) or not isinstance(value, str | int | float):
            return None
        text = value if isinstance(value, str) else str(value)
        # NUL: o PostgreSQL o recusa em `jsonb` (P-41).
        if "\x00" in text:
            return None
        return text if len(text) <= self.max_value_chars else None
