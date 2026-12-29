"""Nome de coluna com NUL na fonte (P-33). Dados sintéticos, sem rede.

O PostgreSQL recusa NUL em texto. A carga que falha grava os nomes das colunas ignoradas na
execução, e o `DataError` escapava do `ingest`: o agendador só captura `ValueError` e
`IngestionError`, então a volta inteira caía. O NUL vira `?` no nome gravado (escolha do dono).
"""

import hashlib
import io
import json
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
    codigo = "malformed_row" if caso == "linha_malformada" else "schema"
    # Erro de formato do CSV não grava nomes: o cabeçalho pode estar corrompido (P-53).
    nomes = [] if caso == "esquema_csv" else ["ex?tra"]
    assert (run.error_code, run.dropped_columns) == (codigo, nomes)


@pytest.mark.parametrize("caso", FALHAS)
def test_a_volta_do_agendador_segue_para_o_proximo_conjunto(fonte, caso):
    _conjunto(fonte, caso, slug="a-ruim")
    _conjunto(fonte, "linha_malformada", slug="b-outro")
    cliente = Cliente({"/a-ruim": _corpo(caso), "/b-outro": _corpo("sucesso")})

    resultado = scheduling.collect_due(cliente, now=NOW)

    codigo = "malformed_row" if caso == "linha_malformada" else "schema"
    assert [linha.split(", próxima")[0] for linha in resultado.lines] == [
        f"fonte/a-ruim: failed, erro {codigo}",
        "fonte/b-outro: succeeded, erro -",
    ]
    assert resultado.unexpected == 0


def test_a_carga_boa_com_nul_no_nome_de_coluna_carrega_e_troca_o_nul(fonte):
    conjunto = _conjunto(fonte, "sucesso")

    run = ingest(conjunto, Cliente({"/cand": _corpo("sucesso")}))

    run.refresh_from_db()
    conjunto.refresh_from_db()
    assert (run.state, run.error_code, run.rows_loaded) == ("succeeded", "", 1)
    assert run.dropped_columns == ["ex?tra"]
    assert conjunto.seen_dropped_columns == ["ex?tra"]


def test_a_coluna_nova_com_nul_fica_pendente_com_o_nul_trocado(fonte):
    conjunto = _conjunto(fonte, "sucesso")
    ingest(conjunto, Cliente({"/cand": _zip(["1;ANA;x"], extra="antiga")}))

    ingest(conjunto, Cliente({"/cand": _zip(["2;BIA;x;x"], extra=f"antiga;{COM_NUL}")}))

    conjunto.refresh_from_db()
    assert conjunto.new_dropped_columns == ["ex?tra"]


def test_so_o_nul_e_trocado_e_em_todas_as_posicoes(fonte):
    conjunto = _conjunto(fonte, "sucesso")
    corpo = _zip(["1;ANA;x"], extra="\x00A @\x00b\x00")

    run = ingest(conjunto, Cliente({"/cand": corpo}))

    run.refresh_from_db()
    conjunto.refresh_from_db()
    assert run.dropped_columns == ["?A @?b?"]
    assert conjunto.seen_dropped_columns == ["?A @?b?"]


def test_dois_nomes_que_se_confundem_depois_da_troca_viram_um(fonte):
    conjunto = _conjunto(fonte, "sucesso")
    corpo = _zip(["1;ANA;x;x"], extra=f"{COM_NUL};ex?tra")

    run = ingest(conjunto, Cliente({"/cand": corpo}))

    run.refresh_from_db()
    assert run.dropped_columns == ["ex?tra"]
