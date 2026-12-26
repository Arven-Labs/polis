"""Nome de coluna com NUL na fonte (P-33). Dados sintéticos, sem rede.

O PostgreSQL recusa NUL em texto. A carga que falha grava os nomes das colunas ignoradas na
execução, e o `DataError` escapava do `ingest`: o agendador só captura `ValueError` e
`IngestionError`, então a volta inteira caía.
"""

import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from django.db import DataError

from apps.sources import scheduling
from apps.sources.http_client import DownloadResult
from apps.sources.ingestion import IngestionError, ingest
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

NOW = datetime(2026, 11, 14, 12, 0, tzinfo=UTC)
ZIP_COLUNAS = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]
COM_NUL = "ex\x00tra"
FALHAS = ("linha_malformada", "esquema_csv", "esquema_json")


def _zip(linhas, extra=COM_NUL):
    cabecalho = ";".join([*ZIP_COLUNAS, extra])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("cand_AC.csv", "\n".join([cabecalho, *linhas]) + "\n")
    return buffer.getvalue()


def _corpo(caso):
    if caso == "linha_malformada":
        return _zip(["1;ANA;x", "2;BIA"])
    if caso == "esquema_csv":
        # O cabeçalho passa; a linha estoura o teto de caracteres e o leitor recusa o arquivo.
        return _zip(["1;ANA;x", "2;" + "B" * 200_001 + ";x"])
    if caso == "esquema_json":
        # O 2º item não tem `nome`, depois de o 1º já ter registrado a chave com NUL.
        return json.dumps({"dados": [{"id": 1, "nome": "ANA", COM_NUL: "x"}, {"id": 2}]}).encode()
    return _zip(["1;ANA;x"])


class Cliente:
    def __init__(self, por_url, etag=""):
        self.por_url = por_url
        self.etag = etag

    def download(self, url, destination, *, max_bytes=None):
        dados = next(corpo for trecho, corpo in self.por_url.items() if trecho in url)
        Path(destination).write_bytes(dados)
        return DownloadResult(
            path=Path(destination),
            sha256=hashlib.sha256(dados).hexdigest(),
            size_bytes=len(dados),
            etag=self.etag,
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


def _conjunto(fonte, caso, slug="cand"):
    json_ = caso == "esquema_json"
    return Dataset.objects.create(
        source=fonte,
        slug=slug,
        name=f"Conjunto {slug}",
        url=f"https://example.org/{slug}",
        format=Dataset.Format.JSON if json_ else Dataset.Format.ZIP_CSV,
        enabled=True,
        allowed_columns=["id", "nome"] if json_ else ZIP_COLUNAS,
        license_basis=Dataset.LicenseBasis.OWNER_DECISION,
        license_justification="Decisão do dono de teste.",
        schedule_interval_hours=24,
        earliest_hour_utc=0,
        next_collection_at=NOW - timedelta(hours=1),
    )


@pytest.mark.parametrize("caso", FALHAS)
def test_a_carga_que_falha_com_nome_de_coluna_com_nul_fecha_a_execucao(fonte, caso):
    conjunto = _conjunto(fonte, caso)

    run = ingest(conjunto, Cliente({"/cand": _corpo(caso)}))

    run.refresh_from_db()
    assert run.state == IngestionRun.State.FAILED
    assert run.finished_at is not None


@pytest.mark.parametrize("caso", FALHAS)
def test_a_volta_do_agendador_segue_para_o_proximo_conjunto(fonte, caso):
    _conjunto(fonte, caso, slug="a-ruim")
    _conjunto(fonte, "linha_malformada", slug="b-outro")
    cliente = Cliente({"/a-ruim": _corpo(caso), "/b-outro": _corpo("sucesso")})

    resultado = scheduling.collect_due(cliente, now=NOW)

    assert [linha.split(":")[0] for linha in resultado.lines] == ["fonte/a-ruim", "fonte/b-outro"]


# --- Medições da etapa 0 (P-33): saem ou mudam no commit da correção ------------------------------


def test_medicao_a_carga_sem_falha_com_nul_hoje_vira_erro_inesperado(fonte):
    conjunto = _conjunto(fonte, "sucesso")

    with pytest.raises(IngestionError):
        ingest(conjunto, Cliente({"/cand": _corpo("sucesso")}))

    run = IngestionRun.objects.get()
    assert (run.state, run.error_code, run.rows_read) == ("failed", "other", 0)


def test_medicao_etag_acima_de_200_caracteres_hoje_escapa_do_ingest(fonte):
    conjunto = _conjunto(fonte, "sucesso")
    # Sem NUL no cabeçalho: só o ETag está fora do que o banco aceita.
    cliente = Cliente({"/cand": _zip(["1;ANA;x"], extra="extra")}, etag="e" * 201)

    with pytest.raises(DataError):
        ingest(conjunto, cliente)
