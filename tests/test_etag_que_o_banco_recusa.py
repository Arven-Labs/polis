"""ETag da fonte que o banco recusa (P-34). Dados sintéticos, sem rede.

`IngestionRun.etag` aceita 200 caracteres e o PostgreSQL recusa NUL. O erro nascia no fechamento
da execução e escapava do `ingest`: o agendador só captura `ValueError` e `IngestionError`, então a
volta inteira caía. O ETag que não cabe vira texto vazio (escolha do dono).
"""

import hashlib
import io
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apps.sources import scheduling
from apps.sources.http_client import DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

NOW = datetime(2026, 11, 14, 12, 0, tzinfo=UTC)
COLUNAS = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]
ETAGS_RECUSADOS = [
    pytest.param('"' + "a" * 199 + '"', id="201_caracteres"),
    pytest.param('"ab\x00c"', id="com_nul"),
]


def _zip(linhas):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("cand_AC.csv", "\n".join([";".join(COLUNAS), *linhas]) + "\n")
    return buffer.getvalue()


BOM = _zip(["1;ANA"])
MALFORMADO = _zip(["1;ANA", "2"])


class Cliente:
    """Devolve, por trecho do endereço, o corpo e o ETag."""

    def __init__(self, por_url):
        self.por_url = por_url

    def download(self, url, destination, *, max_bytes=None):
        corpo, etag = next(valor for trecho, valor in self.por_url.items() if trecho in url)
        Path(destination).write_bytes(corpo)
        return DownloadResult(
            path=Path(destination),
            sha256=hashlib.sha256(corpo).hexdigest(),
            size_bytes=len(corpo),
            etag=etag,
            last_modified="",
        )


@pytest.fixture
def fonte():
    return Source.objects.create(
        slug="fonte",
        name="Fonte de teste",
        institution="Instituição",
        official_url="https://example.org",
        access_type=Source.AccessType.DOWNLOAD,
        status=Source.Status.INTEGRATING,
    )


def _conjunto(fonte, slug="cand"):
    return Dataset.objects.create(
        source=fonte,
        slug=slug,
        name=f"Conjunto {slug}",
        url=f"https://example.org/{slug}",
        format=Dataset.Format.ZIP_CSV,
        enabled=True,
        allowed_columns=COLUNAS,
        license_basis=Dataset.LicenseBasis.OWNER_DECISION,
        license_justification="Decisão do dono de teste.",
        schedule_interval_hours=24,
        earliest_hour_utc=0,
        next_collection_at=NOW - timedelta(hours=1),
    )


def _carregar(conjunto, corpo, etag):
    run = ingest(conjunto, Cliente({"/cand": (corpo, etag)}))
    run.refresh_from_db()
    return run


@pytest.mark.parametrize("etag", ETAGS_RECUSADOS)
def test_a_carga_boa_com_etag_que_o_banco_recusa_termina_com_o_etag_vazio(fonte, etag):
    run = _carregar(_conjunto(fonte), BOM, etag)

    assert (run.state, run.error_code, run.rows_loaded) == ("succeeded", "", 1)
    assert run.etag == ""


@pytest.mark.parametrize("etag", ETAGS_RECUSADOS)
def test_a_volta_do_agendador_segue_depois_do_etag_que_o_banco_recusa(fonte, etag):
    _conjunto(fonte, slug="a-ruim")
    _conjunto(fonte, slug="b-outro")
    cliente = Cliente({"/a-ruim": (BOM, etag), "/b-outro": (BOM, '"ok"')})

    resultado = scheduling.collect_due(cliente, now=NOW)

    assert [linha.split(", próxima")[0] for linha in resultado.lines] == [
        "fonte/a-ruim: succeeded, erro -",
        "fonte/b-outro: succeeded, erro -",
    ]
    assert resultado.unexpected == 0


@pytest.mark.parametrize("etag", ETAGS_RECUSADOS)
def test_a_carga_que_falha_com_etag_que_o_banco_recusa_fecha_a_execucao(fonte, etag):
    run = _carregar(_conjunto(fonte), MALFORMADO, etag)

    assert (run.state, run.error_code) == (IngestionRun.State.FAILED, "malformed_row")
    assert run.finished_at is not None
    assert run.etag == ""


@pytest.mark.parametrize("etag", ETAGS_RECUSADOS)
def test_o_mesmo_arquivo_com_etag_que_o_banco_recusa_fecha_com_sucesso(fonte, etag):
    conjunto = _conjunto(fonte)
    primeira = _carregar(conjunto, BOM, '"ok"')
    assert primeira.state == "succeeded"

    segunda = _carregar(conjunto, BOM, etag)

    assert (segunda.state, segunda.error_code, segunda.rows_loaded) == ("succeeded", "", 0)
    assert segunda.etag == ""


@pytest.mark.parametrize("letra", ["a", "é"], ids=["ascii", "acentuado"])
def test_o_etag_de_200_caracteres_e_gravado_inteiro(fonte, letra):
    """O campo conta caracteres, não bytes: 198 letras acentuadas são 398 bytes e cabem."""
    etag = '"' + letra * 198 + '"'
    assert len(etag) == 200

    run = _carregar(_conjunto(fonte), BOM, etag)

    assert run.etag == etag
