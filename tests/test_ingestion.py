"""Testes da carga de um Dataset (ADR 0005, decisões 1, 5, 6, 9 e 11; ADR 0008, decisão 5).

O cliente é falso: escreve um ZIP pequeno no destino ou levanta o erro combinado, sem rede.
"""

import hashlib
import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.sources import (
    json_list,
    json_senado,
    json_senado_votacoes,
    plain_csv,
    zip_csv,
    zip_csv_sum,
)
from apps.sources.ckan import MAX_BYTES, read_license_id
from apps.sources.http_client import BlockedError, DownloadError, DownloadResult, PoliteClient
from apps.sources.ingestion import IngestionError, ingest
from apps.sources.management.commands import ingest_dataset
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

pytestmark = pytest.mark.django_db

CABECALHO = "SQ_CANDIDATO;NM_URNA_CANDIDATO"


def make_zip(items, *, compression=zipfile.ZIP_DEFLATED):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression) as zf:
        for name, content in items.items():
            zf.writestr(name, content)
    return buffer.getvalue()


def zip_ok(*linhas, nome="cand_AC.csv"):
    return make_zip({nome: CABECALHO + "\n" + "".join(f"{linha}\n" for linha in linhas)})


class FakeClient:
    def __init__(self, *arquivos, error=None):
        self.arquivos = list(arquivos)
        self.error = error
        self.calls = []
        self.destinos = []
        self.max_bytes_usados = []

    def download(self, url, destination, *, max_bytes=None):
        self.calls.append(url)
        self.destinos.append(Path(destination))
        self.max_bytes_usados.append(max_bytes)
        if self.error is not None:
            raise self.error
        dados = self.arquivos.pop(0) if len(self.arquivos) > 1 else self.arquivos[0]
        if max_bytes is not None and len(dados) > max_bytes:
            raise DownloadError("host.example.org anunciou arquivo acima do limite de bytes.")
        Path(destination).write_bytes(dados)
        return DownloadResult(
            path=Path(destination),
            sha256=hashlib.sha256(dados).hexdigest(),
            size_bytes=len(dados),
            etag='"abc"',
            last_modified="",
        )


def make_dataset(status=Source.Status.INTEGRATING, **kwargs):
    fonte = Source.objects.create(
        slug="tse",
        name="TSE",
        institution="Tribunal Superior Eleitoral",
        official_url="https://dadosabertos.tse.jus.br",
        access_type=Source.AccessType.DOWNLOAD,
        status=status,
    )
    kwargs.setdefault("allowed_columns", ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"])
    kwargs.setdefault("enabled", True)
    kwargs.setdefault("license_basis", Dataset.LicenseBasis.DECLARED)
    kwargs.setdefault("license_id", "cc-by")
    kwargs.setdefault("format", Dataset.Format.ZIP_CSV)
    return Dataset.objects.create(
        source=fonte,
        slug="consulta-cand",
        name="Consulta de candidatos",
        url="https://cdn.example.org/consulta_cand_2026.zip",
        **kwargs,
    )


# --- Carga bem-sucedida ---


def test_carga_grava_as_linhas_e_fecha_a_execucao_com_sucesso():
    dataset = make_dataset()
    dados = make_zip(
        {
            "cand_AC.csv": f"{CABECALHO}\n1;ANA\n2;BIA\n",
            "cand_SP.csv": f"{CABECALHO}\n3;CAIO\n",
        }
    )
    run = ingest(dataset, FakeClient(dados))
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.error_code == ""
    assert (run.rows_read, run.rows_loaded) == (3, 3)
    assert run.sha256_original == hashlib.sha256(dados).hexdigest()
    assert run.size_bytes == len(dados)
    assert run.etag == '"abc"'
    assert run.source_url == dataset.url
    assert run.finished_at is not None
    gravados = {
        (r.item_name, r.values["SQ_CANDIDATO"], r.values["NM_URNA_CANDIDATO"], len(r.values))
        for r in RawRecord.objects.filter(run=run)
    }
    assert gravados == {
        ("cand_AC.csv", "1", "ANA", 2),
        ("cand_AC.csv", "2", "BIA", 2),
        ("cand_SP.csv", "3", "CAIO", 2),
    }


def test_carga_em_lotes_pequenos_grava_todas_as_linhas():
    dataset = make_dataset()
    dados = zip_ok("1;A", "2;B", "3;C", "4;D", "5;E")
    run = ingest(dataset, FakeClient(dados), batch_size=2)
    assert run.rows_loaded == 5
    assert RawRecord.objects.filter(run=run).count() == 5


def test_coluna_fora_da_allowlist_nunca_chega_ao_banco():
    dataset = make_dataset()
    dados = make_zip(
        {"cand_AC.csv": f"{CABECALHO};NR_CPF_CANDIDATO\n1;ANA;12345678909\n"},
    )
    run = ingest(dataset, FakeClient(dados))
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.dropped_columns == ["NR_CPF_CANDIDATO"]
    texto = repr(list(RawRecord.objects.values_list("values", flat=True)))
    assert "12345678909" not in texto
    assert "NR_CPF_CANDIDATO" not in texto


def test_cabecalho_corrompido_nao_grava_valor_de_linha_nas_colunas_ignoradas():
    dataset = make_dataset()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as zf:
        # Grande o bastante para o CRC não ser conferido já na leitura do cabeçalho.
        zf.writestr("cand_AC.csv", f"{CABECALHO}\n1;12345678909\n" + "2;BIA\n" * 20_000)
    # A quebra de linha do cabeçalho vira `;`: a 1ª linha passa a ser "coluna ignorada", e o
    # CRC só é conferido no fim.
    dados = buffer.getvalue().replace(b"URNA_CANDIDATO\n", b"URNA_CANDIDATO;", 1)
    leitor = zip_csv.ZipCsvReader(io.BytesIO(dados), CABECALHO.split(";"))
    with pytest.raises(zip_csv.InvalidFormatError):
        list(leitor.rows())
    assert "12345678909" in leitor.ignored_columns  # a premissa: o leitor viu o valor

    run = ingest(dataset, FakeClient(dados))

    run.refresh_from_db()
    assert (run.state, run.error_code) == (IngestionRun.State.FAILED, "schema")
    assert "BadZipFile" in run.error_detail  # o cabeçalho passou; a recusa veio no fim
    assert run.dropped_columns == []
    assert "12345678909" not in repr(IngestionRun.objects.values().get(pk=run.pk))


def test_cabecalho_colado_na_1a_linha_falha_sem_gravar_o_valor():
    dataset = make_dataset()
    # Publicado assim pela fonte (CRC certo): o cabeçalho engole a 1ª linha e as outras não cabem.
    dados = make_zip({"cand_AC.csv": f"{CABECALHO};1;12345678909\n2;BIA\n"})

    run = ingest(dataset, FakeClient(dados))

    run.refresh_from_db()
    assert (run.state, run.error_code) == (IngestionRun.State.FAILED, "malformed_row")
    assert run.dropped_columns == []


def arquivo_no_formato(formato, conteudo):
    if formato == Dataset.Format.CSV:
        return conteudo.encode()
    return make_zip({"cand_AC.csv": conteudo})


def colunas_do_conjunto(dataset):
    dataset.refresh_from_db()
    return dataset.seen_dropped_columns, dataset.new_dropped_columns


FORMATOS_E_ITEM = pytest.mark.parametrize(
    ("formato", "item"),
    [(Dataset.Format.ZIP_CSV, "cand_AC.csv"), (Dataset.Format.CSV, "download.zip")],
    ids=["zip", "csv"],
)


@FORMATOS_E_ITEM
@pytest.mark.parametrize(
    "conteudo",
    [
        # Aspas abertas no cabeçalho engolem a 1ª linha; a largura ainda bate com a das outras.
        f'{CABECALHO};"cpf\n1;ANA;"12345678909"\n2;BIA;x\n',
        # Faltando coluna permitida também: o motivo é o cabeçalho quebrado, não a ausência.
        'SQ_CANDIDATO;"12345678909\nNM_URNA_CANDIDATO"\n1;ANA\n',
    ],
    ids=["aspas_abertas", "e_sem_coluna_permitida"],
)
def test_cabecalho_em_mais_de_uma_linha_falha_sem_gravar_o_valor(formato, item, conteudo):
    dataset = make_dataset(format=formato)

    run = ingest(dataset, FakeClient(arquivo_no_formato(formato, conteudo)))

    run.refresh_from_db()
    assert (run.state, run.error_code) == (IngestionRun.State.FAILED, "schema")
    assert run.error_detail == f"'{item}': cabeçalho em mais de uma linha."
    assert run.dropped_columns == []
    assert colunas_do_conjunto(dataset) == (None, [])


@FORMATOS_E_ITEM
@pytest.mark.parametrize(
    "conteudo",
    [f"{CABECALHO};1;12345678909\n", f"{CABECALHO};nova\n"],
    ids=["cabecalho_engole_a_unica_linha", "so_cabecalho_com_coluna_nova"],
)
def test_arquivo_sem_linhas_falha_como_esquema_e_nao_registra_nomes_de_coluna(
    formato, item, conteudo
):
    dataset = make_dataset(format=formato)

    run = ingest(dataset, FakeClient(arquivo_no_formato(formato, conteudo)))

    run.refresh_from_db()
    assert (run.state, run.error_code, run.error_detail) == (
        IngestionRun.State.FAILED,
        IngestionRun.ErrorCode.SCHEMA,
        "a carga não tem linhas de dados.",
    )
    assert (run.rows_read, run.rows_loaded) == (0, 0)
    assert run.dropped_columns == []
    assert colunas_do_conjunto(dataset) == (None, [])
    assert RawRecord.objects.count() == 0


@pytest.mark.parametrize("vazio_primeiro", [True, False], ids=["vazio_antes", "vazio_depois"])
def test_item_do_zip_sem_linhas_nao_entrega_nomes_junto_com_os_outros(vazio_primeiro):
    dataset = make_dataset()
    itens = [
        ("cand_AC.csv", f"{CABECALHO};1;12345678909\n"),
        ("cand_AL.csv", f"{CABECALHO};nova\n1;ANA;x\n"),
    ]
    dados = make_zip(dict(itens if vazio_primeiro else reversed(itens)))

    run = ingest(dataset, FakeClient(dados))

    run.refresh_from_db()
    assert (run.state, run.rows_loaded) == (IngestionRun.State.SUCCEEDED, 1)
    assert run.dropped_columns == ["nova"]
    assert colunas_do_conjunto(dataset) == (["nova"], [])


def test_cabecalho_que_engole_a_unica_linha_falha_sem_mexer_nas_colunas():
    dataset = make_dataset()
    Dataset.objects.filter(pk=dataset.pk).update(seen_dropped_columns=["velha"])

    run = ingest(dataset, FakeClient(make_zip({"cand_AC.csv": f"{CABECALHO};1;12345678909\n"})))

    run.refresh_from_db()
    assert (run.state, run.error_code, run.error_detail) == (
        IngestionRun.State.FAILED,
        IngestionRun.ErrorCode.SCHEMA,
        "a carga não tem linhas de dados.",
    )
    assert colunas_do_conjunto(dataset) == (["velha"], [])
    assert RawRecord.objects.count() == 0


def test_o_leitor_de_soma_recusa_cabecalho_em_mais_de_uma_linha():
    colunas = list(zip_csv_sum.REQUIRED_COLUMNS)
    cabecalho = ";".join(colunas) + ';"extra\nx"'
    dados = make_zip({"votos_BRASIL.csv": f"{cabecalho}\n"})
    leitor = zip_csv_sum.ZipCsvSumReader(io.BytesIO(dados), colunas)

    with pytest.raises(zip_csv.InvalidFormatError) as erro:
        list(leitor.rows())

    assert str(erro.value) == "'votos_BRASIL.csv': cabeçalho em mais de uma linha."


def test_o_arquivo_baixado_nao_fica_no_disco():
    dataset = make_dataset()
    cliente = FakeClient(zip_ok("1;ANA"))
    ingest(dataset, cliente)
    assert not cliente.destinos[0].exists()
    assert not cliente.destinos[0].parent.exists()


# --- Falha fechada: nada é gravado (ADR 0005, decisão 6) ---


@pytest.mark.parametrize(
    "conteudo",
    [
        "SQ_CANDIDATO\n1\n",
        "SQ_CANDIDATO;SQ_CANDIDATO;NM_URNA_CANDIDATO\n1;1;ANA\n",
    ],
    ids=["coluna_permitida_ausente", "coluna_permitida_duplicada"],
)
def test_esquema_diferente_falha_com_schema_e_nao_grava_nada(conteudo):
    dataset = make_dataset()
    cliente = FakeClient(make_zip({"cand_AC.csv": conteudo}))
    run = ingest(dataset, cliente)
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert run.rows_loaded == 0
    assert RawRecord.objects.count() == 0
    assert not cliente.destinos[0].parent.exists()


def test_arquivo_que_nao_e_zip_falha_com_schema():
    run = ingest(make_dataset(), FakeClient(b"isto nao e um zip"))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.count() == 0


# --- O motivo da falha `schema` no registro (P-26) ---


def detalhe_gravado(run):
    """Lê do banco, não do objeto devolvido: o que o alerta e o admin enxergam."""
    return IngestionRun.objects.get(pk=run.pk).error_detail


@pytest.mark.parametrize(
    ("conteudo", "esperado"),
    [
        # O leitor cita o item com `repr()` (zip_csv.py, `_read_layout`): entre aspas simples.
        ("SQ_CANDIDATO\n1\n", "'cand_AC.csv': faltam as colunas ['NM_URNA_CANDIDATO']."),
        (
            "SQ_CANDIDATO;SQ_CANDIDATO;NM_URNA_CANDIDATO\n1;1;ANA\n",
            "'cand_AC.csv': colunas repetidas no cabeçalho: ['SQ_CANDIDATO'].",
        ),
    ],
    ids=["coluna_permitida_ausente", "coluna_permitida_duplicada"],
)
def test_esquema_diferente_grava_o_motivo_no_registro(conteudo, esperado):
    run = ingest(make_dataset(), FakeClient(make_zip({"cand_AC.csv": conteudo})))

    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert detalhe_gravado(run) == esperado


def test_arquivo_que_nao_e_zip_grava_o_motivo_no_registro():
    run = ingest(make_dataset(), FakeClient(b"isto nao e um zip"))

    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert detalhe_gravado(run).startswith("ZIP ou CSV inválido")


def test_nome_de_item_hostil_chega_ao_registro_filtrado():
    nome = "c@nal <b>x\nfim.csv"
    run = ingest(make_dataset(), FakeClient(make_zip({nome: "SQ_CANDIDATO\n1\n"})))

    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    # `repr()` escapa a quebra de linha como `\n` (barra e letra); o filtro troca a barra por `?`.
    assert detalhe_gravado(run) == "'c?nal ?b?x?nfim.csv': faltam as colunas ['NM_URNA_CANDIDATO']."


def test_nome_de_item_enorme_e_cortado_e_o_motivo_aparece_inteiro():
    # 200 caracteres cabem no teto de 255 (P-37, caminho 5) e o `repr` passa dos 60 da mensagem.
    run = ingest(make_dataset(), FakeClient(make_zip({"a" * 200 + ".csv": "SQ_CANDIDATO\n1\n"})))

    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    # O nome (com as aspas do `repr`) fica em 60 caracteres, `...` incluídos; o motivo não some.
    assert detalhe_gravado(run) == "'" + "a" * 56 + "...: faltam as colunas ['NM_URNA_CANDIDATO']."


def test_nome_de_item_acima_do_teto_falha_com_schema_e_nao_grava_nada():
    dataset = make_dataset()
    cliente = FakeClient(make_zip({"a" * 252 + ".csv": f"{CABECALHO}\n1;ANA\n"}))

    run = ingest(dataset, cliente)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert run.error_detail == (
        "ZIP ou CSV inválido: nome de item do ZIP com mais de 255 caracteres."
    )
    assert (run.rows_read, run.rows_loaded) == (0, 0)
    assert RawRecord.objects.count() == 0


def test_metodo_de_compressao_proibido_falha_com_schema_e_nao_grava_nada():
    dataset = make_dataset()
    dados = make_zip(
        {"cand_AC.csv": f"{CABECALHO}\n1;ANA\n"},
        compression=zipfile.ZIP_BZIP2,
    )

    run = ingest(dataset, FakeClient(dados))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert run.error_detail == (
        "ZIP ou CSV inválido: item do ZIP com método de compressão não aceito: "
        "BZIP2 (só STORED e DEFLATED)."
    )
    assert (run.rows_read, run.rows_loaded) == (0, 0)
    assert RawRecord.objects.count() == 0


@pytest.mark.parametrize(
    ("tamanho_do_nome", "cortado"),
    [(58, False), (59, True)],
    ids=["repr-de-60-fica-inteiro", "repr-de-61-e-cortado"],
)
def test_corte_do_nome_do_item_na_fronteira_de_60_caracteres(tamanho_do_nome, cortado):
    nome = "a" * (tamanho_do_nome - 4) + ".csv"
    run = ingest(make_dataset(), FakeClient(make_zip({nome: "SQ_CANDIDATO\n1\n"})))

    esperado_do_nome = "'" + nome[:56] + "..." if cortado else repr(nome)
    assert detalhe_gravado(run) == f"{esperado_do_nome}: faltam as colunas ['NM_URNA_CANDIDATO']."


def test_uma_linha_rejeitada_falha_a_carga_inteira_com_malformed_row():
    dataset = make_dataset()
    dados = make_zip({"cand_AC.csv": f"{CABECALHO}\n1;ANA\n2;BIA;sobra\n3;CAIO\n"})
    run = ingest(dataset, FakeClient(dados))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.MALFORMED_ROW
    assert run.rows_loaded == 0
    assert RawRecord.objects.count() == 0


def test_malformed_row_grava_so_a_contagem_de_linhas_rejeitadas():
    # 2 rejeitadas, 3 boas, 5 lidas: o número que sai é o das rejeitadas, não o das gravadas
    # nem o das lidas.
    conteudo = f"{CABECALHO}\n1;ANA\n2;SEGREDO-BIA;sobra\n3;CAIO\n4;SEGREDO-DANI;sobra\n5;EVA\n"
    run = ingest(make_dataset(), FakeClient(make_zip({"cand_AC.csv": conteudo})))

    assert run.error_code == IngestionRun.ErrorCode.MALFORMED_ROW
    assert detalhe_gravado(run) == "2 linha(s) rejeitada(s)"


def test_falha_de_carga_nao_apaga_a_carga_anterior():
    dataset = make_dataset()
    boa = ingest(dataset, FakeClient(zip_ok("1;ANA", "2;BIA")))
    ruim = ingest(dataset, FakeClient(make_zip({"cand_AC.csv": "SQ_CANDIDATO\n1\n"})))
    assert ruim.state == IngestionRun.State.FAILED
    assert RawRecord.objects.filter(run=boa).count() == 2


def test_erro_inesperado_vira_other_e_nao_vaza_dado_da_linha(monkeypatch):
    dataset = make_dataset()

    def explode(*args, **kwargs):
        raise RuntimeError("falha na linha com CPF 123.456.789-09")

    monkeypatch.setattr(RawRecord.objects, "bulk_create", explode)
    with pytest.raises(IngestionError) as erro:
        ingest(dataset, FakeClient(zip_ok("1;ANA")))
    assert "123.456.789-09" not in str(erro.value)
    assert erro.value.__cause__ is None
    assert erro.value.__context__ is None
    run = IngestionRun.objects.get()
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.OTHER
    assert RawRecord.objects.count() == 0


# --- Falhas de rede e bloqueio (ADR 0008, decisão 5) ---


def test_falha_de_download_registra_download_e_mantem_a_fonte_ativa():
    dataset = make_dataset()
    run = ingest(dataset, FakeClient(error=DownloadError("falha")))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert run.finished_at is not None
    dataset.source.refresh_from_db()
    assert dataset.source.status == Source.Status.INTEGRATING


def test_bloqueio_registra_blocked_e_pausa_a_fonte():
    dataset = make_dataset()
    run = ingest(dataset, FakeClient(error=BlockedError("403")))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.BLOCKED
    dataset.source.refresh_from_db()
    assert dataset.source.status == Source.Status.PAUSED


def test_depois_do_bloqueio_a_fonte_pausada_nao_recebe_nova_requisicao():
    dataset = make_dataset()
    ingest(dataset, FakeClient(error=BlockedError("403")))
    cliente = FakeClient(zip_ok("1;ANA"))
    dataset.source.refresh_from_db()
    with pytest.raises(ValueError, match="pausada"):
        ingest(dataset, cliente)
    assert cliente.calls == []
    assert IngestionRun.objects.count() == 1


# --- Portão antes de qualquer rede ---


def test_conjunto_nao_habilitado_nao_e_coletado():
    dataset = make_dataset(enabled=False)
    cliente = FakeClient(zip_ok("1;ANA"))
    with pytest.raises(ValueError, match="habilitado"):
        ingest(dataset, cliente)
    assert cliente.calls == []
    assert IngestionRun.objects.count() == 0


@pytest.mark.parametrize("status", [Source.Status.MEASURED, Source.Status.PAUSED])
def test_fonte_fora_de_integracao_ou_ativa_nao_e_coletada(status):
    dataset = make_dataset(status=status)
    cliente = FakeClient(zip_ok("1;ANA"))
    with pytest.raises(ValueError, match="fonte"):
        ingest(dataset, cliente)
    assert cliente.calls == []
    assert IngestionRun.objects.count() == 0


@pytest.mark.parametrize("status", [Source.Status.INTEGRATING, Source.Status.ACTIVE])
def test_fonte_em_integracao_ou_ativa_e_coletada(status):
    dataset = make_dataset(status=status)
    run = ingest(dataset, FakeClient(zip_ok("1;ANA")))
    assert run.state == IngestionRun.State.SUCCEEDED


# --- Arquivo igual ao anterior e retenção de 3 cargas (decisões 6 e 11) ---


def test_arquivo_igual_ao_da_ultima_carga_nao_e_relido():
    dataset = make_dataset()
    dados = zip_ok("1;ANA", "2;BIA")
    primeira = ingest(dataset, FakeClient(dados))
    segunda = ingest(dataset, FakeClient(dados))
    assert segunda.state == IngestionRun.State.SUCCEEDED
    assert (segunda.rows_read, segunda.rows_loaded) == (0, 0)
    assert segunda.sha256_original == primeira.sha256_original
    assert RawRecord.objects.count() == 2
    assert RawRecord.objects.filter(run=segunda).count() == 0


def test_allowlist_maior_rele_o_mesmo_arquivo_e_guarda_a_coluna_nova():
    # ADR 0005, decisão 6; ADR 0047: mudar a allowlist exige reler o arquivo, senão a coluna
    # nova nunca entra (o bruto só tem as colunas que foram lidas na carga anterior). A carga
    # do arquivo igual no meio (0 linhas) não pode esconder o bruto da primeira carga.
    dataset = make_dataset()
    dados = make_zip(
        {"cand_AC.csv": "SQ_CANDIDATO;NM_URNA_CANDIDATO;DT_NASCIMENTO\n1;ANA;01/02/1980\n"}
    )
    primeira = ingest(dataset, FakeClient(dados))
    assert primeira.rows_loaded == 1
    igual = ingest(dataset, FakeClient(dados))
    assert (igual.rows_read, igual.rows_loaded) == (0, 0)
    dataset.allowed_columns = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO", "DT_NASCIMENTO"]
    dataset.save(update_fields=["allowed_columns"])
    segunda = ingest(dataset, FakeClient(dados))
    assert segunda.state == IngestionRun.State.SUCCEEDED
    assert (segunda.rows_read, segunda.rows_loaded) == (1, 1)
    assert segunda.sha256_original == primeira.sha256_original
    [registro] = RawRecord.objects.filter(run=segunda)
    assert registro.values == {
        "SQ_CANDIDATO": "1",
        "NM_URNA_CANDIDATO": "ANA",
        "DT_NASCIMENTO": "01/02/1980",
    }


def test_allowlist_menor_tambem_rele_o_mesmo_arquivo():
    # A comparação é de igualdade: encolher a allowlist muda o que o bruto deve guardar.
    dataset = make_dataset(allowed_columns=["SQ_CANDIDATO", "NM_URNA_CANDIDATO", "DT_NASCIMENTO"])
    dados = make_zip(
        {"cand_AC.csv": "SQ_CANDIDATO;NM_URNA_CANDIDATO;DT_NASCIMENTO\n1;ANA;01/02/1980\n"}
    )
    primeira = ingest(dataset, FakeClient(dados))
    assert primeira.rows_loaded == 1
    dataset.allowed_columns = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]
    dataset.save(update_fields=["allowed_columns"])
    segunda = ingest(dataset, FakeClient(dados))
    assert segunda.state == IngestionRun.State.SUCCEEDED
    assert (segunda.rows_read, segunda.rows_loaded) == (1, 1)
    [registro] = RawRecord.objects.filter(run=segunda)
    assert registro.values == {"SQ_CANDIDATO": "1", "NM_URNA_CANDIDATO": "ANA"}
    # Decisão de retenção (ADR 0005, decisão 11): a carga anterior continua retida com a coluna
    # que saiu da allowlist; ela só some quando essa carga sair da retenção.
    [anterior] = RawRecord.objects.filter(run=primeira)
    assert "DT_NASCIMENTO" in anterior.values


def test_arquivo_diferente_gera_nova_carga_e_mantem_a_anterior():
    dataset = make_dataset()
    primeira = ingest(dataset, FakeClient(zip_ok("1;ANA")))
    segunda = ingest(dataset, FakeClient(zip_ok("1;ANA", "2;BIA")))
    assert RawRecord.objects.filter(run=primeira).count() == 1
    assert RawRecord.objects.filter(run=segunda).count() == 2


def test_so_as_3_ultimas_cargas_ficam_na_camada_bruta():
    dataset = make_dataset()
    runs = [ingest(dataset, FakeClient(zip_ok(f"{i};PESSOA{i}"))) for i in range(1, 5)]
    assert IngestionRun.objects.count() == 4
    com_linhas = [RawRecord.objects.filter(run=run).count() for run in runs]
    assert com_linhas == [0, 1, 1, 1]


def test_execucao_sem_linhas_nao_conta_na_retencao():
    dataset = make_dataset()
    a, b, c = (zip_ok(f"{i};P{i}") for i in (1, 2, 3))
    run_a = ingest(dataset, FakeClient(a))
    run_b = ingest(dataset, FakeClient(b))
    run_c = ingest(dataset, FakeClient(c))
    repetida = ingest(dataset, FakeClient(c))
    assert RawRecord.objects.filter(run=repetida).count() == 0
    for run in (run_a, run_b, run_c):
        assert RawRecord.objects.filter(run=run).count() == 1


def test_arquivo_so_com_cabecalho_falha_nas_duas_vezes_e_o_leitor_roda_de_novo(monkeypatch):
    # Falha não cria carga `succeeded`: o mesmo arquivo não é pulado como "igual ao anterior".
    leituras = []
    original = zip_csv.ZipCsvReader.rows

    def contar(leitor):
        leituras.append(leitor)
        return original(leitor)

    monkeypatch.setattr(zip_csv.ZipCsvReader, "rows", contar)
    dataset = make_dataset()
    dados = make_zip({"cand_AC.csv": CABECALHO + ";EXTRA\n"})
    primeira = ingest(dataset, FakeClient(dados))
    assert len(leituras) == 1
    segunda = ingest(dataset, FakeClient(dados))
    assert (primeira.state, segunda.state) == (
        IngestionRun.State.FAILED,
        IngestionRun.State.FAILED,
    )
    assert (primeira.error_code, segunda.error_code) == (
        IngestionRun.ErrorCode.SCHEMA,
        IngestionRun.ErrorCode.SCHEMA,
    )
    assert (primeira.rows_loaded, segunda.rows_loaded) == (0, 0)
    assert len(leituras) == 2
    assert RawRecord.objects.count() == 0


def test_carga_succeeded_de_zero_linhas_antiga_nao_esconde_arquivo_vazio():
    # Uma execução antiga de 0 linhas, sem carga anterior com linhas do mesmo SHA, não pode fazer a
    # carga nova pular o arquivo.
    dataset = make_dataset()
    dados = make_zip({"cand_AC.csv": CABECALHO + ";EXTRA\n"})
    IngestionRun.objects.create(
        dataset=dataset,
        source_url=dataset.url,
        state=IngestionRun.State.SUCCEEDED,
        finished_at=timezone.now(),
        sha256_original=hashlib.sha256(dados).hexdigest(),
        rows_read=0,
        rows_loaded=0,
    )

    run = ingest(dataset, FakeClient(dados))

    run.refresh_from_db()
    assert (run.state, run.error_code, run.error_detail) == (
        IngestionRun.State.FAILED,
        IngestionRun.ErrorCode.SCHEMA,
        "a carga não tem linhas de dados.",
    )
    assert (run.rows_read, run.rows_loaded) == (0, 0)
    assert RawRecord.objects.count() == 0


def test_allowlist_volta_e_rele_contra_a_ultima_carga_com_linhas_do_mesmo_sha():
    # L1 → L2 → no-op → L1: a busca da última carga com linhas do mesmo SHA tem de pegar a L2
    # (mais recente), cujas colunas não batem com a L1 atual; pegar a L1 antiga pularia a recarga.
    dataset = make_dataset()
    dados = make_zip(
        {"cand_AC.csv": "SQ_CANDIDATO;NM_URNA_CANDIDATO;DT_NASCIMENTO\n1;ANA;01/02/1980\n"}
    )
    primeira = ingest(dataset, FakeClient(dados))
    assert primeira.rows_loaded == 1
    dataset.allowed_columns = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO", "DT_NASCIMENTO"]
    dataset.save(update_fields=["allowed_columns"])
    segunda = ingest(dataset, FakeClient(dados))
    assert segunda.rows_loaded == 1
    igual = ingest(dataset, FakeClient(dados))
    assert (igual.rows_read, igual.rows_loaded) == (0, 0)
    dataset.allowed_columns = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]
    dataset.save(update_fields=["allowed_columns"])
    terceira = ingest(dataset, FakeClient(dados))
    assert (terceira.rows_read, terceira.rows_loaded) == (1, 1)
    [registro] = RawRecord.objects.filter(run=terceira)
    assert registro.values == {"SQ_CANDIDATO": "1", "NM_URNA_CANDIDATO": "ANA"}


# --- Checagem de licença no CKAN (ADR 0008, decisão 2) ---

CKAN_URL = "https://dadosabertos.tse.jus.br/api/3/action/package_show?id=candidatos-2026"


class FakeCkanClient(FakeClient):
    """Responde o JSON do CKAN para a URL do pacote e o ZIP para as demais."""

    def __init__(self, *arquivos, ckan=None, ckan_error=None, error=None):
        super().__init__(*arquivos, error=error)
        self.ckan = ckan
        self.ckan_error = ckan_error

    def download(self, url, destination, *, max_bytes=None):
        if url != CKAN_URL:
            return super().download(url, destination, max_bytes=max_bytes)
        self.calls.append(url)
        if self.ckan_error is not None:
            raise self.ckan_error
        dados = self.ckan if isinstance(self.ckan, bytes) else json.dumps(self.ckan).encode()
        Path(destination).write_bytes(dados)
        return DownloadResult(
            path=Path(destination),
            sha256=hashlib.sha256(dados).hexdigest(),
            size_bytes=len(dados),
            etag="",
            last_modified="",
        )


def pacote_ckan(license_id):
    return {"success": True, "result": {"license_id": license_id}}


def dataset_com_checagem(**kwargs):
    return make_dataset(license_check_url=CKAN_URL, **kwargs)


def test_licenca_igual_a_habilitada_segue_e_consulta_o_ckan_antes_do_arquivo():
    dataset = dataset_com_checagem()
    cliente = FakeCkanClient(zip_ok("1;ANA"), ckan=pacote_ckan("cc-by"))
    run = ingest(dataset, cliente)
    assert run.state == IngestionRun.State.SUCCEEDED
    assert cliente.calls == [CKAN_URL, dataset.url]


def test_licenca_diferente_para_com_license_sem_baixar_o_arquivo():
    dataset = dataset_com_checagem()
    cliente = FakeCkanClient(zip_ok("1;ANA"), ckan=pacote_ckan("cc-by-nc"))
    run = ingest(dataset, cliente)
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.LICENSE
    assert cliente.calls == [CKAN_URL]
    assert RawRecord.objects.count() == 0


def test_licenca_sumida_no_ckan_para_com_license():
    dataset = dataset_com_checagem()
    run = ingest(dataset, FakeCkanClient(zip_ok("1;ANA"), ckan=pacote_ckan("")))
    assert run.error_code == IngestionRun.ErrorCode.LICENSE
    assert RawRecord.objects.count() == 0


@pytest.mark.parametrize("ckan", [{"success": False}, [], {"success": True, "result": []}])
def test_resposta_do_ckan_fora_do_formato_para_com_license(ckan):
    dataset = dataset_com_checagem()
    cliente = FakeCkanClient(zip_ok("1;ANA"), ckan=ckan)
    run = ingest(dataset, cliente)
    assert run.error_code == IngestionRun.ErrorCode.LICENSE
    assert cliente.calls == [CKAN_URL]


def test_resposta_do_ckan_aninhada_demais_para_com_license():
    dataset = dataset_com_checagem()
    corpo = b"[" * 200_000
    # Premissa: esta pilha estoura aqui. Sem isso o corpo daria erro comum de JSON.
    with pytest.raises(RecursionError):
        json.loads(corpo)
    cliente = FakeCkanClient(zip_ok("1;ANA"), ckan=corpo)

    run = ingest(dataset, cliente)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.LICENSE
    assert cliente.calls == [CKAN_URL]
    assert RawRecord.objects.count() == 0


def test_ckan_fora_do_ar_para_com_download_sem_baixar_o_arquivo():
    dataset = dataset_com_checagem()
    cliente = FakeCkanClient(zip_ok("1;ANA"), ckan_error=DownloadError("rede"))
    run = ingest(dataset, cliente)
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert cliente.calls == [CKAN_URL]
    dataset.source.refresh_from_db()
    assert dataset.source.status == Source.Status.INTEGRATING


def test_bloqueio_no_ckan_registra_blocked_e_pausa_a_fonte():
    dataset = dataset_com_checagem()
    cliente = FakeCkanClient(zip_ok("1;ANA"), ckan_error=BlockedError("403"))
    run = ingest(dataset, cliente)
    assert run.error_code == IngestionRun.ErrorCode.BLOCKED
    dataset.source.refresh_from_db()
    assert dataset.source.status == Source.Status.PAUSED


def test_licenca_diferente_nao_pausa_a_fonte_nem_apaga_a_carga_anterior():
    dataset = dataset_com_checagem()
    boa = ingest(dataset, FakeCkanClient(zip_ok("1;ANA"), ckan=pacote_ckan("cc-by")))
    ruim = ingest(dataset, FakeCkanClient(zip_ok("2;BIA"), ckan=pacote_ckan("cc-by-nc")))
    assert ruim.error_code == IngestionRun.ErrorCode.LICENSE
    assert RawRecord.objects.filter(run=boa).count() == 1
    dataset.source.refresh_from_db()
    assert dataset.source.status == Source.Status.INTEGRATING


def test_sem_license_check_url_nao_consulta_o_ckan():
    dataset = make_dataset()
    cliente = FakeCkanClient(zip_ok("1;ANA"), ckan=pacote_ckan("cc-by-nc"))
    run = ingest(dataset, cliente)
    assert run.state == IngestionRun.State.SUCCEEDED
    assert cliente.calls == [dataset.url]


def test_decisao_do_dono_nao_e_comparada_com_o_ckan():
    dataset = make_dataset(
        license_basis=Dataset.LicenseBasis.OWNER_DECISION,
        license_id="",
        license_justification="Decisão do dono, 2026-11-07.",
        license_check_url=CKAN_URL,
    )
    cliente = FakeCkanClient(zip_ok("1;ANA"), ckan=pacote_ckan(""))
    run = ingest(dataset, cliente)
    assert run.state == IngestionRun.State.SUCCEEDED
    assert cliente.calls == [dataset.url]


def test_arquivo_igual_ainda_passa_pela_checagem_de_licenca():
    dataset = dataset_com_checagem()
    arquivo = zip_ok("1;ANA")
    ingest(dataset, FakeCkanClient(arquivo, ckan=pacote_ckan("cc-by")))
    cliente = FakeCkanClient(arquivo, ckan=pacote_ckan("cc-by-nc"))
    repetida = ingest(dataset, cliente)
    assert repetida.error_code == IngestionRun.ErrorCode.LICENSE
    assert cliente.calls == [CKAN_URL]


# --- Comando ---


@pytest.fixture
def cliente_falso(monkeypatch):
    cliente = FakeClient(zip_ok("1;ANA", "2;BIA"))
    monkeypatch.setattr(ingest_dataset, "PoliteClient", lambda *args, **kwargs: cliente)
    return cliente


def test_comando_carrega_o_conjunto_e_resume_so_com_contagens(cliente_falso):
    make_dataset()
    saida = StringIO()
    call_command("ingest_dataset", "tse/consulta-cand", stdout=saida)
    texto = saida.getvalue()
    assert "succeeded" in texto
    assert "2" in texto
    assert "ANA" not in texto
    assert RawRecord.objects.count() == 2


def test_comando_com_conjunto_inexistente_e_erro_claro(cliente_falso):
    with pytest.raises(CommandError, match="não encontrado"):
        call_command("ingest_dataset", "tse/nao-existe")
    assert cliente_falso.calls == []


def test_comando_com_argumento_sem_barra_e_erro_claro(cliente_falso):
    with pytest.raises(CommandError, match="fonte/conjunto"):
        call_command("ingest_dataset", "tse")


def test_comando_repassa_a_recusa_do_portao_como_erro_de_comando(cliente_falso):
    make_dataset(enabled=False)
    with pytest.raises(CommandError, match="habilitado"):
        call_command("ingest_dataset", "tse/consulta-cand")
    assert cliente_falso.calls == []


# --- Detalhe do erro de download (só a mensagem do cliente, que cita host e status) ---


def test_falha_de_download_grava_a_mensagem_do_cliente_no_detalhe():
    mensagem = "dadosabertos.camara.leg.br respondeu 503 (tentativa 4)."
    run = ingest(make_dataset(), FakeClient(error=DownloadError(mensagem)))
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert run.error_detail == mensagem
    run.refresh_from_db()
    assert run.error_detail == mensagem


def test_bloqueio_grava_a_mensagem_do_cliente_no_detalhe():
    mensagem = "cdn.example.org respondeu 403; a coleta deste host parou."
    run = ingest(make_dataset(), FakeClient(error=BlockedError(mensagem)))
    assert run.error_code == IngestionRun.ErrorCode.BLOCKED
    assert run.error_detail == mensagem


def test_detalhe_do_erro_e_cortado_em_200_caracteres():
    run = ingest(make_dataset(), FakeClient(error=DownloadError("x" * 500)))
    assert run.error_detail == "x" * 200


def test_ckan_fora_do_ar_grava_o_detalhe_do_download():
    dataset = dataset_com_checagem()
    mensagem = "dados.gov.br respondeu 502 (tentativa 4)."
    cliente = FakeCkanClient(zip_ok("1;ANA"), ckan_error=DownloadError(mensagem))
    run = ingest(dataset, cliente)
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert run.error_detail == mensagem


def test_carga_com_sucesso_deixa_o_detalhe_vazio():
    run = ingest(make_dataset(), FakeClient(zip_ok("1;ANA")))
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.error_detail == ""


def test_linha_rejeitada_nao_leva_o_valor_da_linha_ao_detalhe():
    dados = make_zip({"cand_AC.csv": f"{CABECALHO}\n1;ANA;sobra-com-CPF-12345678909\n"})
    run = ingest(make_dataset(), FakeClient(dados))
    assert run.error_code == IngestionRun.ErrorCode.MALFORMED_ROW
    # Só a contagem (P-26): nem o valor da linha nem o do candidato chegam ao registro.
    assert run.error_detail == "1 linha(s) rejeitada(s)"


def test_resposta_invalida_do_ckan_deixa_o_detalhe_vazio():
    dataset = dataset_com_checagem()
    run = ingest(dataset, FakeCkanClient(zip_ok("1;ANA"), ckan={"success": False}))
    assert run.error_code == IngestionRun.ErrorCode.LICENSE
    assert run.error_detail == ""


def test_erro_inesperado_deixa_o_detalhe_vazio(monkeypatch):
    def explode(*args, **kwargs):
        raise RuntimeError("falha na linha com CPF 123.456.789-09")

    monkeypatch.setattr(RawRecord.objects, "bulk_create", explode)
    with pytest.raises(IngestionError):
        ingest(make_dataset(), FakeClient(zip_ok("1;ANA")))
    run = IngestionRun.objects.get()
    assert run.error_code == IngestionRun.ErrorCode.OTHER
    assert run.error_detail == ""


# --- CSV simples (formato `csv`; ADR 0031): os arquivos anuais da Câmara, com BOM UTF-8 ---

CABECALHO_CSV = "idVotacao;voto;deputado_id;deputado_nome"
PERMITIDAS_CSV = ["idVotacao", "voto", "deputado_id"]


def csv_ok(*linhas, cabecalho=CABECALHO_CSV):
    texto = cabecalho + "\r\n" + "".join(f"{linha}\r\n" for linha in linhas)
    return b"\xef\xbb\xbf" + texto.encode("utf-8")


def dataset_csv(**kwargs):
    kwargs.setdefault("format", Dataset.Format.CSV)
    kwargs.setdefault("allowed_columns", PERMITIDAS_CSV)
    return make_dataset(**kwargs)


def test_csv_simples_grava_so_a_allowlist_com_o_nome_do_arquivo_baixado():
    cliente = FakeClient(
        csv_ok("2641546-7;Sim;204379;CANARIO-NAO-VAZAR", "2641546-7;Não;160976;OUTRO")
    )
    run = ingest(dataset_csv(), cliente)
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.error_code == ""
    assert (run.rows_read, run.rows_loaded) == (2, 2)
    assert run.dropped_columns == ["deputado_nome"]
    nome = cliente.destinos[0].name
    gravados = [(r.item_name, r.values) for r in RawRecord.objects.filter(run=run).order_by("pk")]
    assert gravados == [
        (nome, {"idVotacao": "2641546-7", "voto": "Sim", "deputado_id": "204379"}),
        (nome, {"idVotacao": "2641546-7", "voto": "Não", "deputado_id": "160976"}),
    ]
    assert "CANARIO-NAO-VAZAR" not in repr(gravados)


def test_csv_simples_com_coluna_permitida_faltando_falha_com_schema_e_nao_grava_nada():
    dados = csv_ok("2641546-7;Sim", cabecalho="idVotacao;voto")
    run = ingest(dataset_csv(), FakeClient(dados))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert run.rows_loaded == 0
    assert RawRecord.objects.count() == 0


def test_zip_valido_num_conjunto_csv_falha_com_schema_e_nao_grava_nada():
    # Discrimina o ramo novo: na `main` o formato `csv` caía no leitor de ZIP e este ZIP entrava.
    dataset = dataset_csv(allowed_columns=["SQ_CANDIDATO", "NM_URNA_CANDIDATO"])
    run = ingest(dataset, FakeClient(zip_ok("1;ANA")))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.count() == 0


def test_csv_simples_num_conjunto_zip_csv_continua_falhando_com_schema():
    # O ramo novo não vazou: `zip_csv` segue usando o leitor de ZIP.
    run = ingest(make_dataset(), FakeClient(csv_ok("1;ANA")))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.count() == 0


def test_csv_simples_com_registro_multilinha_entra_e_guarda_o_texto_como_veio():
    dados = csv_ok('"2645346-18";"linha um\r\nlinha dois"', cabecalho="id;descricao")
    run = ingest(dataset_csv(allowed_columns=["id", "descricao"]), FakeClient(dados))
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.error_code == ""
    assert RawRecord.objects.get().values == {
        "id": "2645346-18",
        "descricao": "linha um\r\nlinha dois",
    }


def test_csv_simples_com_linha_de_largura_errada_falha_com_malformed_row():
    run = ingest(dataset_csv(), FakeClient(csv_ok("2641546-7;Sim;204379;X", "2641546-8;Não")))
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.MALFORMED_ROW
    assert run.rows_loaded == 0
    assert RawRecord.objects.count() == 0


# --- Teto de bytes do download por formato (ADR 0031, "limites conhecidos") ---
# O formato `csv` passa `plain_csv.MAX_BYTES` (100 MB) ao `download`; o `zip_csv` passa
# `zip_csv.MAX_DOWNLOAD_BYTES` (256 MiB, Sessão 89: antes não passava limite e valia o do cliente,
# 2 GiB); os formatos JSON e o CKAN passam o teto do próprio leitor (testados mais abaixo). Para
# não alocar 100 MB, os testes trocam `plain_csv.MAX_BYTES`
# por um valor pequeno: a ingestão o lê na hora da chamada, e o leitor não é afetado, porque o
# padrão do `PlainCsvReader` foi fixado na definição da classe.

LINHAS_CSV = ("2641546-7;Sim;204379;X", "2641546-7;Não;160976;Y")


def test_conjunto_csv_passa_o_teto_do_leitor_ao_download():
    cliente = FakeClient(csv_ok(*LINHAS_CSV))
    run = ingest(dataset_csv(), cliente)
    assert run.state == IngestionRun.State.SUCCEEDED
    assert cliente.max_bytes_usados == [plain_csv.MAX_BYTES]


def test_conjunto_csv_recusa_download_acima_do_teto_e_nao_grava_nada(monkeypatch):
    dados = csv_ok(*LINHAS_CSV)
    monkeypatch.setattr(plain_csv, "MAX_BYTES", len(dados) - 1)
    cliente = FakeClient(dados)
    run = ingest(dataset_csv(), cliente)
    assert cliente.max_bytes_usados == [len(dados) - 1]
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert run.rows_loaded == 0
    assert RawRecord.objects.count() == 0


def test_conjunto_csv_com_arquivo_exatamente_no_teto_e_aceito(monkeypatch):
    dados = csv_ok(*LINHAS_CSV)
    monkeypatch.setattr(plain_csv, "MAX_BYTES", len(dados))
    run = ingest(dataset_csv(), FakeClient(dados))
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.rows_loaded == len(LINHAS_CSV)


def test_conjunto_zip_csv_nao_e_alcancado_pelo_teto_do_csv_e_recebe_o_proprio(monkeypatch):
    # Discrimina o ramo: o mesmo teto que recusaria um conjunto `csv` não alcança o `zip_csv`,
    # que tem o seu (o do cliente, de 2 GiB, deixou de valer para ele: Sessão 89).
    dados = zip_ok("1;ANA", "2;BIA")
    monkeypatch.setattr(plain_csv, "MAX_BYTES", len(dados) - 1)
    cliente = FakeClient(dados)
    run = ingest(make_dataset(), cliente)
    assert cliente.max_bytes_usados == [zip_csv.MAX_DOWNLOAD_BYTES]
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.rows_loaded == 2


def test_o_teto_do_zip_e_de_256_mib():
    # Decisão do dono (2026-11-25): ~3,4x o maior ZIP de candidatos medido (78,7 MB, 2024; o de
    # 2026 tem 3,3 MB), em `project/fontes/tse.md`; 8x menor que o teto do cliente (2 GiB).
    assert zip_csv.MAX_DOWNLOAD_BYTES == 256 * 1024**2
    assert zip_csv.MAX_DOWNLOAD_BYTES > 78_688_718  # o maior medido (2026-11-25)


def test_conjunto_zip_csv_recusa_download_acima_do_teto_e_nao_grava_nada(monkeypatch):
    dados = zip_ok("1;ANA", "2;BIA")
    monkeypatch.setattr(zip_csv, "MAX_DOWNLOAD_BYTES", len(dados) - 1)
    cliente = FakeClient(dados)
    run = ingest(make_dataset(), cliente)
    assert cliente.max_bytes_usados == [len(dados) - 1]
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert run.rows_loaded == 0
    assert RawRecord.objects.count() == 0


def test_conjunto_zip_csv_com_arquivo_exatamente_no_teto_e_aceito(monkeypatch):
    dados = zip_ok("1;ANA", "2;BIA")
    monkeypatch.setattr(zip_csv, "MAX_DOWNLOAD_BYTES", len(dados))
    run = ingest(make_dataset(), FakeClient(dados))
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.rows_loaded == 2


# Com o `PoliteClient` real, contra um servidor HTTP local: junta o ramo da ingestão ao limite do
# cliente (os testes acima só provam o que a ingestão passa; o limite em si é testado em
# `test_http_client.py`).


class _CsvHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        if self.server.com_tamanho:
            self.send_header("Content-Length", str(len(self.server.corpo)))
        self.end_headers()
        try:
            self.wfile.write(self.server.corpo)
        except BrokenPipeError, ConnectionResetError:
            pass


@pytest.fixture
def servidor_csv():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _CsvHandler)
    srv.corpo = b""
    srv.com_tamanho = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _dataset_csv_no_servidor(srv, dados, com_tamanho):
    srv.corpo = dados
    srv.com_tamanho = com_tamanho
    dataset = dataset_csv()
    dataset.url = f"http://127.0.0.1:{srv.server_address[1]}/votos-2026.csv"
    dataset.save(update_fields=["url"])
    return dataset


def _cliente_http_local():
    return PoliteClient(allowed_schemes=("http",))


@pytest.mark.parametrize("com_tamanho", [True, False], ids=["com_tamanho", "em_fluxo"])
def test_cliente_real_recusa_conjunto_csv_acima_do_teto_com_error_code_download(
    servidor_csv, monkeypatch, com_tamanho
):
    dados = csv_ok(*LINHAS_CSV)
    monkeypatch.setattr(plain_csv, "MAX_BYTES", len(dados) - 1)
    dataset = _dataset_csv_no_servidor(servidor_csv, dados, com_tamanho)
    run = ingest(dataset, _cliente_http_local())
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert f"limite de {len(dados) - 1} bytes" in run.error_detail
    assert run.rows_loaded == 0
    assert RawRecord.objects.count() == 0


@pytest.mark.parametrize("com_tamanho", [True, False], ids=["com_tamanho", "em_fluxo"])
def test_cliente_real_aceita_conjunto_csv_no_teto_exato(servidor_csv, monkeypatch, com_tamanho):
    dados = csv_ok(*LINHAS_CSV)
    monkeypatch.setattr(plain_csv, "MAX_BYTES", len(dados))
    dataset = _dataset_csv_no_servidor(servidor_csv, dados, com_tamanho)
    run = ingest(dataset, _cliente_http_local())
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.rows_loaded == len(LINHAS_CSV)
    assert run.size_bytes == len(dados)


# --- Teto de bytes do download nos formatos JSON e na checagem do CKAN ---
# Cada leitor passa ao `download` o próprio teto (o mesmo que checa o `st_size` depois). Aqui, com o
# `PoliteClient` real e o mesmo servidor local: o teto de cada leitor é trocado por um valor menor
# que a resposta, e a falha tem de ser `download` (o cliente recusa durante o fluxo ou no
# `Content-Length`), não `schema` (o leitor recusando o arquivo já baixado inteiro).

FORMATOS_JSON = [
    pytest.param(
        Dataset.Format.JSON,
        json_list,
        "MAX_PAGE_BYTES",
        ["id", "nome"],
        json.dumps({"dados": [{"id": 1, "nome": "ANA"}]}).encode(),
        id="json",
    ),
    pytest.param(
        Dataset.Format.JSON_SENADO,
        json_senado,
        "MAX_BYTES",
        ["CodigoParlamentar", "NomeParlamentar"],
        json.dumps(
            {
                "ListaParlamentarEmExercicio": {
                    "Parlamentares": {
                        "Parlamentar": [
                            {
                                "IdentificacaoParlamentar": {
                                    "CodigoParlamentar": "1",
                                    "NomeParlamentar": "Senador 1",
                                }
                            }
                        ]
                    }
                }
            }
        ).encode(),
        id="json_senado",
    ),
    pytest.param(
        Dataset.Format.JSON_SENADO_VOTACOES,
        json_senado_votacoes,
        "MAX_BYTES",
        ["codigoSessaoVotacao", "codigoParlamentar", "siglaVotoParlamentar"],
        json.dumps(
            [
                {
                    "codigoSessaoVotacao": 1,
                    "votos": [{"codigoParlamentar": 10, "siglaVotoParlamentar": "Sim"}],
                }
            ]
        ).encode(),
        id="json_senado_votacoes",
    ),
]


def _dataset_no_servidor(srv, formato, permitidas, dados, com_tamanho):
    srv.corpo = dados
    srv.com_tamanho = com_tamanho
    dataset = make_dataset(format=formato, allowed_columns=permitidas)
    dataset.url = f"http://127.0.0.1:{srv.server_address[1]}/lista.json"
    dataset.save(update_fields=["url"])
    return dataset


@pytest.mark.parametrize("com_tamanho", [True, False], ids=["com_tamanho", "em_fluxo"])
@pytest.mark.parametrize(("formato", "modulo", "constante", "permitidas", "dados"), FORMATOS_JSON)
def test_cliente_real_recusa_conjunto_json_acima_do_teto_com_error_code_download(
    servidor_csv, monkeypatch, formato, modulo, constante, permitidas, dados, com_tamanho
):
    monkeypatch.setattr(modulo, constante, len(dados) - 1)
    dataset = _dataset_no_servidor(servidor_csv, formato, permitidas, dados, com_tamanho)
    run = ingest(dataset, _cliente_http_local())
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert f"limite de {len(dados) - 1} bytes" in run.error_detail
    assert run.rows_loaded == 0
    assert RawRecord.objects.count() == 0


@pytest.mark.parametrize("com_tamanho", [True, False], ids=["com_tamanho", "em_fluxo"])
@pytest.mark.parametrize(("formato", "modulo", "constante", "permitidas", "dados"), FORMATOS_JSON)
def test_cliente_real_aceita_conjunto_json_no_teto_exato(
    servidor_csv, monkeypatch, formato, modulo, constante, permitidas, dados, com_tamanho
):
    monkeypatch.setattr(modulo, constante, len(dados))
    dataset = _dataset_no_servidor(servidor_csv, formato, permitidas, dados, com_tamanho)
    run = ingest(dataset, _cliente_http_local())
    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.error_code == ""
    assert run.rows_loaded == 1


def _ckan_com_tamanho(tamanho):
    """Pacote CKAN válido (`license_id` `cc-by`) com exatamente `tamanho` bytes."""

    def corpo(notas):
        resultado = {"license_id": "cc-by", "notes": notas}
        return json.dumps({"success": True, "result": resultado}).encode()

    dados = corpo("x" * (tamanho - len(corpo(""))))
    assert len(dados) == tamanho
    return dados


@pytest.mark.parametrize("com_tamanho", [True, False], ids=["com_tamanho", "em_fluxo"])
def test_cliente_real_recusa_ckan_acima_do_teto_com_error_code_download(servidor_csv, com_tamanho):
    servidor_csv.corpo = _ckan_com_tamanho(MAX_BYTES + 1)
    servidor_csv.com_tamanho = com_tamanho
    porta = servidor_csv.server_address[1]
    dataset = make_dataset(license_check_url=f"http://127.0.0.1:{porta}/pacote")
    run = ingest(dataset, _cliente_http_local())
    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert f"limite de {MAX_BYTES} bytes" in run.error_detail
    assert RawRecord.objects.count() == 0


@pytest.mark.parametrize("com_tamanho", [True, False], ids=["com_tamanho", "em_fluxo"])
def test_cliente_real_le_o_ckan_no_teto_exato(servidor_csv, tmp_path, com_tamanho):
    servidor_csv.corpo = _ckan_com_tamanho(MAX_BYTES)
    servidor_csv.com_tamanho = com_tamanho
    url = f"http://127.0.0.1:{servidor_csv.server_address[1]}/pacote"
    assert read_license_id(_cliente_http_local(), url, tmp_path) == "cc-by"
