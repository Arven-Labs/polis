"""Leitor de ZIP de CSV que soma os votos por candidato e turno (ADR 0039).

ESQUELETO (testes primeiro): a interface existe e não devolve nada; a soma vem depois dos testes.
"""

from apps.sources.zip_csv import ZipCsvReader

ITEM_SUFFIX = "_BRASIL.csv"


class ZipCsvSumReader(ZipCsvReader):
    def rows(self):
        return iter(())
