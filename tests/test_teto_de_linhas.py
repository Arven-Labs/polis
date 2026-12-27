"""Teto de linhas dos leitores de CSV (P-35). Dados sintéticos, sem rede.

`IngestionRun.rows_read` é um `integer`, e o leitor conta também as linhas rejeitadas: um ZIP
hostil de linhas curtas passaria do limite da coluna, e o erro nasceria no fechamento da execução,
fora do `try` da carga. O leitor passa a parar de ler acima de um teto (escolha do dono).
"""

import hashlib
import io
import zipfile
from pathlib import Path

import pytest

from apps.sources import zip_csv
from apps.sources.http_client import DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source
from apps.sources.plain_csv import PlainCsvReader
from apps.sources.zip_csv import InvalidFormatError, ZipCsvReader
from apps.sources.zip_csv_sum import REQUIRED_COLUMNS, ZipCsvSumReader

PERMITIDAS = ["a", "b"]


def _zip(itens):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for nome, linhas in itens.items():
            zf.writestr(nome, "\n".join(["a;b", *linhas]) + "\n")
    buffer.seek(0)
    return buffer


def _linhas(quantas):
    return [f"{numero};x" for numero in range(quantas)]


def _recusa(leitor):
    with pytest.raises(InvalidFormatError) as erro:
        list(leitor.rows())
    return str(erro.value)


def test_o_arquivo_com_exatamente_o_teto_de_linhas_e_lido_inteiro():
    leitor = ZipCsvReader(_zip({"um.csv": _linhas(3)}), PERMITIDAS, max_rows=3)

    assert len(list(leitor.rows())) == 3
    assert leitor.rows_read == 3


def test_uma_linha_acima_do_teto_recusa_o_arquivo_e_para_de_ler():
    leitor = ZipCsvReader(_zip({"um.csv": _linhas(10)}), PERMITIDAS, max_rows=3)

    assert _recusa(leitor) == "ZIP ou CSV inválido: mais de 3 linhas."
    assert leitor.rows_read == 4


def test_o_teto_vale_para_a_soma_dos_itens_do_zip():
    leitor = ZipCsvReader(
        _zip({"um.csv": _linhas(2), "dois.csv": _linhas(2)}), PERMITIDAS, max_rows=3
    )

    assert _recusa(leitor) == "ZIP ou CSV inválido: mais de 3 linhas."


def test_as_linhas_malformadas_tambem_contam_para_o_teto():
    leitor = ZipCsvReader(_zip({"um.csv": ["x"] * 4}), PERMITIDAS, max_rows=3)

    assert _recusa(leitor) == "ZIP ou CSV inválido: mais de 3 linhas."


def test_o_leitor_que_soma_votos_tambem_respeita_o_teto():
    colunas = list(REQUIRED_COLUMNS)
    linha = "01/12/2026;08:31:46;1;6259;100;10;10;Válido"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        texto = "\n".join([";".join(colunas), *[linha] * 4]) + "\n"
        zf.writestr("votos_BRASIL.csv", texto.encode("iso-8859-1"))
    buffer.seek(0)

    leitor = ZipCsvSumReader(buffer, colunas, max_rows=3)

    assert _recusa(leitor) == "ZIP ou CSV inválido: mais de 3 linhas."


def _zip_de_um_registro(colunas, linhas_fisicas):
    """Um só registro que ocupa `linhas_fisicas` linhas: aspas abertas juntam linhas."""
    campo = '"' + "\n" * (linhas_fisicas - 1) + '"'
    registro = ";".join([campo, *["1"] * (len(colunas) - 1)])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        texto = ";".join(colunas) + "\n" + registro + "\n"
        zf.writestr("um_BRASIL.csv", texto.encode("iso-8859-1"))
    buffer.seek(0)
    return buffer


@pytest.mark.parametrize(
    ("classe", "colunas"),
    [(ZipCsvReader, PERMITIDAS), (ZipCsvSumReader, list(REQUIRED_COLUMNS))],
    ids=["zip_csv", "soma"],
)
@pytest.mark.parametrize("linhas_fisicas", [4, 100_000])
def test_um_so_registro_acima_do_teto_para_antes_de_ser_contado(classe, colunas, linhas_fisicas):
    """O contador não pode receber o tamanho do registro inteiro: é ele que estoura o banco."""
    leitor = classe(_zip_de_um_registro(colunas, linhas_fisicas), colunas, max_rows=3)

    assert _recusa(leitor) == "ZIP ou CSV inválido: mais de 3 linhas."
    assert leitor.rows_read == 0


def test_um_registro_com_exatamente_o_teto_de_linhas_e_lido():
    leitor = ZipCsvReader(
        _zip_de_um_registro(PERMITIDAS, 3),
        PERMITIDAS,
        max_rows=3,
        allow_multiline_records=True,
    )

    assert len(list(leitor.rows())) == 1
    assert leitor.rows_read == 3


def test_os_cabecalhos_dos_itens_nao_se_acumulam_no_teto():
    leitor = ZipCsvReader(_zip({"um.csv": [], "dois.csv": []}), PERMITIDAS, max_rows=1)

    assert list(leitor.rows()) == []


def test_o_leitor_que_soma_votos_usa_o_teto_padrao(monkeypatch):
    monkeypatch.setattr(zip_csv, "MAX_ROWS", 3)
    colunas = list(REQUIRED_COLUMNS)

    leitor = ZipCsvSumReader(_zip_de_um_registro(colunas, 4), colunas)

    assert _recusa(leitor) == "ZIP ou CSV inválido: mais de 3 linhas."


def test_o_csv_solto_respeita_o_teto_padrao(tmp_path, monkeypatch):
    monkeypatch.setattr(zip_csv, "MAX_ROWS", 3)
    arquivo = tmp_path / "a.csv"
    arquivo.write_text("\n".join(["a;b", *_linhas(4)]) + "\n", encoding="utf-8")

    leitor = PlainCsvReader(arquivo, PERMITIDAS)

    assert _recusa(leitor) == "CSV inválido: mais de 3 linhas."


def test_o_teto_padrao_e_de_50_milhoes_de_linhas():
    leitor = ZipCsvReader(_zip({"um.csv": _linhas(1)}), PERMITIDAS)

    assert leitor.max_rows == 50_000_000


@pytest.mark.parametrize("teto", [0, -1, 2.5, "3"], ids=["zero", "negativo", "fracao", "texto"])
def test_o_teto_que_nao_e_inteiro_positivo_e_recusado(teto):
    with pytest.raises(ValueError, match="inteiros positivos"):
        ZipCsvReader(_zip({"um.csv": []}), PERMITIDAS, max_rows=teto)


# --- Na carga ---

COLUNAS = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]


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


def _corpo(quantas):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        linhas = [f"{numero};ANA" for numero in range(quantas)]
        zf.writestr("cand_AC.csv", "\n".join([";".join(COLUNAS), *linhas]) + "\n")
    return buffer.getvalue()


@pytest.mark.django_db
def test_a_carga_acima_do_teto_falha_como_esquema_e_nao_grava_linhas(monkeypatch):
    monkeypatch.setattr(zip_csv, "MAX_ROWS", 2)

    run = ingest(_conjunto(), Cliente(_corpo(5)), batch_size=1)

    run.refresh_from_db()
    assert (run.state, run.error_code) == (IngestionRun.State.FAILED, "schema")
    assert run.error_detail == "ZIP ou CSV inválido: mais de 2 linhas."
    assert (run.rows_read, run.rows_loaded) == (3, 0)
    assert not RawRecord.objects.exists()
