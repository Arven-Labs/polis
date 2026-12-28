"""O lote da ingestão também fecha por tamanho (P-37, caminho 3). Dados sintéticos, sem rede.

Contando só linhas, uma fonte com linhas enormes deixava o lote inteiro em memória e o mandava num
`INSERT` só.
"""

import hashlib
import io
import zipfile
from pathlib import Path

import pytest

from apps.sources import ingestion
from apps.sources.http_client import DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

COLUNAS = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]
ITEM = "cand.csv"
# Tamanho de cada linha abaixo: o nome do item (8), o SQ (1) e o nome (4).
LINHA = 13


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


def _corpo(quantas, nome="AAAA", item=ITEM):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        linhas = [f"{numero};{nome}" for numero in range(quantas)]
        texto = "\n".join([";".join(COLUNAS), *linhas]) + "\n"
        zf.writestr(item, texto.encode("iso-8859-1"))
    return buffer.getvalue()


@pytest.fixture
def lotes(monkeypatch):
    """Os tamanhos dos lotes gravados, na ordem."""
    tamanhos = []
    original = RawRecord.objects.bulk_create

    def espiao(objetos, *args, **kwargs):
        tamanhos.append(len(objetos))
        return original(objetos, *args, **kwargs)

    monkeypatch.setattr(RawRecord.objects, "bulk_create", espiao)
    return tamanhos


def _carrega(corpo, **opcoes):
    run = ingest(_conjunto(), Cliente(corpo), **opcoes)
    run.refresh_from_db()
    assert run.state == IngestionRun.State.SUCCEEDED, run.error_detail
    return run


@pytest.mark.django_db
def test_o_lote_fecha_ao_passar_do_tamanho(monkeypatch, lotes):
    monkeypatch.setattr(ingestion, "BATCH_CHARS", LINHA + 1)

    _carrega(_corpo(5))

    assert lotes == [2, 2, 1]


@pytest.mark.django_db
def test_o_lote_fecha_ao_chegar_exatamente_no_teto(monkeypatch, lotes):
    monkeypatch.setattr(ingestion, "BATCH_CHARS", 2 * LINHA)

    _carrega(_corpo(5))

    assert lotes == [2, 2, 1]


@pytest.mark.django_db
def test_a_soma_recomeca_depois_de_cada_lote(monkeypatch, lotes):
    monkeypatch.setattr(ingestion, "BATCH_CHARS", 2 * LINHA)

    _carrega(_corpo(6))

    assert lotes == [2, 2, 2]


@pytest.mark.django_db
def test_o_tamanho_conta_caracteres_e_nao_bytes(monkeypatch, lotes):
    monkeypatch.setattr(ingestion, "BATCH_CHARS", LINHA + 1)

    _carrega(_corpo(5, nome="éééé"))

    assert lotes == [2, 2, 1]


@pytest.mark.django_db
def test_a_soma_recomeca_tambem_quando_o_lote_fecha_por_linhas(monkeypatch, lotes):
    monkeypatch.setattr(ingestion, "BATCH_CHARS", 3 * LINHA)

    _carrega(_corpo(6), batch_size=2)

    assert lotes == [2, 2, 2]


@pytest.mark.django_db
def test_o_nome_do_item_conta_no_tamanho(monkeypatch, lotes):
    monkeypatch.setattr(ingestion, "BATCH_CHARS", 100)

    _carrega(_corpo(3, item="i" * 96 + ".csv"))

    assert lotes == [1, 1, 1]


@pytest.mark.django_db
def test_linhas_pequenas_seguem_divididas_por_numero_de_linhas(lotes):
    _carrega(_corpo(5), batch_size=2)

    assert lotes == [2, 2, 1]


@pytest.mark.django_db
def test_todos_os_lotes_sao_gravados_e_contados(monkeypatch, lotes):
    monkeypatch.setattr(ingestion, "BATCH_CHARS", LINHA + 1)

    run = _carrega(_corpo(5))

    assert run.rows_loaded == 5
    assert RawRecord.objects.filter(run=run).count() == 5


@pytest.mark.django_db
def test_o_teto_padrao_e_de_5_milhoes_de_caracteres(lotes):
    # Cada linha soma 100.000 caracteres (8 do item, 1 do SQ): a 50ª chega a 5.000.000.
    _carrega(_corpo_de_51_linhas())

    assert lotes == [50, 1]


def _corpo_de_51_linhas():
    """51 linhas de 100.000 caracteres cada; o SQ tem sempre 1 dígito."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        linha = "1;" + "A" * 99_991
        zf.writestr(ITEM, "\n".join([";".join(COLUNAS), *[linha] * 51]) + "\n")
    return buffer.getvalue()
