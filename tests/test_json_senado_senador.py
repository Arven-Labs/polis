"""Coleta do detalhe do senador (`GET /senador/{codigo}.json`, ADR 0047, fatia 1c).

ADR 0005 (allowlist, falha fechada, falha técnica nunca apaga), ADR 0008 (série, portão de
licença) e ADR 0047. O cliente é falso: responde o detalhe do senador cujo código está no
caminho da URL, sem rede. Dados sintéticos, no formato medido em 2026-12-24: 81/81 com
`DetalheParlamentar.Parlamentar`, `DadosBasicosParlamentar`, `DataNascimento` (`aaaa-mm-dd`) e
`UfNaturalidade` ausente em 8; `CodigoParlamentar` no detalhe igual ao pedido.

O nome civil sai do BRUTO da última carga bem-sucedida de `senado/senadores` (não da tabela
normalizada): a coleta roda em `apps.sources`, sem importar `apps.legislature`. O arquivo
canônico leva `CodigoParlamentar`, `NomeCompletoParlamentar`, `DataNascimento` e, se existir,
`UfNaturalidade`.
"""

import hashlib
import json
from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone

from apps.sources.http_client import BlockedError, DownloadError, DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.json_list import InvalidJsonError, JsonListError
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

pytestmark = pytest.mark.django_db

API = "https://legis.example.org/dadosabertos/senador"
COLUNAS = [
    "CodigoParlamentar",
    "NomeCompletoParlamentar",
    "DataNascimento",
    "UfNaturalidade",
]
NOME_CIVIL = "Ana Maria do Senado da Silva"
SEGREDO = "SEGREDO-DE-TESTE-NAO-PODE-APARECER"
MAX_ID = 2**31 - 1


def detalhe(
    codigo,
    *,
    codigo_no_corpo=None,
    data="1970-05-06",
    uf="SP",
    tem_uf=True,
    tem_dados=True,
    tem_parlamentar=True,
    tem_identificacao=True,
):
    identificacao = {
        "CodigoParlamentar": (str(codigo) if codigo_no_corpo is None else codigo_no_corpo),
        "NomeParlamentar": "Senador Sintético",
        "NomeCompletoParlamentar": SEGREDO,
        "EmailParlamentar": SEGREDO,
    }
    parlamentar = {
        "IdentificacaoParlamentar": identificacao,
        "Telefones": {"Telefone": [{"NumeroTelefone": SEGREDO}]},
    }
    if not tem_identificacao:
        parlamentar.pop("IdentificacaoParlamentar")
    if tem_dados:
        dados = {
            "DataNascimento": data,
            "Naturalidade": SEGREDO,
            "EnderecoParlamentar": SEGREDO,
        }
        if tem_uf:
            dados["UfNaturalidade"] = uf
        parlamentar["DadosBasicosParlamentar"] = dados
    corpo = {"noNamespaceSchemaLocation": "x", "Metadados": {"Versao": "x"}}
    if tem_parlamentar:
        corpo["Parlamentar"] = parlamentar
    return {"DetalheParlamentar": corpo}


class FakeApi:
    """Responde o detalhe do senador pedido no caminho (`.../<codigo>.json`)."""

    def __init__(self, detalhes=None, corpos=None, erros=None):
        self.detalhes = detalhes or {}
        self.corpos = corpos or {}
        self.erros = erros or {}
        self.calls = []
        self.max_bytes_usados = []

    def download(self, url, destination, *, max_bytes=None):
        self.calls.append(url)
        self.max_bytes_usados.append(max_bytes)
        pedido = int(url.rsplit("/", 1)[1].removesuffix(".json"))
        if pedido in self.erros:
            raise self.erros[pedido]
        if pedido in self.corpos:
            dados = self.corpos[pedido]
        elif pedido in self.detalhes:
            dados = json.dumps(self.detalhes[pedido]).encode()
        else:
            raise DownloadError("HTTP 404")
        Path(destination).write_bytes(dados)
        return DownloadResult(
            path=Path(destination),
            sha256=hashlib.sha256(dados).hexdigest(),
            size_bytes=len(dados),
            etag="",
            last_modified="",
        )


def fetch_senate_senators(*args, **kwargs):
    from apps.sources.json_senado_senador import fetch_senate_senators as coleta

    return coleta(*args, **kwargs)


def senator_names():
    from apps.sources.json_senado_senador import senator_names as nomes

    return nomes()


def senator_ready(dataset):
    from apps.sources.json_senado_senador import senators_ready

    return senators_ready(dataset)


def fonte_senado(status=Source.Status.INTEGRATING):
    return Source.objects.create(
        slug="senado",
        name="Senado Federal: Dados Abertos",
        institution="Senado Federal",
        official_url="https://legis.example.org/dadosabertos",
        access_type=Source.AccessType.API,
        status=status,
    )


def make_datasets(status=Source.Status.INTEGRATING, **kwargs):
    fonte = fonte_senado(status)
    comum = {
        "source": fonte,
        "enabled": True,
        "license_basis": Dataset.LicenseBasis.OWNER_DECISION,
        "license_justification": "Decisão do dono em 2026-12-24.",
    }
    lista = Dataset.objects.create(
        slug="senadores",
        name="Senadores em exercício",
        url="https://legis.example.org/dadosabertos/senador/lista/atual.json",
        format=Dataset.Format.JSON_SENADO,
        allowed_columns=[
            "CodigoParlamentar",
            "NomeParlamentar",
            "SiglaPartidoParlamentar",
            "UfParlamentar",
            "NomeCompletoParlamentar",
        ],
        **comum,
    )
    kwargs.setdefault("allowed_columns", COLUNAS)
    identidade = Dataset.objects.create(
        slug="senadores-identidade",
        name="Identidade dos senadores (detalhe por código)",
        url=API,
        format=Dataset.Format.JSON_SENADO_SENADOR,
        **{**comum, **kwargs},
    )
    return lista, identidade


def carga_da_lista(lista, linhas, **extra):
    """Uma carga da lista de senadores com as linhas dadas (já como o leitor grava: texto)."""
    campos = {
        "state": IngestionRun.State.SUCCEEDED,
        "finished_at": timezone.now(),
        "sha256_original": "a" * 64,
        "rows_read": len(linhas),
        "rows_loaded": len(linhas),
        **extra,
    }
    run = IngestionRun.objects.create(dataset=lista, source_url=lista.url, **campos)
    RawRecord.objects.bulk_create([RawRecord(run=run, item_name="dados", values=v) for v in linhas])
    return run


def linha_da_lista(codigo, nome=NOME_CIVIL):
    return {
        "CodigoParlamentar": str(codigo),
        "NomeParlamentar": "Senador Sintético",
        "SiglaPartidoParlamentar": "XYZ",
        "UfParlamentar": "SP",
        "NomeCompletoParlamentar": nome,
    }


def fetch(tmp_path, detalhes, nomes=None, url=API, corpos=None):
    api = FakeApi(detalhes, corpos)
    nomes = {1: NOME_CIVIL} if nomes is None else nomes
    resultado = fetch_senate_senators(api, url, tmp_path / "senadores.json", nomes)
    linhas = json.loads(Path(resultado.path).read_text())["dados"]
    return api, resultado, linhas


def recusa(tmp_path, detalhes=None, nomes=None, url=API, corpos=None):
    api = FakeApi(detalhes, corpos)
    nomes = {1: NOME_CIVIL} if nomes is None else nomes
    with pytest.raises(JsonListError) as achado:
        fetch_senate_senators(api, url, tmp_path / "senadores.json", nomes)
    assert list(tmp_path.iterdir()) == [], "nenhum arquivo (nem o .bruto) fica para trás"
    return api, achado


# --- Pedido: um GET por senador, em série --------------------------------------------------------


def test_cada_senador_e_um_pedido_com_o_codigo_no_caminho_em_ordem_numerica(tmp_path):
    api, _, linhas = fetch(
        tmp_path,
        {12: detalhe(12), 3: detalhe(3), 11: detalhe(11)},
        nomes={12: "Nome 12", 3: "Nome 3", 11: "Nome 11"},
    )
    # 3 < 11 < 12 como número; como texto a ordem seria 11, 12, 3.
    assert api.calls == [f"{API}/3.json", f"{API}/11.json", f"{API}/12.json"]
    assert [linha["CodigoParlamentar"] for linha in linhas] == ["3", "11", "12"]


def test_o_maior_codigo_aceito_e_o_do_int32_e_vai_inteiro_no_caminho(tmp_path):
    api, _, _ = fetch(tmp_path, {MAX_ID: detalhe(MAX_ID)}, nomes={MAX_ID: NOME_CIVIL})
    assert api.calls == [f"{API}/2147483647.json"]


def test_cada_detalhe_e_baixado_com_o_teto_de_bytes_do_modulo(tmp_path, monkeypatch):
    from apps.sources import json_senado_senador

    assert json_senado_senador.MAX_BYTES == 5 * 1024 * 1024
    monkeypatch.setattr(json_senado_senador, "MAX_BYTES", 54_321)
    api, _, _ = fetch(
        tmp_path, {1: detalhe(1), 2: detalhe(2)}, nomes={1: NOME_CIVIL, 2: NOME_CIVIL}
    )
    assert api.max_bytes_usados == [54_321, 54_321]


@pytest.mark.parametrize("nomes", [{}, {"1": NOME_CIVIL}, {True: NOME_CIVIL}, {0: NOME_CIVIL}])
def test_codigos_ausentes_ou_invalidos_recusam_antes_de_pedir(tmp_path, nomes):
    api, _ = recusa(tmp_path, {1: detalhe(1)}, nomes=nomes)
    assert api.calls == []


def test_codigos_demais_recusam_antes_de_pedir(tmp_path, monkeypatch):
    from apps.sources import json_senado_senador

    monkeypatch.setattr(json_senado_senador, "MAX_SENATORS", 2)
    api, _ = recusa(
        tmp_path,
        {1: detalhe(1), 2: detalhe(2), 3: detalhe(3)},
        nomes={1: NOME_CIVIL, 2: NOME_CIVIL, 3: NOME_CIVIL},
    )
    assert api.calls == []


@pytest.mark.parametrize(
    "url",
    [f"{API}?x=1", f"{API}?", f"{API}#parte", f"{API}#", f"{API}/", f"{API}/?x=1"],
)
def test_url_do_conjunto_com_query_fragmento_ou_barra_final_recusa_antes_de_pedir(tmp_path, url):
    api, _ = recusa(tmp_path, {1: detalhe(1)}, url=url)
    assert api.calls == []


# --- Arquivo canônico ----------------------------------------------------------------------------


def test_o_arquivo_tem_nome_da_lista_data_e_uf_e_omite_uf_ausente(tmp_path):
    _, _, linhas = fetch(
        tmp_path,
        {1: detalhe(1, data="1970-05-06", uf="SP"), 2: detalhe(2, tem_uf=False)},
        nomes={1: NOME_CIVIL, 2: "Beto do Senado"},
    )
    assert linhas == [
        {
            "CodigoParlamentar": "1",
            "NomeCompletoParlamentar": NOME_CIVIL,
            "DataNascimento": "1970-05-06",
            "UfNaturalidade": "SP",
        },
        {
            "CodigoParlamentar": "2",
            "NomeCompletoParlamentar": "Beto do Senado",
            "DataNascimento": "1970-05-06",
        },
    ]


def test_o_arquivo_nao_leva_email_naturalidade_endereco_telefone_nem_nome_do_detalhe(tmp_path):
    _, resultado, _ = fetch(tmp_path, {1: detalhe(1)})

    texto = Path(resultado.path).read_text()
    assert NOME_CIVIL in texto
    assert SEGREDO not in texto
    for chave in (
        "EmailParlamentar",
        '"Naturalidade":',
        "EnderecoParlamentar",
        "Telefones",
        "NomeParlamentar",
    ):
        assert chave not in texto


def test_o_mesmo_conteudo_com_resposta_em_outra_ordem_e_campos_fora_nao_muda_o_sha256(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    normal = {1: detalhe(1), 2: detalhe(2)}
    trocado = {
        2: {
            "DetalheParlamentar": {
                **detalhe(2)["DetalheParlamentar"],
                "Metadados": {"Versao": "outra"},
            }
        },
        1: detalhe(1, data="1970-05-06", uf="SP"),
    }
    primeiro = fetch_senate_senators(
        FakeApi(normal), API, tmp_path / "a" / "s.json", {1: NOME_CIVIL, 2: "Beto"}
    )
    segundo = fetch_senate_senators(
        FakeApi(trocado), API, tmp_path / "b" / "s.json", {2: "Beto", 1: NOME_CIVIL}
    )
    assert primeiro.sha256 == segundo.sha256


def test_o_mudar_nome_data_ou_uf_muda_o_conteudo(tmp_path):
    def coleta(sub, *, nome=NOME_CIVIL, data="1970-05-06", uf="SP"):
        pasta = tmp_path / sub
        pasta.mkdir()
        api = FakeApi({1: detalhe(1, data=data, uf=uf)})
        resultado = fetch_senate_senators(api, API, pasta / "s.json", {1: nome})
        linha = json.loads(Path(resultado.path).read_text())["dados"][0]
        return resultado.sha256, linha

    base_sha, base = coleta("base")
    assert (base["NomeCompletoParlamentar"], base["DataNascimento"], base["UfNaturalidade"]) == (
        NOME_CIVIL,
        "1970-05-06",
        "SP",
    )
    caso_data, linha_data = coleta("data", data="1971-07-08")
    caso_uf, linha_uf = coleta("uf", uf="RJ")
    caso_nome, linha_nome = coleta("nome", nome="Outro Nome Civil")
    assert caso_data != base_sha and linha_data["DataNascimento"] == "1971-07-08"
    assert caso_data != base_sha and linha_data["UfNaturalidade"] == "SP"
    assert caso_uf != base_sha and linha_uf["DataNascimento"] == "1970-05-06"
    assert caso_uf != base_sha and linha_uf["UfNaturalidade"] == "RJ"
    assert caso_nome != base_sha and linha_nome["NomeCompletoParlamentar"] == "Outro Nome Civil"


def test_nome_data_e_uf_sao_aparados_na_coleta(tmp_path):
    _, _, linhas = fetch(
        tmp_path,
        {1: detalhe(1, data=" 1970-05-06 ", uf=" SP ")},
        nomes={1: "  Ana Maria do Senado  "},
    )
    assert linhas[0]["NomeCompletoParlamentar"] == "Ana Maria do Senado"
    assert (linhas[0]["DataNascimento"], linhas[0]["UfNaturalidade"]) == ("1970-05-06", "SP")


# --- Falha fechada -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "corpo",
    [
        b"",
        b"nao e json",
        b"[]",
        b'{"DetalheParlamentar": null}',
        b'{"DetalheParlamentar": {}}',
        b'{"DetalheParlamentar": {"Parlamentar": null}}',
        b'{"DetalheParlamentar": {"Parlamentar": {}}}',
        b'{"DetalheParlamentar": {"Parlamentar": {"DadosBasicosParlamentar": {}}}}',
        b'{"DetalheParlamentar": {"Parlamentar": {"IdentificacaoParlamentar": {}}}}',
        b'{"DetalheParlamentar": NaN}',
    ],
    ids=[
        "vazio",
        "nao_json",
        "lista_na_raiz",
        "detalhe_nulo",
        "sem_parlamentar",
        "parlamentar_nulo",
        "parlamentar_vazio",
        "sem_dados_basicos",
        "sem_identificacao",
        "constante_nan",
    ],
)
def test_resposta_fora_do_formato_recusa_a_carga_sem_gravar_nada(tmp_path, corpo):
    api, _ = recusa(tmp_path, corpos={1: corpo})
    assert api.calls == [f"{API}/1.json"]


def test_chave_repetida_no_detalhe_recusa_mesmo_com_as_duas_validas(tmp_path):
    partes = detalhe(1)["DetalheParlamentar"]
    corpo = (
        b'{"DetalheParlamentar": '
        + json.dumps(partes).encode()
        + b', "DetalheParlamentar": '
        + json.dumps(partes).encode()
        + b"}"
    )
    api, _ = recusa(tmp_path, corpos={1: corpo})
    assert api.calls == [f"{API}/1.json"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"codigo_no_corpo": "2"},
        {"codigo_no_corpo": 1},
        {"codigo_no_corpo": "01"},
        {"tem_parlamentar": False},
        {"tem_dados": False},
        {"tem_identificacao": False},
    ],
    ids=[
        "outro_codigo_texto",
        "codigo_inteiro",
        "codigo_zero_a_esquerda",
        "sem_parlamentar",
        "sem_dados_basicos",
        "sem_identificacao",
    ],
)
def test_detalhe_sem_o_codigo_pedido_ou_sem_dados_basicos_recusa(tmp_path, kwargs):
    api, _ = recusa(tmp_path, {1: detalhe(1, **kwargs)})
    assert api.calls == [f"{API}/1.json"]


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("DataNascimento", None),
        ("DataNascimento", 19700506),
        ("DataNascimento", ["1970-05-06"]),
        ("UfNaturalidade", None),
        ("UfNaturalidade", 35),
    ],
    ids=["data_nula", "data_inteira", "data_lista", "uf_nula", "uf_inteiro"],
)
def test_data_ou_uf_que_nao_e_texto_recusa_a_carga(tmp_path, campo, valor):
    corpo = detalhe(1)
    corpo["DetalheParlamentar"]["Parlamentar"]["DadosBasicosParlamentar"][campo] = valor
    api, _ = recusa(tmp_path, {1: corpo})
    assert api.calls == [f"{API}/1.json"]


@pytest.mark.parametrize(
    "valor",
    [
        "",
        "   ",
        "04/03/1970",
        "1970-3-6",
        "19700306",
        "1970-02-30",
        "1970-13-01",
        "1970-00-10",
        "1970-05-06T00:00:00",
        "Não divulgável",
        "1" * 100,
    ],
    ids=[
        "vazia",
        "espacos",
        "dd_mm_aaaa",
        "sem_zero",
        "sem_separador",
        "fevereiro_30",
        "mes_13",
        "mes_0",
        "com_hora",
        "marcador",
        "longa",
    ],
)
def test_data_fora_do_formato_recusa_a_carga(tmp_path, valor):
    api, _ = recusa(tmp_path, {1: detalhe(1, data=valor)})
    assert api.calls == [f"{API}/1.json"]


@pytest.mark.parametrize(
    "valor",
    ["sp", "Sp", "SPX", "S", "S1", "1P", "São Paulo", "1" * 100],
    ids=[
        "minuscula",
        "caixa_mista",
        "tres_letras",
        "uma_letra",
        "digito",
        "numero_no_inicio",
        "nome_estado",
        "longa",
    ],
)
def test_uf_fora_do_formato_recusa_a_carga(tmp_path, valor):
    api, _ = recusa(tmp_path, {1: detalhe(1, uf=valor)})
    assert api.calls == [f"{API}/1.json"]


def test_uf_vazia_no_detalhe_e_aceita_como_vazia(tmp_path):
    _, _, linhas = fetch(tmp_path, {1: detalhe(1, uf="")})
    assert linhas[0]["UfNaturalidade"] == ""


def test_o_teto_do_nome_civil_e_o_do_campo_do_modelo():
    from apps.legislature.models import Senator
    from apps.sources import json_senado_senador

    assert json_senado_senador.MAX_NAME_CHARS == (Senator._meta.get_field("civil_name").max_length)


def test_as_regras_de_data_e_uf_da_coleta_e_do_parser_sao_as_mesmas():
    from apps.legislature import senator_identity_parsing as parsing
    from apps.sources import json_senado_senador as coleta

    datas = [
        "1943-01-01",
        "2001-12-31",
        " 1970-05-06 ",
        "",
        "   ",
        "04/03/1970",
        "1970-3-6",
        "19700306",
        "1970-02-30",
        "1970-13-01",
        "1970-00-10",
        "1970-05-06T00:00:00",
        "Não divulgável",
        "1" * 100,
        None,
        19700506,
        True,
    ]
    ufs = [
        "",
        "   ",
        "SP",
        " SP ",
        "ZZ",
        "sp",
        "Sp",
        "SPX",
        "S",
        "S1",
        "1P",
        "São Paulo",
    ]
    errados = []

    def resultado(fn):
        try:
            return True, fn()
        except parsing.RowError, InvalidJsonError:
            return False, None

    for valor in datas:
        coleta_ok, coleta_valor = resultado(lambda v=valor: coleta._valid_date(v))
        parser_ok, parser_valor = resultado(
            lambda v=valor: parsing.parse_row(
                {
                    "CodigoParlamentar": "1",
                    "NomeCompletoParlamentar": "Ana",
                    "DataNascimento": v,
                    "UfNaturalidade": "SP",
                }
            )["birth_date"]
        )
        if (coleta_ok, coleta_valor) != (
            parser_ok,
            parser_valor.isoformat() if parser_valor else None,
        ) or (coleta_ok and coleta_valor != valor.strip()):
            errados.append(("data", valor, coleta_ok, coleta_valor, parser_ok, parser_valor))
    for valor in ufs:
        coleta_ok, coleta_valor = resultado(lambda v=valor: coleta._valid_uf(v))
        parser_ok, parser_valor = resultado(
            lambda v=valor: parsing.parse_row(
                {
                    "CodigoParlamentar": "1",
                    "NomeCompletoParlamentar": "Ana",
                    "DataNascimento": "1970-05-06",
                    "UfNaturalidade": v,
                }
            )["birth_state"]
        )
        if (coleta_ok, coleta_valor) != (parser_ok, parser_valor):
            errados.append(("uf", valor, coleta_ok, coleta_valor, parser_ok, parser_valor))
    assert not errados, errados


def test_arquivo_acima_do_teto_recusa(tmp_path, monkeypatch):
    from apps.sources import json_senado_senador

    monkeypatch.setattr(json_senado_senador, "MAX_BYTES", 10)
    api, _ = recusa(tmp_path, {1: detalhe(1)})
    assert api.calls == [f"{API}/1.json"]


def test_soma_dos_senadores_vale_o_teto_na_hora_e_nao_so_na_gravacao(tmp_path, monkeypatch):
    from apps.sources import json_list

    # O teto é o do arquivo que `write_dados` gravaria (P-37): o detalhe seguinte não é baixado
    # depois de a soma já ter passado dele. Códigos de mesmo tamanho (4 dígitos): as 2 primeiras
    # linhas cabem no teto exato; a 3ª é a que cruza. O 3º detalhe ainda é baixado porque a linha
    # dele só existe após a resposta; o 4º já não é pedido. A fronteira exata é o == `tamanho`.
    dois = {1000: NOME_CIVIL, 1001: NOME_CIVIL}
    medida = tmp_path / "medida"
    medida.mkdir()
    _, resultado, _ = fetch(medida, {1000: detalhe(1000), 1001: detalhe(1001)}, nomes=dois)
    tamanho = resultado.size_bytes

    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", tamanho)
    cabe = tmp_path / "cabe"
    cabe.mkdir()
    _, resultado_cabe, linhas = fetch(cabe, {1000: detalhe(1000), 1001: detalhe(1001)}, nomes=dois)
    assert resultado_cabe.size_bytes == tamanho
    assert resultado_cabe.path.stat().st_size == tamanho
    assert len(linhas) == 2

    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", tamanho + 1)
    nao_cabe = tmp_path / "nao-cabe"
    nao_cabe.mkdir()
    api = FakeApi({c: detalhe(c) for c in (1000, 1001, 1002, 1003)})
    with pytest.raises(InvalidJsonError, match="^arquivo grande demais$"):
        fetch_senate_senators(
            api,
            API,
            nao_cabe / "senadores.json",
            {c: NOME_CIVIL for c in (1000, 1001, 1002, 1003)},
        )
    assert api.calls == [f"{API}/1000.json", f"{API}/1001.json", f"{API}/1002.json"], (
        "não pede o quarto depois de já ter passado do teto"
    )
    assert list(nao_cabe.iterdir()) == []


def test_recusa_no_segundo_senador_nao_deixa_arquivo_do_primeiro(tmp_path):
    api = FakeApi({1: detalhe(1), 2: detalhe(2)}, corpos={3: b"{}"})
    with pytest.raises(InvalidJsonError):
        fetch_senate_senators(
            api, API, tmp_path / "s.json", {1: NOME_CIVIL, 2: NOME_CIVIL, 3: NOME_CIVIL}
        )
    assert api.calls == [f"{API}/1.json", f"{API}/2.json", f"{API}/3.json"]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("erro", "esperado"),
    [(DownloadError("HTTP 404"), DownloadError), (BlockedError("HTTP 403"), BlockedError)],
)
def test_erro_de_download_e_bloqueio_passam_sem_mudanca(tmp_path, erro, esperado):
    api = FakeApi(erros={1: erro})
    with pytest.raises(esperado):
        fetch_senate_senators(api, API, tmp_path / "s.json", {1: NOME_CIVIL})
    assert api.calls == [f"{API}/1.json"]
    assert list(tmp_path.iterdir()) == []


# --- Códigos e nomes vêm do bruto da lista -------------------------------------------------------


def test_os_codigos_e_nomes_saem_do_bruto_da_ultima_carga_bem_sucedida_da_lista():
    lista, _ = make_datasets()
    carga_da_lista(lista, [linha_da_lista(10, "Nome Dez"), linha_da_lista(3, "Nome Três")])
    falha = IngestionRun.objects.create(
        dataset=lista,
        source_url=lista.url,
        state=IngestionRun.State.FAILED,
        error_code=IngestionRun.ErrorCode.DOWNLOAD,
        finished_at=timezone.now(),
    )
    RawRecord.objects.create(run=falha, item_name="dados", values=linha_da_lista(99, "Nome Falha"))

    assert senator_names() == {3: "Nome Três", 10: "Nome Dez"}


def test_a_lista_igual_de_zero_linhas_nao_apaga_os_nomes_da_ultima_carga_com_linhas():
    lista, _ = make_datasets()
    carga_da_lista(lista, [linha_da_lista(10, "Nome Dez")])
    IngestionRun.objects.create(
        dataset=lista,
        source_url=lista.url,
        state=IngestionRun.State.SUCCEEDED,
        finished_at=timezone.now(),
        sha256_original="a" * 64,
        rows_read=1,
        rows_loaded=0,
    )

    assert senator_names() == {10: "Nome Dez"}


@pytest.mark.parametrize(
    "nome",
    ["", "   ", "Nome\nQuebrado", "Nome\x00Nulo", "N" * 101, None, 123],
    ids=["vazio", "espacos", "quebra", "nul", "101_chars", "nulo", "inteiro"],
)
def test_nome_invalido_recusa_sem_pedir_nada(tmp_path, nome):
    api, _ = recusa(tmp_path, {1: detalhe(1)}, nomes={1: nome})
    assert api.calls == []


def test_nomes_vazios_recusam_sem_pedir_nada(tmp_path):
    api, _ = recusa(tmp_path, {1: detalhe(1)}, nomes={})
    assert api.calls == []


def test_senator_names_sem_carga_bem_sucedida_da_lista_recusa():
    make_datasets()
    with pytest.raises(InvalidJsonError, match="sem carga"):
        senator_names()


def test_bruto_da_lista_sem_nome_completo_recusa(tmp_path):
    lista, _ = make_datasets()
    carga_da_lista(
        lista,
        [{"CodigoParlamentar": "1", "NomeParlamentar": "Senador Sem Nome Civil"}],
    )
    with pytest.raises(InvalidJsonError) as erro:
        senator_names()
    assert "NomeCompletoParlamentar" in str(erro.value)
    assert "Senador Sem Nome Civil" not in str(erro.value)


@pytest.mark.parametrize("codigo", ["", "0", "-1", "01", "1a", "١", str(MAX_ID + 1), "9" * 11])
def test_codigo_invalido_no_bruto_da_lista_recusa(codigo):
    lista, _ = make_datasets()
    carga_da_lista(lista, [{**linha_da_lista(1), "CodigoParlamentar": codigo}])
    with pytest.raises(InvalidJsonError):
        senator_names()


@pytest.mark.parametrize(
    "nome",
    ["", "   ", "Nome\nQuebrado", "Nome\tTab", "N" * 101, None],
    ids=["vazio", "espacos", "quebra", "tab", "101_chars", "nulo"],
)
def test_nome_invalido_no_bruto_da_lista_recusa(nome):
    # `JsonListReader` grava texto vazio para nulo na origem; o bruto real chega como `str`.
    lista, _ = make_datasets()
    carga_da_lista(lista, [{**linha_da_lista(1), "NomeCompletoParlamentar": nome}])
    with pytest.raises(InvalidJsonError, match="NomeCompletoParlamentar"):
        senator_names()


def test_nomes_conflitantes_no_bruto_da_lista_recusa():
    lista, _ = make_datasets()
    carga_da_lista(lista, [linha_da_lista(1, "Nome Um"), linha_da_lista(1, "Nome Dois")])
    with pytest.raises(InvalidJsonError, match="conflitante"):
        senator_names()


def test_lista_sem_codigos_recusa():
    lista, _ = make_datasets()
    carga_da_lista(lista, [])
    with pytest.raises(InvalidJsonError):
        senator_names()


def test_codigos_demais_no_bruto_da_lista_recusa(monkeypatch):
    from apps.sources import json_senado_senador

    lista, _ = make_datasets()
    carga_da_lista(lista, [linha_da_lista(1), linha_da_lista(2)])
    monkeypatch.setattr(json_senado_senador, "MAX_SENATORS", 1)
    with pytest.raises(InvalidJsonError, match="demais"):
        senator_names()


def test_lista_mais_nova_liberada_e_a_anterior_nao():
    lista, identidade = make_datasets()
    assert senator_ready(identidade) is False
    agora = timezone.now()

    primeira = carga_da_lista(lista, [linha_da_lista(1)], finished_at=agora)
    assert senator_ready(identidade) is True

    IngestionRun.objects.create(
        dataset=identidade,
        source_url=identidade.url,
        state=IngestionRun.State.SUCCEEDED,
        finished_at=agora + timedelta(seconds=1),
        sha256_original="b" * 64,
        rows_read=1,
        rows_loaded=1,
        started_at=agora + timedelta(seconds=1),
    )
    assert senator_ready(identidade) is False

    segunda = carga_da_lista(
        lista,
        [linha_da_lista(1)],
        sha256_original="b" * 64,
        finished_at=agora + timedelta(seconds=2),
    )
    assert segunda.pk != primeira.pk
    assert senator_ready(identidade) is True


def test_falha_na_lista_nao_libera_e_falha_no_detalhe_nao_trava():
    lista, identidade = make_datasets()
    agora = timezone.now()
    IngestionRun.objects.create(
        dataset=lista,
        source_url=lista.url,
        state=IngestionRun.State.FAILED,
        error_code=IngestionRun.ErrorCode.DOWNLOAD,
        finished_at=agora,
    )
    assert senator_ready(identidade) is False

    falha = IngestionRun.objects.create(
        dataset=identidade,
        source_url=identidade.url,
        state=IngestionRun.State.FAILED,
        error_code=IngestionRun.ErrorCode.DOWNLOAD,
        finished_at=agora + timedelta(seconds=1),
        started_at=agora + timedelta(seconds=1),
    )
    carga_da_lista(lista, [linha_da_lista(1)], finished_at=agora + timedelta(seconds=2))
    assert falha.pk and senator_ready(identidade) is True


# --- Integração com o ingest ---------------------------------------------------------------------


def test_o_ingest_grava_so_as_4_colunas_e_apaga_o_resto_do_detalhe():
    lista, identidade = make_datasets()
    carga_da_lista(lista, [linha_da_lista(1), linha_da_lista(2, "Beto do Senado")])
    api = FakeApi({1: detalhe(1, uf="SP"), 2: detalhe(2, tem_uf=False)})

    run = ingest(identidade, api)

    assert run.state == IngestionRun.State.SUCCEEDED and run.rows_loaded == 2
    gravados = [r.values for r in RawRecord.objects.filter(run=run)]
    assert all(set(v) == set(COLUNAS) for v in gravados)
    texto = json.dumps(gravados, ensure_ascii=False)
    assert SEGREDO not in texto
    assert sorted(v["CodigoParlamentar"] for v in gravados) == ["1", "2"]
    assert [v["UfNaturalidade"] for v in gravados] == ["SP", ""]
    assert all(v["NomeCompletoParlamentar"] in {NOME_CIVIL, "Beto do Senado"} for v in gravados)


def test_o_ingest_sem_lista_coletada_falha_no_esquema_sem_pedir_nada():
    _, identidade = make_datasets()
    api = FakeApi({1: detalhe(1)})

    run = ingest(identidade, api)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert api.calls == []
    assert RawRecord.objects.filter(run=run).count() == 0


def test_o_ingest_marca_detalhe_invalido_como_esquema_sem_gravar_nada():
    lista, identidade = make_datasets()
    carga_da_lista(lista, [linha_da_lista(1)])
    api = FakeApi({1: detalhe(1, tem_dados=False)})

    run = ingest(identidade, api)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.filter(run=run).count() == 0
    assert api.calls == [f"{API}/1.json"]


def test_uf_ausente_em_todos_os_detalhes_falha_no_esquema():
    # Coluna opcional pode faltar em alguns itens (8 de 81 reais), nunca em todos (ADR 0005, 6).
    lista, identidade = make_datasets()
    carga_da_lista(lista, [linha_da_lista(1), linha_da_lista(2, "Beto do Senado")])
    api = FakeApi({1: detalhe(1, tem_uf=False), 2: detalhe(2, tem_uf=False)})

    run = ingest(identidade, api)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.filter(run=run).count() == 0


def test_arquivo_igual_ao_ultimo_nao_grava_de_novo():
    lista, identidade = make_datasets()
    carga_da_lista(lista, [linha_da_lista(1)])
    primeira = ingest(identidade, FakeApi({1: detalhe(1)}))
    assert primeira.rows_loaded == 1, "controle"

    segunda = ingest(identidade, FakeApi({1: detalhe(1)}))

    assert segunda.state == IngestionRun.State.SUCCEEDED
    assert (segunda.rows_read, segunda.rows_loaded) == (0, 0)


def test_mudar_so_campo_fora_da_allowlist_no_detalhe_nao_muda_o_sha(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    primeiro = fetch_senate_senators(
        FakeApi({1: detalhe(1)}), API, tmp_path / "a" / "s.json", {1: NOME_CIVIL}
    )
    trocado = detalhe(1)
    trocado["DetalheParlamentar"]["Parlamentar"]["IdentificacaoParlamentar"]["EmailParlamentar"] = (
        "outro@example.org"
    )
    segundo = fetch_senate_senators(
        FakeApi({1: trocado}), API, tmp_path / "b" / "s.json", {1: NOME_CIVIL}
    )
    assert primeiro.sha256 == segundo.sha256


def test_o_cliente_de_bloqueio_pausa_a_fonte():
    lista, identidade = make_datasets()
    carga_da_lista(lista, [linha_da_lista(1)])
    api = FakeApi(erros={1: BlockedError("HTTP 403")})

    run = ingest(identidade, api)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.BLOCKED
    identidade.source.refresh_from_db()
    assert identidade.source.status == Source.Status.PAUSED
