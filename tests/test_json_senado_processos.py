"""Coleta dos processos do Senado citados pelas votações (`/processo?idProcesso=`, ADR 0036).

ADR 0005 (allowlist, falha fechada, falha técnica nunca apaga), ADR 0008 (série, portão de
licença) e ADR 0036. O cliente é falso: responde a lista dos ids pedidos na própria URL, sem
rede. Dados sintéticos, no formato medido em 2026-11-28: a resposta é uma LISTA de processos, com
`id` inteiro, e traz campos que a allowlist descarta (`autoria` cita pessoas).

Os ids vêm do BRUTO da última carga bem-sucedida de `senado/votacoes`, não da tabela
normalizada: a coleta roda dentro de `apps.sources`, sem importar `apps.legislature`.
"""

import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from django.utils import timezone

from apps.sources.http_client import BlockedError, DownloadError, DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.json_list import DuplicateItemError, InvalidJsonError
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

pytestmark = pytest.mark.django_db

API = "https://legis.example.org/dadosabertos/processo.json"
PERMITIDAS = [
    "id",
    "codigoMateria",
    "identificacao",
    "ementa",
    "tipoDocumento",
    "dataApresentacao",
    "situacaoAtual",
    "dataSituacaoAtual",
    "dataUltimaAtualizacao",
    "urlDocumento",
]
OPCIONAIS = ["situacaoAtual", "dataSituacaoAtual", "urlDocumento", "dataUltimaAtualizacao"]
# `id` ausente é caso da coleta (item sem id inteiro), testado à parte.
OBRIGATORIAS = [c for c in PERMITIDAS if c not in OPCIONAIS and c != "id"]
DESCARTADAS = {"autoria", "apelido", "objetivo", "tipoConteudo", "tramitando"}
NOME_NA_AUTORIA = "Senador Fulano de Tal (XYZ/SP)"


def processo(i, **extra):
    base = {
        "id": i,
        "codigoMateria": 7000 + i,
        "identificacao": f"PL {i}/2026",
        "ementa": "Dispõe sobre algo.",
        "tipoDocumento": "Projeto de Lei Ordinária",
        "dataApresentacao": "2026-03-01",
        "situacaoAtual": "EM TRAMITAÇÃO",
        "dataSituacaoAtual": "2026-05-01",
        "dataUltimaAtualizacao": "2026-05-02T10:00:00.123",
        "urlDocumento": f"https://legis.example.org/documento/{i}",
        "autoria": NOME_NA_AUTORIA,
        "apelido": "apelido livre",
        "objetivo": "Iniciadora",
        "tipoConteudo": "Norma Geral",
        "tramitando": "Sim",
    }
    return {**base, **extra}


def sem(i, coluna):
    dado = processo(i)
    del dado[coluna]
    return dado


class FakeApi:
    """Responde, para cada URL, a lista dos processos conhecidos entre os `idProcesso` pedidos."""

    def __init__(self, processos=(), erro=None, corpo=None, inverter=False):
        self.processos = {p["id"]: p for p in processos}
        self.erro = erro
        self.corpo = corpo
        self.inverter = inverter
        self.calls = []
        self.max_bytes_usados = []

    def download(self, url, destination, *, max_bytes=None):
        self.calls.append(url)
        self.max_bytes_usados.append(max_bytes)
        if self.erro:
            raise self.erro
        if self.corpo is not None:
            dados = self.corpo
        else:
            pedidos = [int(x) for x in parse_qs(urlparse(url).query)["idProcesso"]]
            achados = [self.processos[i] for i in pedidos if i in self.processos]
            dados = json.dumps(list(reversed(achados)) if self.inverter else achados).encode()
        Path(destination).write_bytes(dados)
        return DownloadResult(
            path=Path(destination),
            sha256=hashlib.sha256(dados).hexdigest(),
            size_bytes=len(dados),
            etag="",
            last_modified="",
        )


def make_datasets(status=Source.Status.INTEGRATING, **kwargs):
    fonte = Source.objects.create(
        slug="senado",
        name="Senado Federal: Dados Abertos",
        institution="Senado Federal",
        official_url="https://legis.example.org/dadosabertos",
        access_type=Source.AccessType.API,
        status=status,
    )
    comum = {
        "source": fonte,
        "enabled": True,
        "license_basis": Dataset.LicenseBasis.OWNER_DECISION,
        "license_justification": "Decisão do dono em 2026-11-28.",
    }
    votacoes = Dataset.objects.create(
        slug="votacoes",
        name="Votações do Senado",
        url="https://legis.example.org/dadosabertos/votacao.json",
        format=Dataset.Format.JSON_SENADO_VOTACOES,
        allowed_columns=["codigoSessaoVotacao", "idProcesso"],
        **comum,
    )
    kwargs.setdefault("allowed_columns", PERMITIDAS)
    processos = Dataset.objects.create(
        slug="processos",
        name="Processos do Senado",
        url=API,
        format=Dataset.Format.JSON_SENADO_PROCESS,
        **{**comum, **kwargs},
    )
    return votacoes, processos


def carga_de_votacoes(votacoes, ids, **extra):
    """Uma carga do conjunto de votações, com uma linha do bruto por id (como texto)."""
    campos = {
        "state": IngestionRun.State.SUCCEEDED,
        "finished_at": timezone.now(),
        "sha256_original": "a" * 64,
        "rows_read": len(ids),
        "rows_loaded": len(ids),
        **extra,
    }
    run = IngestionRun.objects.create(dataset=votacoes, source_url=votacoes.url, **campos)
    linhas = [{"codigoSessaoVotacao": "1", "idProcesso": i} for i in ids]
    RawRecord.objects.bulk_create([RawRecord(run=run, item_name="dados", values=v) for v in linhas])
    return run


def ids_pedidos(url):
    return [int(x) for x in parse_qs(urlparse(url).query)["idProcesso"]]


def fetch_senate_processes(*args, **kwargs):
    """A coleta, importada só ao usar: cada teste falha por si."""
    from apps.sources.json_senado_processos import fetch_senate_processes as coleta

    return coleta(*args, **kwargs)


def voting_process_ids():
    from apps.sources.json_senado_processos import voting_process_ids as ids

    return ids()


def buscar(tmp_path, ids, processos=None):
    api = FakeApi([processo(i) for i in ids] if processos is None else processos)
    resultado = fetch_senate_processes(api, API, tmp_path / "processos.json", ids)
    linhas = json.loads(Path(resultado.path).read_text())["dados"]
    return api, resultado, linhas


# --- pedido em blocos --------------------------------------------------------------------------


def test_45_ids_viram_tres_requisicoes_de_20_20_e_5_em_ordem_crescente(tmp_path):
    ids = list(range(1000, 1045))
    api, _, _ = buscar(tmp_path, list(reversed(ids)))

    assert [len(ids_pedidos(u)) for u in api.calls] == [20, 20, 5]
    assert [i for u in api.calls for i in ids_pedidos(u)] == ids


def test_a_url_usa_o_sufixo_json_e_o_parametro_repetido(tmp_path):
    api, _, _ = buscar(tmp_path, [11, 12])
    assert api.calls == [f"{API}?idProcesso=11&idProcesso=12"]


def test_cada_bloco_e_baixado_com_o_teto_de_bytes_do_modulo(tmp_path):
    from apps.sources import json_senado_processos

    api, _, _ = buscar(tmp_path, list(range(1, 42)))
    assert api.max_bytes_usados == [json_senado_processos.MAX_BYTES] * 3


def test_ids_demais_recusam_antes_de_qualquer_requisicao(tmp_path, monkeypatch):
    from apps.sources import json_senado_processos

    monkeypatch.setattr(json_senado_processos, "MAX_IDS", 3)
    api = FakeApi([processo(i) for i in range(1, 5)])

    with pytest.raises(InvalidJsonError):
        fetch_senate_processes(api, API, tmp_path / "processos.json", [1, 2, 3, 4])
    assert api.calls == []


# --- o arquivo gravado -------------------------------------------------------------------------


def test_o_arquivo_traz_a_lista_ordenada_pelo_id_dentro_de_dados(tmp_path):
    _, _, linhas = buscar(tmp_path, [30, 10, 20])
    assert [linha["id"] for linha in linhas] == [10, 20, 30]


def test_o_mesmo_conteudo_em_outra_ordem_de_ids_da_o_mesmo_sha256(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    _, primeiro, _ = buscar(tmp_path / "a", [1, 2, 3])
    _, segundo, _ = buscar(tmp_path / "b", [3, 1, 2])
    assert primeiro.sha256 == segundo.sha256


def test_a_ordem_da_resposta_nao_muda_o_arquivo_nem_o_sha256(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    ids = [1, 2, 3, 4]
    normal = FakeApi([processo(i) for i in ids])
    invertida = FakeApi([processo(i) for i in ids], inverter=True)

    primeiro = fetch_senate_processes(normal, API, tmp_path / "a" / "p.json", ids)
    segundo = fetch_senate_processes(invertida, API, tmp_path / "b" / "p.json", ids)

    assert primeiro.sha256 == segundo.sha256
    linhas = json.loads(Path(segundo.path).read_text())["dados"]
    assert [linha["id"] for linha in linhas] == ids


def test_ids_repetidos_na_entrada_sao_pedidos_uma_vez(tmp_path):
    api, _, linhas = buscar(tmp_path, [5, 5, 6])
    assert [len(ids_pedidos(u)) for u in api.calls] == [2]
    assert len(linhas) == 2


# --- falha fechada -----------------------------------------------------------------------------


def test_id_repetido_na_resposta_e_recusado(tmp_path):
    api = FakeApi(corpo=json.dumps([processo(1), processo(1)]).encode())
    with pytest.raises(DuplicateItemError):
        fetch_senate_processes(api, API, tmp_path / "processos.json", [1, 2])


@pytest.mark.parametrize("id_ruim", ["1", None, True, 1.0, [1]])
def test_item_sem_id_inteiro_e_recusado_mesmo_quando_o_valor_seria_o_pedido(tmp_path, id_ruim):
    # O id pedido é 1: `True` e `1.0` são iguais a 1 em Python e passariam pelo "foi pedido".
    api = FakeApi(corpo=json.dumps([processo(1, id=id_ruim)]).encode())
    with pytest.raises(InvalidJsonError):
        fetch_senate_processes(api, API, tmp_path / "processos.json", [1])


def test_item_que_nao_foi_pedido_e_recusado(tmp_path):
    api = FakeApi(corpo=json.dumps([processo(5), processo(99)]).encode())
    with pytest.raises(InvalidJsonError):
        fetch_senate_processes(api, API, tmp_path / "processos.json", [5, 6])


def test_bloco_que_volta_vazio_e_recusado(tmp_path):
    api = FakeApi(corpo=b"[]")
    with pytest.raises(InvalidJsonError):
        fetch_senate_processes(api, API, tmp_path / "processos.json", [5, 6])


@pytest.mark.parametrize(
    ("quantos", "faltando"),
    [(3, 2), (20, 20), (21, 21), (22, 22), (45, 1)],
    ids=["meio", "fim do 1o bloco", "sozinho no 2o", "no 2o com outro", "o primeiro"],
)
def test_id_pedido_que_a_fonte_nao_devolveu_recusa_a_carga_em_qualquer_posicao(
    tmp_path, quantos, faltando
):
    # A mesma regra para todo id, esteja ele num bloco cheio ou sozinho no último (ADR 0036).
    ids = list(range(1, quantos + 1))
    api = FakeApi([processo(i) for i in ids if i != faltando])

    with pytest.raises(InvalidJsonError) as erro:
        fetch_senate_processes(api, API, tmp_path / "processos.json", ids)

    assert not (tmp_path / "processos.json").exists()
    assert str(erro.value).startswith(f"1 de {quantos} processos pedidos")


def test_todos_os_ids_devolvidos_passam_sem_recusa_por_falta(tmp_path):
    _, _, linhas = buscar(tmp_path, list(range(1, 46)))
    assert len(linhas) == 45


@pytest.mark.parametrize("corpo_do_texto", ["a\ud800b", "\udfff"])
def test_texto_com_surrogate_solitario_recusa_como_json_invalido(tmp_path, corpo_do_texto):
    # `json.loads` aceita o escape; gravar em UTF-8 falharia com `UnicodeEncodeError` (`other`).
    api = FakeApi(corpo=json.dumps([processo(5, ementa=corpo_do_texto)]).encode())

    with pytest.raises(InvalidJsonError):
        fetch_senate_processes(api, API, tmp_path / "processos.json", [5])


def test_motivo_da_falha_antes_do_download_tambem_passa_pelo_filtro(monkeypatch):
    from apps.sources import json_senado_processos

    _, processos = make_datasets()

    def recusa():
        raise InvalidJsonError("x@y\nz")

    monkeypatch.setattr(json_senado_processos, "voting_process_ids", recusa)

    run = ingest(processos, FakeApi([processo(1)]))

    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert IngestionRun.objects.get(pk=run.pk).error_detail == "x?y?z"


def test_o_ingest_marca_surrogate_como_esquema_e_nao_como_outro():
    votacoes, processos = make_datasets()
    carga_de_votacoes(votacoes, ["5"])

    run = ingest(processos, FakeApi(corpo=json.dumps([processo(5, ementa="a\ud800b")]).encode()))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA


def test_o_ingest_marca_id_faltando_como_esquema_sem_gravar_nada():
    votacoes, processos = make_datasets()
    carga_de_votacoes(votacoes, ["1", "2", "3"])

    run = ingest(processos, FakeApi([processo(1), processo(3)]))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.filter(run=run).count() == 0


@pytest.mark.parametrize("corpo", [b"{}", b'{"dados": []}', b'"x"', b"nao e json", b"[1, 2]"])
def test_corpo_fora_do_formato_e_recusado(tmp_path, corpo):
    api = FakeApi(corpo=corpo)
    with pytest.raises(InvalidJsonError):
        fetch_senate_processes(api, API, tmp_path / "processos.json", [5])


def test_erro_de_download_e_bloqueio_passam_sem_mudanca(tmp_path):
    with pytest.raises(DownloadError):
        fetch_senate_processes(
            FakeApi(erro=DownloadError("falhou")), API, tmp_path / "processos.json", [5]
        )
    with pytest.raises(BlockedError):
        fetch_senate_processes(
            FakeApi(erro=BlockedError("bloqueado")), API, tmp_path / "processos.json", [5]
        )


# --- de onde vêm os ids ------------------------------------------------------------------------


def test_os_ids_saem_do_bruto_da_ultima_carga_bem_sucedida_das_votacoes():
    votacoes, _ = make_datasets()
    carga_de_votacoes(votacoes, ["1", "2"])
    carga_de_votacoes(votacoes, ["2", "3"])
    carga_de_votacoes(
        votacoes,
        ["9"],
        state=IngestionRun.State.FAILED,
        error_code=IngestionRun.ErrorCode.DOWNLOAD,
        sha256_original="",
    )

    assert sorted(voting_process_ids()) == [2, 3]


def test_carga_igual_a_anterior_sem_linhas_nao_esconde_os_ids_da_carga_com_linhas():
    # A carga que o ingest não relê (mesmo SHA-256) fecha `succeeded` com 0 linhas e sem bruto.
    votacoes, _ = make_datasets()
    carga_de_votacoes(votacoes, ["4", "5"])
    carga_de_votacoes(votacoes, [], rows_loaded=0)

    assert sorted(voting_process_ids()) == [4, 5]


def test_ids_repetidos_no_bruto_contam_uma_vez():
    votacoes, _ = make_datasets()
    carga_de_votacoes(votacoes, ["7", "7", "7", "8"])
    assert sorted(voting_process_ids()) == [7, 8]


def test_sem_carga_de_votacoes_a_coleta_e_recusada():
    make_datasets()
    with pytest.raises(InvalidJsonError):
        voting_process_ids()


def test_o_maior_id_aceito_e_o_do_int32_que_a_normalizacao_aceita():
    votacoes, _ = make_datasets()
    carga_de_votacoes(votacoes, ["2147483647"])
    assert voting_process_ids() == {2147483647}


@pytest.mark.parametrize(
    "ruim", ["", "abc", "-1", "1.5", "１２", "0", "1" * 13, "2147483648", "99999999999"]
)
def test_id_que_nao_e_inteiro_no_bruto_e_recusado_sem_citar_o_valor(ruim):
    votacoes, _ = make_datasets()
    carga_de_votacoes(votacoes, ["4", ruim])

    with pytest.raises(InvalidJsonError) as erro:
        voting_process_ids()
    assert not ruim or ruim not in str(erro.value)


# --- pelo ingest -------------------------------------------------------------------------------


def valores_gravados(run):
    return list(RawRecord.objects.filter(run=run).order_by("pk").values_list("values", flat=True))


def test_o_ingest_grava_so_a_allowlist_e_conta_o_que_descartou():
    votacoes, processos = make_datasets()
    carga_de_votacoes(votacoes, ["1", "2"])

    run = ingest(processos, FakeApi([processo(1), processo(2)]))

    assert run.state == IngestionRun.State.SUCCEEDED and run.rows_loaded == 2
    gravados = valores_gravados(run)
    assert all(set(v) == set(PERMITIDAS) for v in gravados)
    assert NOME_NA_AUTORIA not in json.dumps(gravados, ensure_ascii=False)
    assert DESCARTADAS <= set(run.dropped_columns)


def test_sem_votacoes_coletadas_o_ingest_falha_no_esquema_sem_pedir_nada():
    _, processos = make_datasets()
    api = FakeApi([processo(1)])

    run = ingest(processos, api)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert api.calls == []
    assert RawRecord.objects.filter(run=run).count() == 0
    # A falha acontece antes do download (`_execute`), não na leitura: o motivo também é gravado.
    assert IngestionRun.objects.get(pk=run.pk).error_detail == "sem carga de votações do Senado"


@pytest.mark.parametrize("coluna", OPCIONAIS)
def test_coluna_opcional_ausente_em_alguns_itens_passa_com_texto_vazio(coluna):
    votacoes, processos = make_datasets()
    carga_de_votacoes(votacoes, ["1", "2"])

    run = ingest(processos, FakeApi([sem(1, coluna), processo(2)]))

    assert run.state == IngestionRun.State.SUCCEEDED
    assert [v[coluna] for v in valores_gravados(run)][0] == ""


@pytest.mark.parametrize("coluna", OPCIONAIS)
def test_coluna_opcional_ausente_em_todos_os_itens_falha_no_esquema(coluna):
    votacoes, processos = make_datasets()
    carga_de_votacoes(votacoes, ["1", "2"])

    run = ingest(processos, FakeApi([sem(1, coluna), sem(2, coluna)]))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.filter(run=run).count() == 0


@pytest.mark.parametrize("coluna", OBRIGATORIAS)
def test_coluna_obrigatoria_ausente_num_item_falha_no_esquema(coluna):
    votacoes, processos = make_datasets()
    carga_de_votacoes(votacoes, ["1", "2"])
    run = ingest(processos, FakeApi([processo(1), sem(2, coluna)]))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.filter(run=run).count() == 0


def test_ementa_de_5104_caracteres_passa_e_a_de_20001_desfaz_a_carga():
    votacoes, processos = make_datasets()
    carga_de_votacoes(votacoes, ["1"])

    longa = ingest(processos, FakeApi([processo(1, ementa="x" * 5104)]))
    assert longa.state == IngestionRun.State.SUCCEEDED
    assert len(valores_gravados(longa)[0]["ementa"]) == 5104

    demais = ingest(processos, FakeApi([processo(1, ementa="y" * 20_001)]))
    assert demais.state == IngestionRun.State.FAILED
    assert demais.error_code == IngestionRun.ErrorCode.MALFORMED_ROW
    assert RawRecord.objects.filter(run=demais).count() == 0


def test_allowlist_do_conjunto_sem_uma_coluna_opcional_ainda_coleta():
    permitidas = [c for c in PERMITIDAS if c != "urlDocumento"]
    votacoes, processos = make_datasets(allowed_columns=permitidas)
    carga_de_votacoes(votacoes, ["1"])

    run = ingest(processos, FakeApi([processo(1)]))

    assert run.state == IngestionRun.State.SUCCEEDED
    assert set(valores_gravados(run)[0]) == set(permitidas)


def test_conjunto_de_processos_nao_habilitado_nao_e_coletado():
    votacoes, processos = make_datasets(enabled=False)
    carga_de_votacoes(votacoes, ["1"])

    with pytest.raises(ValueError):
        ingest(processos, FakeApi([processo(1)]))


def test_soma_dos_blocos_vale_o_teto_na_hora_e_nao_so_na_gravacao(tmp_path, monkeypatch):
    from apps.sources import json_list

    # O teto é o do arquivo que `write_dados` gravaria (P-37): o bloco seguinte não é baixado
    # depois de a soma já ter passado dele. Ids de mesmo tamanho (4 dígitos) para o segundo bloco
    # sozinho caber no teto: o que estoura é a soma dos blocos.
    vinte = list(range(1000, 1020))
    tamanho = fetch_senate_processes(
        FakeApi([processo(i) for i in vinte]), API, tmp_path / "vinte.json", vinte
    ).size_bytes

    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", tamanho)
    cabe = fetch_senate_processes(
        FakeApi([processo(i) for i in vinte]), API, tmp_path / "cabe.json", vinte
    )
    assert cabe.size_bytes == tamanho

    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", tamanho + 1)
    ids = list(range(1000, 1041))
    api = FakeApi([processo(i) for i in ids])
    with pytest.raises(InvalidJsonError, match="^arquivo grande demais$"):
        fetch_senate_processes(api, API, tmp_path / "nao-cabe.json", ids)
    assert len(api.calls) == 2, "não pede o terceiro bloco depois de já ter passado do teto"
    assert not (tmp_path / "nao-cabe.json").exists()
