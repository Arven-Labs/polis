"""Item do ZIP fora do lugar (posição negativa ou além do índice) falha como corrompido (P-39).

Um fim de ZIP que declara o índice mais adiante do que ele está dá posição negativa, e o campo
zip64 pode declarar uma posição enorme: a leitura levantava um erro fora dos previstos. Sem rede.
"""

import hashlib
import io
import struct
import zipfile
from pathlib import Path

import pytest

from apps.sources.http_client import DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source
from apps.sources.zip_csv import InvalidFormatError, ZipCsvReader
from apps.sources.zip_csv_sum import REQUIRED_COLUMNS, ZipCsvSumReader

COLUNAS = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]
RECUSA = "ZIP ou CSV inválido: BadZipFile."


def _zip(colunas=COLUNAS):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        texto = ";".join(colunas) + "\n" + ";".join(["1"] * len(colunas)) + "\n"
        zf.writestr("cand_BRASIL.csv", texto.encode("iso-8859-1"))
    return buffer.getvalue()


def _adiantado(corpo, quanto=50):
    """Declara no fim do ZIP um offset do índice `quanto` bytes maior que o real."""
    corpo = bytearray(corpo)
    campo = corpo.rindex(b"PK\x05\x06") + 16
    real = struct.unpack("<L", corpo[campo : campo + 4])[0]
    corpo[campo : campo + 4] = struct.pack("<L", real + quanto)
    return bytes(corpo)


def _recusado(origem, leitor=ZipCsvReader, colunas=COLUNAS):
    with pytest.raises(InvalidFormatError) as erro:
        list(leitor(origem, colunas).rows())
    return str(erro.value)


def _na_posicao(posicao):
    """O índice (campo zip64) declara o item em `posicao`."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("cand_BRASIL.csv", ";".join(COLUNAS) + "\n1;1\n")
        zf.filelist[0].header_offset = posicao
    return buffer.getvalue()


@pytest.mark.parametrize("quanto", [1, 50])
def test_posicao_negativa_lendo_de_arquivo(tmp_path, quanto):
    caminho = tmp_path / "um.zip"
    caminho.write_bytes(_adiantado(_zip(), quanto))

    assert _recusado(caminho) == RECUSA


@pytest.mark.parametrize("posicao", [2**62, 2**63 - 1, 2**63])
def test_posicao_enorme_lendo_de_arquivo(tmp_path, posicao):
    caminho = tmp_path / "um.zip"
    caminho.write_bytes(_na_posicao(posicao))

    assert _recusado(caminho) == RECUSA


def test_zip_comum_sem_bytes_antes_carrega():
    assert len(list(ZipCsvReader(io.BytesIO(_zip()), COLUNAS).rows())) == 1


def test_posicao_negativa_lendo_de_memoria():
    assert _recusado(io.BytesIO(_adiantado(_zip()))) == RECUSA


def test_posicao_negativa_no_leitor_de_soma():
    corpo = io.BytesIO(_adiantado(_zip(REQUIRED_COLUMNS)))

    assert _recusado(corpo, ZipCsvSumReader, list(REQUIRED_COLUMNS)) == RECUSA


def test_zip_com_bytes_antes_do_comeco_continua_valido():
    origem = io.BytesIO(b"x" * 100 + _zip())

    assert len(list(ZipCsvReader(origem, COLUNAS).rows())) == 1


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


def _conjunto():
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
        format=Dataset.Format.ZIP_CSV,
        enabled=True,
        allowed_columns=COLUNAS,
        license_basis=Dataset.LicenseBasis.OWNER_DECISION,
        license_justification="Decisão do dono de teste.",
        schedule_interval_hours=24,
        earliest_hour_utc=0,
    )


@pytest.mark.django_db
def test_a_carga_com_posicao_negativa_falha_como_esquema():
    run = ingest(_conjunto(), Cliente(_adiantado(_zip())))

    run.refresh_from_db()
    assert (run.state, run.error_code) == (IngestionRun.State.FAILED, "schema")
    assert run.error_detail == RECUSA
    assert not RawRecord.objects.exists()
