"""Limite de linhas por registro nos leitores de ZIP (P-36). Dados sintéticos, sem rede.

Aspas abertas juntam linhas num só registro, e um arquivo pequeno e hostil encheria a memória.
O CSV solto já limita o registro a 100 linhas (ADR 0031); os leitores de ZIP passam a fazer igual.
"""

import hashlib
import io
import tracemalloc
import zipfile
from pathlib import Path

import pytest

from apps.sources.http_client import DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source
from apps.sources.plain_csv import PlainCsvReader
from apps.sources.zip_csv import InvalidFormatError, ZipCsvReader
from apps.sources.zip_csv_sum import REQUIRED_COLUMNS, ZipCsvSumReader

COLUNAS = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]
RECUSA = "ZIP ou CSV inválido: registro com mais de 100 linhas."


def _zip(colunas, corpo):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        texto = ";".join(colunas) + "\n" + corpo
        zf.writestr("um_BRASIL.csv", texto.encode("iso-8859-1"))
    buffer.seek(0)
    return buffer


def _registro(colunas, linhas_fisicas):
    """Um só registro que ocupa `linhas_fisicas` linhas."""
    campo = '"' + "\n" * (linhas_fisicas - 1) + '"'
    return ";".join([campo, *["1"] * (len(colunas) - 1)]) + "\n"


def test_um_registro_de_100_linhas_segue_contado_como_linhas_rejeitadas():
    leitor = ZipCsvReader(_zip(COLUNAS, _registro(COLUNAS, 100)), COLUNAS)

    assert list(leitor.rows()) == []
    assert (leitor.rows_read, leitor.rejected_rows) == (100, 100)


@pytest.mark.parametrize(
    ("classe", "colunas"),
    [(ZipCsvReader, COLUNAS), (ZipCsvSumReader, list(REQUIRED_COLUMNS))],
    ids=["zip_csv", "soma"],
)
def test_um_registro_de_101_linhas_recusa_o_arquivo(classe, colunas):
    leitor = classe(_zip(colunas, _registro(colunas, 101)), colunas)

    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())

    assert str(erro.value) == RECUSA
    assert leitor.rows_read == 0


def test_um_cabecalho_de_101_linhas_recusa_o_arquivo():
    extra = '"' + "\n" * 100 + '"'
    leitor = ZipCsvReader(_zip([*COLUNAS, extra], ""), COLUNAS)

    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())

    assert str(erro.value) == RECUSA


def test_um_cabecalho_de_100_linhas_cabe_no_teto_e_e_recusado_por_ter_mais_de_uma():
    extra = '"' + "\n" * 99 + '"'
    leitor = ZipCsvReader(_zip([*COLUNAS, extra], ""), COLUNAS)

    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())

    assert str(erro.value) == "'um_BRASIL.csv': cabeçalho em mais de uma linha."


def test_o_csv_solto_recusa_o_registro_de_101_linhas_pelo_padrao(tmp_path):
    arquivo = tmp_path / "a.csv"
    arquivo.write_text(";".join(COLUNAS) + "\n" + _registro(COLUNAS, 101), encoding="utf-8")
    leitor = PlainCsvReader(arquivo, COLUNAS, allow_multiline_records=True)

    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())

    assert str(erro.value) == "CSV inválido: registro com mais de 100 linhas."


def _registro_pesado():
    """10 linhas de campos de 2 letras acentuadas: cada campo é um objeto, ~270 mil por registro."""
    # Cada linha termina abrindo aspas e a seguinte as fecha: é um registro só.
    return ("éé;" * 30_000 + '"\n";') * 9 + "1\n"


def _pico_de_memoria(registros):
    leitor = ZipCsvReader(_zip(COLUNAS, _registro_pesado() * registros), COLUNAS)
    tracemalloc.start()
    try:
        assert list(leitor.rows()) == []
        pico = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert leitor.rejected_rows == 10 * registros
    return pico


def test_o_registro_rejeitado_e_solto_antes_de_ler_o_seguinte():
    """Sem soltar, dois registros grandes ficam vivos juntos e o pico quase dobra."""
    um = _pico_de_memoria(1)

    assert _pico_de_memoria(3) < um * 1.4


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


@pytest.mark.django_db
def test_a_carga_com_registro_de_101_linhas_falha_como_esquema():
    fonte = Source.objects.create(
        slug="fonte",
        name="Fonte de teste",
        institution="Instituição",
        official_url="https://example.org",
        access_type=Source.AccessType.DOWNLOAD,
        status=Source.Status.INTEGRATING,
    )
    conjunto = Dataset.objects.create(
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
    corpo = _zip(COLUNAS, "1;ANA\n" + _registro(COLUNAS, 101)).getvalue()

    run = ingest(conjunto, Cliente(corpo), batch_size=1)

    run.refresh_from_db()
    assert (run.state, run.error_code) == (IngestionRun.State.FAILED, "schema")
    assert run.error_detail == RECUSA
    assert (run.rows_read, run.rows_loaded) == (1, 0)
    assert not RawRecord.objects.exists()
