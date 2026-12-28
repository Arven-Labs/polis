"""Teto para o índice do ZIP, conferido antes de abri-lo (P-37, caminho 4). Sem rede.

O `zipfile` lê o índice (diretório central) inteiro ao abrir o arquivo e cria um objeto por
entrada: o teto de itens só era conferido depois de tudo estar em memória.
"""

import hashlib
import io
import struct
import zipfile
from pathlib import Path

import pytest

from apps.sources import zip_csv
from apps.sources.http_client import DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source
from apps.sources.zip_csv import InvalidFormatError, ZipCsvReader
from apps.sources.zip_csv_sum import REQUIRED_COLUMNS, ZipCsvSumReader

COLUNAS = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]
MIB = 1024**2
EOCD = b"PK\x05\x06"


def _recusa(teto):
    return f"ZIP ou CSV inválido: índice declarado do ZIP com mais de {teto} bytes."


def _zip(*nomes_extras, colunas=COLUNAS):
    """Um item CSV de uma linha e mais as entradas vazias pedidas (que não são CSV)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        texto = ";".join(colunas) + "\n" + ";".join(["1"] * len(colunas)) + "\n"
        zf.writestr("cand_BRASIL.csv", texto.encode("iso-8859-1"))
        for nome in nomes_extras:
            zf.writestr(nome, b"")
    return buffer.getvalue()


def _indice(corpo):
    """Tamanho do índice como o `zipfile` o lê."""
    return zipfile._EndRecData(io.BytesIO(corpo))[zipfile._ECD_SIZE]


def _zip_com_indice(tamanho):
    """ZIP cujo índice tem exatamente `tamanho` bytes (cada entrada custa 46 mais o nome)."""
    resto = tamanho - 46 - len("cand_BRASIL.csv")
    inteiras, sobra = divmod(resto, 100)
    nomes = [f"{numero:054d}" for numero in range(inteiras - 1)]
    nomes.append("z" * (100 + sobra - 46))
    corpo = _zip(*nomes)
    assert _indice(corpo) == tamanho
    return corpo


def _linhas(corpo, **opcoes):
    return list(ZipCsvReader(io.BytesIO(corpo), COLUNAS, **opcoes).rows())


def _recusado(corpo, leitor=ZipCsvReader, colunas=COLUNAS, **opcoes):
    with pytest.raises(InvalidFormatError) as erro:
        list(leitor(io.BytesIO(corpo), colunas, **opcoes).rows())
    return str(erro.value)


def test_indice_acima_do_teto_recusa():
    corpo = _zip("a", "b")
    teto = _indice(corpo) - 1

    assert _recusado(corpo, max_index_bytes=teto) == _recusa(teto)


def test_indice_no_teto_exato_carrega():
    corpo = _zip("a", "b")

    assert len(_linhas(corpo, max_index_bytes=_indice(corpo))) == 1


def test_indice_grande_recusa_antes_de_abrir_o_arquivo(monkeypatch):
    corpo = _zip("a", "b")

    def nao_abrir(*args, **kwargs):
        raise AssertionError("o ZipFile não podia ser construído")

    monkeypatch.setattr(zipfile, "ZipFile", nao_abrir)

    assert _recusado(corpo, max_index_bytes=10) == _recusa(10)


def test_o_teto_e_dos_bytes_do_indice_e_nao_da_contagem_declarada():
    corpo = bytearray(_zip(*[f"{numero:03d}" for numero in range(20)]))
    fim = corpo.rindex(EOCD)
    corpo[fim + 8 : fim + 12] = struct.pack("<HH", 1, 1)

    assert _recusado(bytes(corpo), max_index_bytes=200) == _recusa(200)


def test_indice_zip64_e_medido_pelo_registro_zip64():
    corpo = bytearray(_zip(*[f"{numero:05d}" for numero in range(70_000)]))
    real = _indice(bytes(corpo))
    fim = corpo.rindex(EOCD)
    # O tamanho no registro clássico passa a ser a marca "ver o zip64".
    corpo[fim + 12 : fim + 16] = struct.pack("<L", 0xFFFFFFFF)
    corpo = bytes(corpo)

    assert _recusado(corpo, max_index_bytes=real - 1) == _recusa(real - 1)
    assert len(_linhas(corpo, max_index_bytes=real)) == 1


def test_o_leitor_de_soma_tem_o_mesmo_teto():
    corpo = _zip("a", "b", colunas=REQUIRED_COLUMNS)

    mensagem = _recusado(corpo, ZipCsvSumReader, list(REQUIRED_COLUMNS), max_index_bytes=10)

    assert mensagem == _recusa(10)


def test_o_teto_padrao_aceita_1_mib_de_indice():
    assert len(_linhas(_zip_com_indice(MIB))) == 1


def test_o_teto_padrao_recusa_1_mib_e_um_byte():
    assert _recusado(_zip_com_indice(MIB + 1)) == _recusa(MIB)


@pytest.mark.parametrize("valor", [0, -1, 1.5])
def test_teto_invalido_e_recusado_na_construcao(valor):
    with pytest.raises(ValueError, match="inteiros positivos"):
        ZipCsvReader(io.BytesIO(b""), COLUNAS, max_index_bytes=valor)


@pytest.mark.parametrize("corpo", [b"", b"isto nao e um zip", EOCD])
def test_arquivo_que_nao_e_zip_segue_com_o_erro_de_antes(corpo):
    assert _recusado(corpo) == "ZIP ou CSV inválido: BadZipFile."


def test_fim_corrompido_que_declara_indice_grande_cai_no_teto():
    corpo = bytearray(_zip())
    fim = corpo.rindex(EOCD)
    corpo[fim + 12 : fim + 16] = struct.pack("<L", 2 * MIB)

    assert _recusado(bytes(corpo)) == _recusa(MIB)


def test_erro_de_leitura_na_checagem_fica_com_o_zipfile():
    class Ilegivel(io.BytesIO):
        def read(self, *args):
            raise OSError("disco")

    with pytest.raises(InvalidFormatError, match=r"ZIP ou CSV inválido: BadZipFile\."):
        list(ZipCsvReader(Ilegivel(_zip()), COLUNAS).rows())


def test_caminho_em_texto_tambem_e_aceito(tmp_path):
    caminho = tmp_path / "um.zip"
    caminho.write_bytes(_zip())

    assert len(list(ZipCsvReader(str(caminho), COLUNAS).rows())) == 1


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
def test_a_carga_com_indice_grande_falha_como_esquema_e_nao_grava(monkeypatch):
    monkeypatch.setattr(zip_csv, "MAX_INDEX_BYTES", 10)

    run = ingest(_conjunto(), Cliente(_zip()))

    run.refresh_from_db()
    assert (run.state, run.error_code) == (IngestionRun.State.FAILED, "schema")
    assert run.error_detail == _recusa(10)
    assert not RawRecord.objects.exists()
