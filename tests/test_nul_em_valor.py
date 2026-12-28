"""Valor com o caractere NUL vira linha rejeitada (P-41). Sem rede.

O PostgreSQL não guarda NUL em `jsonb`: sem a recusa no leitor, a gravação falhava e a carga
terminava como `other`, sem motivo.
"""

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from apps.sources.http_client import DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.json_list import JsonListReader
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source
from apps.sources.plain_csv import PlainCsvReader
from apps.sources.zip_csv import ZipCsvReader

COLUNAS = ["id", "nome"]
NUL = "a\x00b"


def _csv(*linhas, colunas=COLUNAS):
    return "".join(";".join(linha) + "\n" for linha in [colunas, *linhas])


def _zip(texto):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("dados.csv", texto.encode("iso-8859-1"))
    return buffer.getvalue()


def _json(*itens):
    return json.dumps({"dados": list(itens)}).encode()


def _lido(leitor):
    linhas = [values for _, values in leitor.rows()]
    return linhas, leitor.rows_read, leitor.rejected_rows


ACEITA = {"id": "2", "nome": "b"}


@pytest.mark.parametrize("valor", [NUL, "\x00"], ids=["no_meio", "sozinho"])
@pytest.mark.parametrize("coluna", ["nome", "id"])
def test_nul_numa_linha_de_zip(coluna, valor):
    ruim = {"fora": "x", "nome": "a", "id": "1", coluna: valor}
    corpo = io.BytesIO(_zip(_csv(list(ruim.values()), ["x", "b", "2"], colunas=list(ruim))))

    assert _lido(ZipCsvReader(corpo, COLUNAS)) == ([ACEITA], 2, 1)


def test_nul_numa_linha_de_csv_solto(tmp_path):
    caminho = tmp_path / "um.csv"
    caminho.write_bytes(_csv(["1", NUL], ["2", "b"]).encode("utf-8"))

    leitor = PlainCsvReader(caminho, COLUNAS, allow_multiline_records=True)

    assert _lido(leitor) == ([ACEITA], 2, 1)


def test_nul_num_item_de_json(tmp_path):
    caminho = tmp_path / "um.json"
    caminho.write_bytes(_json({"id": "1", "nome": NUL}, {"id": "2", "nome": "b"}))

    assert _lido(JsonListReader(caminho, COLUNAS)) == ([ACEITA], 2, 1)


def test_nul_em_coluna_ignorada_continua_aceito():
    # A ignorada vem antes das permitidas: a checagem é pelo nome, não pela posição.
    texto = _csv([NUL, "b", "2"], colunas=["fora", "nome", "id"])

    assert _lido(ZipCsvReader(io.BytesIO(_zip(texto)), COLUNAS)) == ([ACEITA], 1, 0)


def test_nul_em_campo_ignorado_do_json_continua_aceito(tmp_path):
    caminho = tmp_path / "um.json"
    caminho.write_bytes(_json({"id": "2", "nome": "b", "fora": NUL}))

    assert _lido(JsonListReader(caminho, COLUNAS)) == ([ACEITA], 1, 0)


class Cliente:
    def __init__(self, corpo):
        self.corpo = corpo

    def download(self, url, destination, *, max_bytes=None):
        Path(destination).write_bytes(self.corpo)
        return DownloadResult(
            path=Path(destination),
            sha256=hashlib.sha256(self.corpo).hexdigest(),
            size_bytes=len(self.corpo),
            etag="",
            last_modified="",
        )


def _conjunto(formato):
    fonte = Source.objects.create(
        slug="fonte",
        name="Fonte de teste",
        institution="Instituição",
        official_url="https://example.org",
        access_type=Source.AccessType.DOWNLOAD,
        status=Source.Status.INTEGRATING,
    )
    return Dataset.objects.create(
        source=fonte,
        slug="cand",
        name="Conjunto",
        url="https://example.org/cand",
        format=formato,
        enabled=True,
        allowed_columns=COLUNAS,
        license_basis=Dataset.LicenseBasis.OWNER_DECISION,
        license_justification="Decisão do dono de teste.",
        schedule_interval_hours=24,
        earliest_hour_utc=0,
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("formato", "corpo"),
    [
        (Dataset.Format.ZIP_CSV, _zip(_csv(["1", NUL], ["2", "b"]))),
        (Dataset.Format.JSON, _json({"id": "1", "nome": NUL}, {"id": "2", "nome": "b"})),
        (Dataset.Format.CSV, _csv(["1", NUL], ["2", "b"]).encode("utf-8")),
    ],
    ids=["zip", "json", "csv"],
)
def test_a_carga_com_nul_falha_como_linha_malformada(formato, corpo):
    run = ingest(_conjunto(formato), Cliente(corpo))

    run.refresh_from_db()
    assert (run.state, run.error_code) == (IngestionRun.State.FAILED, "malformed_row")
    assert run.error_detail == "1 linha(s) rejeitada(s)"
    assert not RawRecord.objects.exists()
