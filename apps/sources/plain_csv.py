"""Leitor de CSV simples (fora de ZIP) em fluxo, com allowlist de colunas (ADR 0005, ADR 0031).

É o `ZipCsvReader` com a fonte dos bytes trocada: em vez de itens de um ZIP, lê um arquivo.
Tudo o mais é herdado e vale igual: leitura pelo NOME da coluna, só a allowlist sai, falha fechada
se uma coluna permitida faltar ou se repetir, coluna nova só é ignorada (e registrada se o
arquivo tiver linhas), cabeçalho de mais de uma linha física é recusado, linha de
largura errada ou com NUL numa coluna permitida é rejeitada e contada, e nenhuma mensagem de erro
cita valor de linha. Arquivo só com cabeçalho sai com `rows_read == 0`; a ingestão recusa essa
carga como esquema (P-55).
A exceção é `max_ignored_chars`: há um cabeçalho só, nada se acumula, e o teto não é conferido.

O que muda para os arquivos anuais da Câmara (medidos em 2026-11-24):
- UTF-8 com BOM por padrão (`utf-8-sig` lê com ou sem BOM);
- `allow_multiline_records` existe porque `votacoes` tem registros em mais de uma linha física, e
  `max_record_lines` (padrão 100; o maior registro real ocupa 13) limita o quanto um registro
  aceito pode juntar, porque o `csv.reader` junta linhas enquanto houver aspas abertas;
- `max_bytes` (padrão 100 MB; o maior arquivo real foi 58 MB) recusa a carga antes de ler. A
  ingestão passa o mesmo valor ao `download` do cliente HTTP, que recusa antes: este teto é a
  segunda barreira, para o arquivo que chegar ao leitor por outro caminho;
- só arquivo regular: diretório, FIFO e dispositivo são recusados.

Erro de sistema (`OSError`: arquivo sumiu, disco, permissão) não é "CSV inválido" e sobe como no
leitor de ZIP (lá, o `OSError` com `errno` ou subclasse), para o `ingest` registrá-lo como erro
inesperado.

Usa `_open_text`, `_read_layout` e `_read_item` do `ZipCsvReader` com um item de mentira (só
`filename` e `flag_bits`), porque esses métodos só tocam o ZIP para abrir o item. Se o
`ZipCsvReader` mudar esse contrato, os testes de `tests/test_plain_csv.py` pegam.
"""

import io
import os
import stat
from pathlib import Path
from types import SimpleNamespace

from .zip_csv import (
    _FOREIGN_ERRORS,
    MAX_RECORD_LINES,
    InvalidFormatError,
    ZipCsvReader,
    _Rejected,
)

MAX_BYTES = 100 * 1024**2


class PlainCsvReader(ZipCsvReader):
    def __init__(
        self,
        path,
        allowed_columns,
        *,
        encoding="utf-8-sig",
        delimiter=";",
        allow_multiline_records=False,
        max_bytes=MAX_BYTES,
        max_record_lines=MAX_RECORD_LINES,
        max_columns=1_000,
        max_line_chars=200_000,
    ):
        super().__init__(
            path,
            allowed_columns,
            delimiter=delimiter,
            encoding=encoding,
            allow_multiline_records=allow_multiline_records,
            max_columns=max_columns,
            max_line_chars=max_line_chars,
            max_uncompressed_bytes=max_bytes,
            max_record_lines=max_record_lines,
        )

    def _rows(self):
        failure = None
        try:
            file_status = os.stat(self.path)
            if not stat.S_ISREG(file_status.st_mode):
                raise _Rejected("não é um arquivo regular")
            if file_status.st_size > self.max_uncompressed_bytes:
                raise _Rejected("arquivo acima do limite de bytes")
            item = SimpleNamespace(filename=Path(self.path).name, flag_bits=0)
            indices, width, self.ignored_columns = self._read_layout(None, item)
            yield from self._read_item(None, item, indices, width)
            if not self.rows_read:
                self.ignored_columns = set()  # como no ZIP: sem linha, sem nomes (P-54)
        except _Rejected as exc:
            failure = exc.reason
        except _FOREIGN_ERRORS as exc:
            failure = type(exc).__name__
        if failure is not None:
            # Fora do `except`: sem __context__ e sem os quadros da falha original.
            raise InvalidFormatError(f"CSV inválido: {failure}.")

    def _open_text(self, zf, info):
        return io.TextIOWrapper(open(self.path, "rb"), encoding=self.encoding, newline="")
