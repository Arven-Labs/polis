"""Integração do leitor de soma de votos do TSE com a ingestão e o catálogo (ADR 0039).

O cliente é falso: escreve um ZIP pequeno no destino, sem rede. O leitor em si está em
`tests/test_zip_csv_sum.py`; aqui só se prova a fiação: qual formato usa qual leitor e qual teto
de download, o que a carga grava ou recusa, e o conjunto do catálogo.
"""

import csv
import hashlib
import io
import zipfile
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command

from apps.sources import catalog, zip_csv, zip_csv_sum
from apps.sources.http_client import DownloadError, DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source
from apps.sources.zip_csv_sum import ZipCsvSumReader

pytestmark = pytest.mark.django_db

COLUNAS = [
    "DT_GERACAO",
    "HH_GERACAO",
    "NR_TURNO",
    "CD_ELEICAO",
    "SQ_CANDIDATO",
    "QT_VOTOS_NOMINAIS",
    "QT_VOTOS_NOMINAIS_VALIDOS",
    "NM_TIPO_DESTINACAO_VOTOS",
]
BRASIL = "votacao_candidato_munzona_2026_BRASIL.csv"
URL = (
    "https://cdn.tse.jus.br/estatistica/sead/odsele/votacao_candidato_munzona/"
    "votacao_candidato_munzona_2026.zip"
)


def linha(sq="100", turno="1", nom="300", val="300", dest="Válido"):
    return ["01/12/2026", "08:31:46", turno, "6259", sq, nom, val, dest]


def csv_bytes(rows, header=COLUNAS):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=";", quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("iso-8859-1")


def zip_de(items):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for nome, conteudo in items.items():
            zf.writestr(nome, conteudo)
    return buffer.getvalue()


class FakeClient:
    def __init__(self, dados):
        self.dados = dados
        self.max_bytes_usados = []

    def download(self, url, destination, *, max_bytes=None):
        self.max_bytes_usados.append(max_bytes)
        if max_bytes is not None and len(self.dados) > max_bytes:
            raise DownloadError("host.example.org anunciou arquivo acima do limite de bytes.")
        Path(destination).write_bytes(self.dados)
        return DownloadResult(
            path=Path(destination),
            sha256=hashlib.sha256(self.dados).hexdigest(),
            size_bytes=len(self.dados),
            etag='"abc"',
            last_modified="",
        )


def make_dataset(formato="zip_csv_sum"):
    fonte = Source.objects.create(
        slug="tse",
        name="TSE",
        institution="Tribunal Superior Eleitoral",
        official_url="https://dadosabertos.tse.jus.br",
        access_type=Source.AccessType.DOWNLOAD,
        status=Source.Status.INTEGRATING,
    )
    return Dataset.objects.create(
        source=fonte,
        slug="votacao-candidato-munzona-2026",
        name="Votação por candidato, município e zona 2026",
        url=URL,
        format=formato,
        allowed_columns=COLUNAS,
        enabled=True,
        license_basis=Dataset.LicenseBasis.DECLARED,
        license_id="cc-by",
    )


def seed():
    call_command("seed_sources", stdout=StringIO())


# --- Formato e teto de download (ADR 0039, decisão 5) ---


def test_o_formato_novo_existe_e_cabe_no_campo():
    assert Dataset.Format.ZIP_CSV_SUM.value == "zip_csv_sum"
    assert len(Dataset.Format.ZIP_CSV_SUM.value) <= Dataset._meta.get_field("format").max_length


def test_o_teto_de_download_do_conjunto_de_votos_e_de_600_mib():
    # Aprovado pelo dono em 2026-12-01: 1,35x o ZIP medido (456.861.015 bytes).
    assert zip_csv_sum.MAX_DOWNLOAD_BYTES == 600 * 1024**2
    assert zip_csv_sum.MAX_DOWNLOAD_BYTES > 456_861_015


def test_conjunto_de_votos_baixa_com_o_teto_proprio_e_nao_com_o_do_zip_csv():
    cliente = FakeClient(zip_de({BRASIL: csv_bytes([linha()])}))
    run = ingest(make_dataset(), cliente)
    assert run.state == IngestionRun.State.SUCCEEDED
    assert cliente.max_bytes_usados == [zip_csv_sum.MAX_DOWNLOAD_BYTES]
    assert zip_csv_sum.MAX_DOWNLOAD_BYTES != zip_csv.MAX_DOWNLOAD_BYTES


def test_conjunto_de_votos_recusa_download_acima_do_teto_e_nao_grava_nada(monkeypatch):
    dados = zip_de({BRASIL: csv_bytes([linha()])})
    monkeypatch.setattr(zip_csv_sum, "MAX_DOWNLOAD_BYTES", len(dados) - 1)
    run = ingest(make_dataset(), FakeClient(dados))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert RawRecord.objects.count() == 0


def test_conjunto_de_votos_com_arquivo_exatamente_no_teto_e_aceito(monkeypatch):
    dados = zip_de({BRASIL: csv_bytes([linha()])})
    monkeypatch.setattr(zip_csv_sum, "MAX_DOWNLOAD_BYTES", len(dados))
    run = ingest(make_dataset(), FakeClient(dados))
    assert run.state == IngestionRun.State.SUCCEEDED


# --- A carga ---


def test_carga_grava_uma_linha_por_candidato_e_turno_com_os_totais():
    dados = zip_de(
        {
            BRASIL: csv_bytes(
                [
                    linha(sq="100", nom="300", val="300"),
                    linha(sq="100", nom="200", val="150"),
                    linha(sq="200", nom="50", val="0", dest="Anulado sub judice"),
                ]
            ),
            "votacao_candidato_munzona_2026_AC.csv": csv_bytes([linha(sq="999", nom="1", val="1")]),
        }
    )
    run = ingest(make_dataset(), FakeClient(dados))
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.rows_read == 3
    assert run.rows_loaded == 2
    gravadas = {
        r.values["SQ_CANDIDATO"]: r.values for r in RawRecord.objects.filter(run=run).order_by("pk")
    }
    assert set(gravadas) == {"100", "200"}
    assert gravadas["100"]["QT_VOTOS_NOMINAIS"] == "500"
    assert gravadas["100"]["QT_VOTOS_NOMINAIS_VALIDOS"] == "450"
    assert gravadas["100"]["LINHAS_SOMADAS"] == "2"
    assert gravadas["200"]["QT_VOTOS_NOMINAIS_VALIDOS"] == "0"
    assert gravadas["100"]["NM_TIPO_DESTINACAO_VOTOS"] == "Válido"
    assert gravadas["200"]["NM_TIPO_DESTINACAO_VOTOS"] == "Anulado sub judice"
    assert {r.item_name for r in RawRecord.objects.filter(run=run)} == {BRASIL}


def test_voto_invalido_falha_com_schema_e_nao_grava_nada():
    dados = zip_de({BRASIL: csv_bytes([linha(), linha(nom="12a", val="0")])})
    run = ingest(make_dataset(), FakeClient(dados))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert run.rows_loaded == 0
    assert RawRecord.objects.count() == 0


def test_destinacao_mista_no_mesmo_candidato_falha_com_schema_e_nao_grava_nada():
    dados = zip_de(
        {
            BRASIL: csv_bytes(
                [
                    linha(sq="100"),
                    linha(sq="200", dest="Anulado"),
                    linha(sq="200", dest="Válido"),
                ]
            )
        }
    )
    run = ingest(make_dataset(), FakeClient(dados))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert run.rows_loaded == 0
    assert RawRecord.objects.count() == 0


def test_destinacao_mista_grava_o_motivo_sem_valor_de_linha():
    dados = zip_de(
        {BRASIL: csv_bytes([linha(sq="200", dest="Anulado"), linha(sq="200", dest="Válido")])}
    )
    run = ingest(make_dataset(), FakeClient(dados))

    detalhe = IngestionRun.objects.get(pk=run.pk).error_detail
    assert detalhe == "NM_TIPO_DESTINACAO_VOTOS diferente em 1 (candidato, turno)."
    assert "Anulado" not in detalhe
    assert "200" not in detalhe


def test_voto_invalido_grava_o_motivo_sem_o_valor_lido():
    dados = zip_de({BRASIL: csv_bytes([linha(), linha(nom="12a", val="0")])})
    run = ingest(make_dataset(), FakeClient(dados))

    detalhe = IngestionRun.objects.get(pk=run.pk).error_detail
    assert detalhe == "QT_VOTOS_NOMINAIS não é um inteiro sem sinal de até 12 dígitos."
    assert "12a" not in detalhe


def test_zip_sem_o_item_brasil_falha_com_schema_e_nao_grava_nada():
    dados = zip_de({"votacao_candidato_munzona_2026_AC.csv": csv_bytes([linha()])})
    run = ingest(make_dataset(), FakeClient(dados))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.count() == 0


def test_linha_rejeitada_falha_com_malformed_row_e_nao_grava_nada():
    dados = zip_de({BRASIL: csv_bytes([linha(), [*linha(sq="200"), "x"]])})
    run = ingest(make_dataset(), FakeClient(dados))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.MALFORMED_ROW
    assert RawRecord.objects.count() == 0


def test_o_formato_zip_csv_comum_nao_usa_o_leitor_de_soma():
    # Um conjunto `zip_csv` com um item `_BRASIL.csv` grava as linhas como vieram, sem somar.
    dados = zip_de({BRASIL: csv_bytes([linha(), linha(nom="1", val="1")])})
    run = ingest(make_dataset(Dataset.Format.ZIP_CSV), FakeClient(dados))
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.rows_loaded == 2
    assert "LINHAS_SOMADAS" not in RawRecord.objects.first().values


def test_mesmo_arquivo_de_votos_com_a_mesma_allowlist_nao_e_relido():
    # O leitor de soma acrescenta `LINHAS_SOMADAS` ao bruto: a comparação de colunas do ingest
    # tem de contar essa chave, senão o ZIP de votos seria relido a cada coleta (P-30, Sessão 291).
    dataset = make_dataset()
    dados = zip_de({BRASIL: csv_bytes([linha(sq="100")])})
    primeira = ingest(dataset, FakeClient(dados))
    segunda = ingest(dataset, FakeClient(dados))
    terceira = ingest(dataset, FakeClient(dados))
    assert [run.rows_loaded for run in (primeira, segunda, terceira)] == [1, 0, 0]
    assert (segunda.rows_read, segunda.sha256_original) == (0, primeira.sha256_original)
    assert RawRecord.objects.count() == 1


# --- O catálogo ---


def conjunto_de_votos():
    return Dataset.objects.get(source__slug="tse", slug="votacao-candidato-munzona-2026")


def definicao_de_votos():
    return next(d for d in catalog.DATASETS if d["slug"] == "votacao-candidato-munzona-2026")


def test_o_seed_cria_o_conjunto_de_votos_desabilitado_com_licenca_declarada():
    seed()
    conjunto = conjunto_de_votos()
    assert conjunto.enabled is False
    assert conjunto.format == Dataset.Format.ZIP_CSV_SUM
    assert conjunto.url == URL
    assert conjunto.license_basis == Dataset.LicenseBasis.DECLARED
    assert conjunto.license_id == "cc-by"
    assert conjunto.license_url == "http://www.opendefinition.org/licenses/cc-by"
    assert conjunto.license_check_url == (
        "https://dadosabertos.tse.jus.br/api/3/action/package_show?id=resultados-2026"
    )
    assert conjunto.schedule_interval_hours == 24


def test_a_allowlist_do_conjunto_de_votos_tem_so_as_colunas_do_leitor_e_nenhum_nome():
    colunas = definicao_de_votos()["allowed_columns"]
    assert set(colunas) == set(zip_csv_sum.REQUIRED_COLUMNS)
    assert len(colunas) == len(set(colunas))
    proibidas = [c for c in colunas if c.startswith(("NM_", "NR_CPF", "DS_EMAIL", "NR_TITULO"))]
    assert proibidas == ["NM_TIPO_DESTINACAO_VOTOS"]  # o rótulo da destinação não é nome de pessoa
    assert definicao_de_votos()["internal_columns"] == []


def test_a_allowlist_do_conjunto_de_votos_tem_a_destinacao_dos_votos():
    assert "NM_TIPO_DESTINACAO_VOTOS" in definicao_de_votos()["allowed_columns"]


@pytest.mark.parametrize("habilitado", [False, True])
def test_o_seed_acrescenta_a_destinacao_ao_conjunto_ja_cadastrado_sem_mexer_no_enabled(habilitado):
    seed()
    conjunto = conjunto_de_votos()
    antigas = [c for c in conjunto.allowed_columns if c != "NM_TIPO_DESTINACAO_VOTOS"]
    Dataset.objects.filter(pk=conjunto.pk).update(allowed_columns=antigas, enabled=habilitado)
    seed()
    conjunto.refresh_from_db()
    assert "NM_TIPO_DESTINACAO_VOTOS" in conjunto.allowed_columns
    assert conjunto.enabled is habilitado  # o seed não habilita nem desabilita: é do dono


def test_o_leitor_de_soma_aceita_a_allowlist_do_catalogo():
    ZipCsvSumReader("nao-importa.zip", definicao_de_votos()["allowed_columns"])
