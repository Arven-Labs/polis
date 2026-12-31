"""Leitor de ZIP de CSV em fluxo, com allowlist de colunas (ADR 0005).

Decisões do ADR 0005 que este módulo aplica:
- lê pelo NOME da coluna do cabeçalho, nunca pela posição (decisão 6);
- devolve só as colunas da allowlist; o resto é descartado na leitura (decisão 1);
- falha fechada: se qualquer item do ZIP tiver coluna permitida ausente ou duplicada,
  nenhuma linha de nenhum item é devolvida (decisão 6). Um ZIP sem nenhum CSV também falha:
  ele não pode passar por "arquivo íntegro sem registros" (decisão 9);
- coluna nova fora da allowlist: ignorada e registrada em `ignored_columns` (ao fim da
  leitura, só as dos itens com alguma linha); acima de `max_ignored_chars` caracteres de nomes
  distintos, somando os itens, o arquivo é recusado;
- nome de item CSV acima de `max_item_name_chars` caracteres (o nome vai em cada linha gravada
  e a coluna `RawRecord.item_name` é `varchar(255)`): o arquivo é recusado antes de ler o item;
- item lido comprimido com método fora de `STORED` e `DEFLATED` (bzip2, lzma, zstd, código
  desconhecido) é recusado antes de descomprimir (P-52, ADR 0039);
- cabeçalho que ocupa mais de uma linha física recusa o arquivo;
- linha com número de colunas diferente do cabeçalho, registro que ocupa mais de uma
  linha física (aspas abertas juntam linhas) ou com o caractere NUL numa coluna permitida
  é rejeitado e contado em `rejected_rows`. O conteúdo nunca é guardado nem citado.

Segurança dos erros: as mensagens citam só NOMES de item e de coluna, nunca valores. O erro
final é levantado fora de qualquer `except`, então não carrega `__context__` nem os quadros
(com variáveis locais, que têm linhas do arquivo) da falha original.

O módulo não escreve nada em disco (itens lidos em memória, em fluxo) e não importa Django.

Contadores: `rows_read` conta linhas físicas não vazias e `rejected_rows` as rejeitadas.
O consumidor conta quantas linhas recebeu. Acima de `max_rows` (padrão `MAX_ROWS`, somando os
itens) o arquivo é recusado; linha em branco não conta, então só o teto de bytes a limita.
Registro de mais de `max_record_lines` linhas também recusa o arquivo (o cabeçalho, de mais
de uma).

Atenção para quem consome:
- O leitor é de uso único: `rows()` só pode ser chamado uma vez.
- Um CRC inválido só é detectado ao fim da leitura de um item; as linhas anteriores já
  foram entregues. A atomicidade da carga é da transação de quem consome.
- Se todas as linhas forem rejeitadas, o leitor não falha: o consumidor deve olhar
  `rows_read` e `rejected_rows` antes de tratar o arquivo como íntegro. Arquivo sem linhas
  também sai com `rows_read == 0`; a ingestão recusa essa carga como esquema (P-55).
- Item que começa com BOM UTF-8 falha: decodificar UTF-8 como ISO-8859-1 nunca dá erro e
  corromperia os acentos em silêncio.
- `csv.field_size_limit` (global do processo) não é alterado.
- Limites de recursos (colunas, caracteres por linha, itens, tamanho descomprimido
  declarado, nomes de colunas ignoradas, bytes do índice, nome do item) têm padrões folgados e
  são configuráveis. O `zipfile` não lê além do tamanho declarado de cada item. Tempo de CPU não
  é limitado. O índice é medido antes de o `zipfile` abrir o arquivo (`max_index_bytes`).
"""

import codecs
import csv
import hashlib
import io
import lzma
import os
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterator
from compression import zstd

# BOM UTF-8 como aparece depois de decodificar: em UTF-8 (U+FEFF) e em ISO-8859-1/cp1252
# (bytes EF BB BF).
_DECODED_BOMS = ("﻿", "ï»¿")

_ZIP_ENCRYPTED_FLAG = 0x1

# Métodos de compressão aceitos no item lido (P-52, ADR 0039): bzip2, lzma e zstd ficam de fora
# (uma LZMA que declara dicionário de 1 GiB chegou a 401 MiB de pico fora do CI). Nomes fixos só
# para a mensagem; método desconhecido sai pelo código numérico.
_ALLOWED_COMPRESSION = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
_COMPRESSION_NAMES = {
    zipfile.ZIP_STORED: "STORED",
    zipfile.ZIP_DEFLATED: "DEFLATED",
    zipfile.ZIP_BZIP2: "BZIP2",
    zipfile.ZIP_LZMA: "LZMA",
    zipfile.ZIP_ZSTANDARD: "ZSTD",
}

# Teto do DOWNLOAD do ZIP (não do conteúdo descomprimido, que tem o seu limite abaixo). A
# ingestão o passa ao cliente HTTP, que recusa pelo `Content-Length` ou ao passar dele durante o
# fluxo, sem gravar nada. Decisão do dono (2026-11-25): 256 MiB, ~3,4x o maior ZIP de candidatos
# medido (78,7 MB, 2024, em 2026-11-25; o de 2026 tem 3,3 MB; `project/fontes/tse.md`), 8x menor
# que o do cliente. Vale para QUALQUER dataset `zip_csv`: habilitar um ZIP maior (votação por
# município e zona, 421 MB em 2026; prestação de contas, 1,36 GB em 2024) exige um teto por
# conjunto ou nova decisão.
MAX_DOWNLOAD_BYTES = 256 * 1024**2

# Teto padrão da soma dos tamanhos DESCOMPRIMIDOS declarados dos CSV de um ZIP (a defesa contra
# zip bomb: o download já é limitado acima, mas um ZIP pequeno pode declarar muito mais). Medido
# em 2026-11-25 (índice do ZIP, sem baixá-lo): candidatos de 2024, 78,7 MB comprimidos e 513 MB
# descomprimidos (razão 6,5); de 2026, 3,3 MB e 23,7 MB (razão 7,2). 2 GiB é ~4x o maior medido e
# cobre o que o teto de download aceita enquanto a razão ficar abaixo de 8 (256 MiB x 6,5 a 7,2 =
# ~1,6 a 1,8 GiB; 256 MiB x 8 = 2 GiB). Só dois pontos de razão foram medidos: se o TSE mudar a
# compressão, a coleta falha com `error_code=schema` (o rótulo da recusa deste leitor).
MAX_UNCOMPRESSED_BYTES = 2 * 1024**3

# Teto de linhas físicas lidas numa carga (P-35): `rows_read` é um `integer` no banco, e um ZIP de
# linhas curtas passaria dele. 50 milhões são ~7x o maior arquivo medido (o `_BRASIL` de votos de
# 2026, 6.742.678 linhas, `project/fontes/tse-votacao.md`; outros anos não medidos).
MAX_ROWS = 50_000_000

# Teto de linhas físicas de um registro (P-36, ADR 0031): o `csv.reader` junta linhas enquanto
# houver aspas abertas, e o registro inteiro fica em memória. Com o teto de `max_line_chars` por
# linha, o pior registro tem ~20 milhões de caracteres. Pico medido nos leitores de ZIP: ~200 MiB
# com campos vazios e ~510 MiB com campos de 2 letras acentuadas; no CSV solto (UTF-8) chegou a
# ~745 MiB. São os piores achados, não provados como o máximo.
MAX_RECORD_LINES = 100

# Teto dos bytes do índice (diretório central) do ZIP (P-37, caminho 4): o `zipfile` o lê inteiro ao
# abrir e cria um objeto por entrada, antes de qualquer teto de itens. Decisão do dono (2026-12-28):
# 1 MiB. O ZIP medido com mais itens, o de prestação de contas de 2024, tem 112
# (`project/fontes/tse.md`).
MAX_INDEX_BYTES = 1024**2

# Teto dos caracteres dos nomes DISTINTOS de colunas ignoradas, somando os itens (P-37, caminho 2):
# eles ficam em memória até o fim da carga. Decisão do dono (2026-12-27); o maior cabeçalho medido
# nas fontes em ZIP tem 51 colunas (`project/fontes/tse.md`). Limita o acúmulo entre itens, não o
# pico de um cabeçalho, que é lido inteiro antes da conta (P-36).
MAX_IGNORED_CHARS = 100_000

# Teto do nome do item do ZIP (P-37, caminho 5): o nome vai em cada `RawRecord.item_name`, que é
# `varchar(255)` no banco, e se repete por linha gravada. Decisão do dono (2026-12-30): 255
# caracteres (`len`, não bytes). O maior nome medido nas fontes em ZIP tem 53 caracteres
# (`project/fontes/tse.md`, medição de 2026-12-30); nos conjuntos do catálogo, 41.
MAX_ITEM_NAME_CHARS = 255

# Tamanho máximo do nome do item (com as aspas do `repr`) numa mensagem de erro.
_NAME_MAX = 60

# Quantos nomes de item repetido entram na mensagem de recusa (P-26): sem teto, um ZIP de 1.000
# itens com nomes de 64 KB gerava uma mensagem de ~32,8 milhões de caracteres.
_DUPLICATE_NAMES_MAX = 5

_FOREIGN_ERRORS = (
    zipfile.BadZipFile,
    csv.Error,
    zlib.error,
    lzma.LZMAError,
    zstd.ZstdError,
    NotImplementedError,  # compressão não suportada pelo zipfile
    EOFError,
    UnicodeError,
    MemoryError,
    OverflowError,
)


class ZipCsvError(Exception):
    """Base dos erros do leitor. As mensagens nunca contêm valores de linha."""


class MissingColumnError(ZipCsvError):
    """Coluna da allowlist ausente no cabeçalho de um item."""


class DuplicateColumnError(ZipCsvError):
    """Coluna da allowlist repetida no cabeçalho de um item."""


class InvalidFormatError(ZipCsvError):
    """ZIP ou CSV inválido: corrompido, truncado, com CRC errado, acima dos limites etc."""


class _Rejected(Exception):
    """Interna: falha com motivo seguro (sem valores), convertida em InvalidFormatError."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class ZipCsvReader:
    def __init__(
        self,
        path,
        allowed_columns,
        *,
        delimiter=";",
        encoding="iso-8859-1",
        allow_multiline_records=False,
        max_columns=1_000,
        max_line_chars=200_000,
        max_items=1_000,
        max_uncompressed_bytes=MAX_UNCOMPRESSED_BYTES,
        max_record_lines=MAX_RECORD_LINES,
        max_rows=None,
        max_ignored_chars=MAX_IGNORED_CHARS,
        max_index_bytes=None,
        max_item_name_chars=MAX_ITEM_NAME_CHARS,
    ):
        if isinstance(allowed_columns, str):
            raise ValueError("A allowlist deve ser uma lista de nomes, não um texto.")
        columns = list(allowed_columns)
        if not columns:
            raise ValueError("A allowlist de colunas não pode ser vazia (ADR 0005, decisão 1).")
        if not all(isinstance(column, str) and column for column in columns):
            raise ValueError("A allowlist deve ter só nomes de coluna não vazios.")
        if len(set(columns)) != len(columns):
            raise ValueError("A allowlist de colunas tem nomes repetidos.")
        if not isinstance(delimiter, str) or len(delimiter) != 1:
            raise ValueError("O delimitador deve ter exatamente um caractere.")
        try:
            codecs.lookup(encoding)
        except LookupError:
            raise ValueError("Codificação desconhecida.") from None
        limits = (
            max_columns,
            max_line_chars,
            max_items,
            max_uncompressed_bytes,
            max_ignored_chars,
            max_item_name_chars,
        )
        if not all(isinstance(limit, int) and limit > 0 for limit in limits):
            raise ValueError("Os limites devem ser inteiros positivos.")
        optional = (max_record_lines, max_rows, max_index_bytes)
        if not all(limit is None or (isinstance(limit, int) and limit > 0) for limit in optional):
            raise ValueError("Os limites devem ser inteiros positivos.")
        self.path = path
        self.allowed_columns = columns
        self.delimiter = delimiter
        self.encoding = encoding
        self.allow_multiline_records = allow_multiline_records
        self.max_columns = max_columns
        self.max_line_chars = max_line_chars
        self.max_items = max_items
        self.max_uncompressed_bytes = max_uncompressed_bytes
        self.max_record_lines = max_record_lines
        self.max_rows = MAX_ROWS if max_rows is None else max_rows
        self.max_ignored_chars = max_ignored_chars
        self.max_index_bytes = MAX_INDEX_BYTES if max_index_bytes is None else max_index_bytes
        self.max_item_name_chars = max_item_name_chars
        self._record_lines = 0
        self.rows_read = 0
        self.rejected_rows = 0
        self.ignored_columns = set()
        self._started = False

    def rows(self) -> Iterator[tuple[str, dict[str, str]]]:
        """Gera `(nome_do_item, {coluna: valor})` só com as colunas da allowlist."""
        if self._started:
            raise RuntimeError("O leitor é de uso único: rows() só pode ser chamado uma vez.")
        self._started = True
        return self._rows()

    def _rows(self):
        failure = None
        try:
            self._check_index()
            with zipfile.ZipFile(self.path) as zf:
                items = self._csv_items(zf)
                layouts = self._read_layouts(zf, items)
                with_rows = set()
                for info, indices, width in layouts:
                    before = self.rows_read
                    yield from self._read_item(zf, info, indices, width)
                    if self.rows_read > before:
                        # Relê o cabeçalho: guardar os nomes de cada item enche a memória com
                        # cabeçalhos repetidos, que o teto de nomes distintos não conta (P-37).
                        with_rows |= self._read_layout(zf, info)[2]
                # Item sem linha não conta: o cabeçalho pode ter engolido a única linha, e um
                # "nome de coluna" ser o valor dela (P-54).
                self.ignored_columns = with_rows
        except _Rejected as exc:
            failure = exc.reason
        except _FOREIGN_ERRORS as exc:
            failure = type(exc).__name__
        except OSError as exc:
            # O dado corrompido em bzip2 sai como `OSError` puro, sem `errno` (P-40). Com `errno`
            # ou subclasse, sobe como é: falha de disco ou de sistema (na leitura do fim do ZIP,
            # o próprio `zipfile` já a troca por `BadZipFile`).
            if type(exc) is not OSError or exc.errno is not None:
                raise
            failure = type(exc).__name__
        if failure is not None:
            # Fora do `except`: sem __context__ e sem os quadros da falha original.
            raise InvalidFormatError(f"ZIP ou CSV inválido: {failure}.")

    def _check_index(self):
        """Recusa o índice grande ANTES de o `zipfile` lê-lo e criar um objeto por entrada.

        Usa as funções privadas do próprio `zipfile` para saber quantos bytes ele vai ler (zip64
        incluído): um segundo parser poderia discordar dele num arquivo hostil. O valor conferido é
        o DECLARADO no fim do arquivo, então um arquivo corrompido que declare um índice grande é
        recusado aqui. O que `_EndRecData` não reconhecer segue para o `ZipFile`; o que ela mesma
        recusar (zip64 corrompido) sai como `BadZipFile`, o erro de antes.
        """
        opened = isinstance(self.path, str | os.PathLike)
        fp = open(self.path, "rb") if opened else self.path
        try:
            endrec = zipfile._EndRecData(fp)
        except OSError:
            return
        finally:
            if opened:
                fp.close()
        if endrec and endrec[zipfile._ECD_SIZE] > self.max_index_bytes:
            raise _Rejected(f"índice declarado do ZIP com mais de {self.max_index_bytes} bytes")

    def _check_item_name(self, info):
        """Recusa o nome do item acima do teto, antes de ele chegar às linhas gravadas (P-37)."""
        if len(info.filename) > self.max_item_name_chars:
            raise _Rejected(
                f"nome de item do ZIP com mais de {self.max_item_name_chars} caracteres"
            )

    def _check_item_compression(self, info):
        """Recusa método de compressão fora de STORED e DEFLATED antes de descomprimir (P-52)."""
        if info.compress_type not in _ALLOWED_COMPRESSION:
            name = _COMPRESSION_NAMES.get(info.compress_type, f"código {info.compress_type}")
            raise _Rejected(
                f"item do ZIP com método de compressão não aceito: {name} (só STORED e DEFLATED)"
            )

    def _csv_items(self, zf):
        items = [info for info in zf.infolist() if info.filename.lower().endswith(".csv")]
        if not items:
            raise _Rejected("nenhum item CSV no ZIP")
        if len(items) > self.max_items:
            raise _Rejected(f"mais de {self.max_items} itens CSV")
        # Antes dos nomes repetidos: um nome longo demais não chega à mensagem que lista nomes
        # (que não os corta) nem a leitura do item (P-37). Todos os nomes antes de todos os
        # métodos, para a precedência entre nome e método não depender da ordem dos itens no ZIP
        # (entre métodos proibidos, o primeiro item ainda decide); o método vem antes de qualquer
        # leitura do item, para não descomprimir o que será recusado (P-52).
        for info in items:
            self._check_item_name(info)
        for info in items:
            self._check_item_compression(info)
        names = Counter(info.filename for info in items)
        duplicated = sorted(name for name, count in names.items() if count > 1)
        if duplicated:
            listed = duplicated[:_DUPLICATE_NAMES_MAX]
            more = len(duplicated) - len(listed)
            suffix = f" e mais {more}" if more else ""
            raise _Rejected(f"itens com nome repetido: {listed!r}{suffix}")
        if sum(info.file_size for info in items) > self.max_uncompressed_bytes:
            raise _Rejected("tamanho descomprimido declarado acima do limite")
        return items

    def _open_text(self, zf, info):
        # O cabeçalho de um item fica antes do índice. Fora disso (negativa, por um offset mentido
        # no fim do ZIP, ou enorme, no campo zip64) o `zf.open` levantaria `OSError` ou
        # `ValueError`, que não são erros previstos (P-39).
        if not 0 <= info.header_offset < zf.start_dir:
            raise zipfile.BadZipFile
        return io.TextIOWrapper(zf.open(info), encoding=self.encoding, newline="")

    def _lines(self, text):
        """Linhas do item, com teto de caracteres por linha (um `;` repetido é uma bomba)."""
        while True:
            line = text.readline(self.max_line_chars + 1)
            size = len(line)
            if not size:
                return
            if size > self.max_line_chars:
                del line  # o quadro tem a linha inteira; não deixar no traceback
                raise _Rejected(f"linha com mais de {self.max_line_chars} caracteres")
            # O `csv.reader` junta linhas enquanto houver aspas abertas: sem teto por registro,
            # linhas curtas com aspas alternadas viram um registro de milhões de campos.
            self._record_lines += 1
            if self.max_record_lines is not None and self._record_lines > self.max_record_lines:
                del line
                raise _Rejected(f"registro com mais de {self.max_record_lines} linhas")
            # O teto da carga também vale DENTRO do registro (P-35): `rows_read` só recebe o
            # registro pronto. Com os padrões o teto por registro age antes; este vale se ele for
            # desligado (`max_record_lines=None`) ou se `max_rows` for menor.
            if self._record_lines > self.max_rows:
                del line
                raise _Rejected(f"mais de {self.max_rows} linhas")
            yield line

    def _read_layouts(self, zf, items):
        """Valida todos os cabeçalhos antes da 1ª linha e junta as colunas ignoradas."""
        layouts = []
        ignored = set()
        chars = 0
        for info in items:
            indices, width, extra = self._read_layout(zf, info)
            new = extra - ignored
            chars += sum(len(column) for column in new)
            # Recusa aqui, e não no fim: o que passa do teto não chega a se acumular (P-37).
            if chars > self.max_ignored_chars:
                raise _Rejected(
                    f"nomes de colunas ignoradas com mais de {self.max_ignored_chars} caracteres"
                )
            ignored |= new
            layouts.append((info, indices, width))
        self.ignored_columns = ignored
        return layouts

    def _read_layout(self, zf, info):
        """Valida o cabeçalho de um item: (índices das permitidas, largura, colunas ignoradas)."""
        name = repr(info.filename)
        if len(name) > _NAME_MAX:
            # O motivo vem depois do nome, e o registro corta a mensagem em 200 caracteres (P-26).
            name = name[: _NAME_MAX - 3] + "..."
        if info.flag_bits & _ZIP_ENCRYPTED_FLAG:
            raise InvalidFormatError(f"{name}: item protegido por senha.")
        with self._open_text(zf, info) as text:
            # O cabeçalho vai direto como argumento: nenhuma variável local o guarda,
            # porque num arquivo sem cabeçalho a "primeira linha" são dados.
            self._record_lines = 0
            reader = csv.reader(self._lines(text), delimiter=self.delimiter)
            error, payload = self._analyze(next(reader, None))
            # Aspas abertas juntam linhas: o "cabeçalho" leva dados junto (P-54). Vale antes das
            # checagens de coluna, que descreveriam o sintoma. `payload` sai: tem o dado.
            if reader.line_num > 1:
                error, payload = (InvalidFormatError, "cabeçalho em mais de uma linha."), None
        if error is not None:
            raise error[0](f"{name}: {error[1]}")
        return payload

    def _analyze(self, header):
        """Devolve ((ErroClasse, mensagem), None) ou (None, (índices, largura, ignoradas))."""
        if not header:
            return (MissingColumnError, f"item sem cabeçalho; faltam {self.allowed_columns}."), None
        if len(header) > self.max_columns:
            return (InvalidFormatError, f"cabeçalho com mais de {self.max_columns} colunas."), None
        if header[0].startswith(_DECODED_BOMS):
            return (InvalidFormatError, "BOM UTF-8 no início do item; a codificação mudou."), None
        occurrences = Counter(header)
        missing = [column for column in self.allowed_columns if column not in occurrences]
        if missing:
            return (MissingColumnError, f"faltam as colunas {missing}."), None
        duplicated = [column for column in self.allowed_columns if occurrences[column] > 1]
        if duplicated:
            return (DuplicateColumnError, f"colunas repetidas no cabeçalho: {duplicated}."), None
        indices = [(column, header.index(column)) for column in self.allowed_columns]
        return None, (indices, len(header), set(header) - set(self.allowed_columns))

    def _read_item(self, zf, info, indices, width):
        with self._open_text(zf, info) as text:
            self._record_lines = 0
            reader = csv.reader(self._lines(text), delimiter=self.delimiter)
            next(reader, None)  # cabeçalho, já validado
            previous = reader.line_num
            self._record_lines = 0
            for record in reader:
                self._record_lines = 0
                physical = reader.line_num - previous
                previous = reader.line_num
                if not record:
                    continue
                self.rows_read += physical
                if self.rows_read > self.max_rows:
                    raise _Rejected(f"mais de {self.max_rows} linhas")
                multiline = physical > 1 and not self.allow_multiline_records
                # NUL numa coluna guardada: o PostgreSQL o recusa em `jsonb` (P-41).
                if (
                    len(record) != width
                    or multiline
                    or any("\x00" in record[index] for _, index in indices)
                ):
                    self.rejected_rows += physical
                    # Solta já: senão dois registros grandes ficam vivos juntos na memória.
                    record = None
                    continue
                yield info.filename, {column: record[index] for column, index in indices}


def sha256_file(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        while chunk := file.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()
