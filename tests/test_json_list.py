"""Coleta da lista de deputados da Câmara (API paginada, JSON) para a camada bruta.

ADR 0005 (allowlist, falha fechada, tolerância zero, falha técnica nunca apaga), ADR 0008
(portão de licença, série, 403 pausa a fonte). O cliente é falso: escreve a página combinada no
destino ou levanta o erro combinado, sem rede. Dados todos sintéticos, no formato medido na
`/deputados` em 2026-11-10 (9 chaves por item, valores escalares, 513 itens em 6 páginas).
"""

import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from django.core.exceptions import ValidationError

from apps.sources import catalog, json_list
from apps.sources.http_client import BlockedError, DownloadError, DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.json_list import (
    DuplicateItemError,
    InvalidJsonError,
    JsonListReader,
    MissingFieldError,
    TooManyPagesError,
    fetch_pages,
)
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

pytestmark = pytest.mark.django_db

API = "https://dadosabertos.example.org/api/v2/deputados?itens=100&ordem=ASC&ordenarPor=id"
PERMITIDAS = ["id", "uri", "nome", "siglaPartido", "siglaUf", "idLegislatura"]
EMAIL = "dep.exemplo@example.org"


def item(i, **extra):
    base = {
        "id": i,
        "uri": f"https://dadosabertos.example.org/api/v2/deputados/{i}",
        "nome": f"DEPUTADO {i}",
        "siglaPartido": "XYZ",
        "siglaUf": "SP",
        "idLegislatura": 57,
        "email": EMAIL,
        "urlFoto": f"https://example.org/foto/{i}.jpg",
        "uriPartido": "https://dadosabertos.example.org/api/v2/partidos/1",
    }
    return {**base, **extra}


def pagina(*itens):
    return json.dumps({"dados": list(itens), "links": []}).encode()


class FakeApi:
    """Responde por número de `pagina=` (uma página vazia além das combinadas) ou levanta erro.

    Guarda o `max_bytes` de cada chamada, mas não o aplica: o limite em si é do `PoliteClient`
    (testado em `test_http_client.py` e, com o cliente real, em `test_ingestion.py`).
    """

    def __init__(self, paginas, erros=None):
        self.paginas = paginas
        self.erros = erros or {}
        self.calls = []
        self.max_bytes_usados = []

    def download(self, url, destination, *, max_bytes=None):
        self.calls.append(url)
        self.max_bytes_usados.append(max_bytes)
        numero = int(parse_qs(urlparse(url).query)["pagina"][0])
        if numero in self.erros:
            raise self.erros[numero]
        dados = self.paginas.get(numero, pagina())
        Path(destination).write_bytes(dados)
        return DownloadResult(
            path=Path(destination),
            sha256=hashlib.sha256(dados).hexdigest(),
            size_bytes=len(dados),
            etag="",
            last_modified="",
        )


def tres_paginas():
    return {
        1: pagina(*[item(i) for i in range(1, 101)]),
        2: pagina(*[item(i) for i in range(101, 201)]),
        3: pagina(*[item(i) for i in range(201, 214)]),
    }


def make_dataset(status=Source.Status.INTEGRATING, **kwargs):
    fonte = Source.objects.create(
        slug="camara",
        name="Câmara dos Deputados: Dados Abertos",
        institution="Câmara dos Deputados",
        official_url="https://dadosabertos.example.org",
        access_type=Source.AccessType.API,
        status=status,
    )
    kwargs.setdefault("allowed_columns", PERMITIDAS)
    kwargs.setdefault("enabled", True)
    kwargs.setdefault("license_basis", Dataset.LicenseBasis.OWNER_DECISION)
    kwargs.setdefault("license_justification", "Decisão do dono em 2026-11-10.")
    return Dataset.objects.create(
        source=fonte,
        slug="deputados",
        name="Deputados em exercício",
        url=API,
        format=Dataset.Format.JSON,
        **kwargs,
    )


def valores_gravados(run):
    return [r.values for r in RawRecord.objects.filter(run=run)]


# --- carga bem-sucedida ------------------------------------------------------------------------


def test_tres_paginas_gravam_213_registros_so_com_as_colunas_da_allowlist():
    dataset = make_dataset()
    api = FakeApi(tres_paginas())

    run = ingest(dataset, api)

    assert run.state == IngestionRun.State.SUCCEEDED
    assert (run.rows_read, run.rows_loaded) == (213, 213)
    assert len(api.calls) == 3, "a terceira página tem menos de 100: não pede a quarta"
    assert [parse_qs(urlparse(u).query)["pagina"] for u in api.calls] == [["1"], ["2"], ["3"]]
    assert all(set(v) == set(PERMITIDAS) for v in valores_gravados(run))
    assert {v["id"] for v in valores_gravados(run)} == {str(i) for i in range(1, 214)}
    assert run.error_code == ""
    assert run.sha256_original and run.size_bytes


def test_pagina_cheia_na_ponta_pede_a_seguinte_e_para_na_vazia():
    dataset = make_dataset()
    api = FakeApi({1: pagina(*[item(i) for i in range(1, 101)])})

    run = ingest(dataset, api)

    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.rows_loaded == 100
    assert len(api.calls) == 2


def test_valores_viram_texto_e_nulo_vira_vazio():
    dataset = make_dataset()
    api = FakeApi({1: pagina(item(7, idLegislatura=57, siglaPartido=None))})

    run = ingest(dataset, api)

    [valores] = valores_gravados(run)
    assert valores["id"] == "7" and valores["idLegislatura"] == "57"
    assert valores["siglaPartido"] == ""


def test_lista_vazia_falha_como_esquema_e_nao_grava_nada():
    dataset = make_dataset()

    run = ingest(dataset, FakeApi({1: pagina()}))

    assert (run.state, run.error_code, run.error_detail) == (
        IngestionRun.State.FAILED,
        IngestionRun.ErrorCode.SCHEMA,
        "a carga não tem linhas de dados.",
    )
    assert (run.rows_read, run.rows_loaded) == (0, 0)
    assert RawRecord.objects.count() == 0


# --- o que nunca entra (ADR 0005, decisões 1 e 6) -----------------------------------------------


def test_email_foto_e_uri_do_partido_sao_descartados_na_leitura():
    dataset = make_dataset()

    run = ingest(dataset, FakeApi({1: pagina(item(1), item(2))}))

    assert run.dropped_columns == ["email", "uriPartido", "urlFoto"]
    textos = json.dumps(valores_gravados(run), ensure_ascii=False)
    assert EMAIL not in textos and "foto" not in textos.lower()
    assert all(set(v) == set(PERMITIDAS) for v in valores_gravados(run))


def test_chave_nova_fora_da_allowlist_e_ignorada_e_contada():
    dataset = make_dataset()

    run = ingest(dataset, FakeApi({1: pagina(item(1, campoNovo="x"))}))

    assert run.state == IngestionRun.State.SUCCEEDED
    assert "campoNovo" in run.dropped_columns
    assert "campoNovo" not in json.dumps(valores_gravados(run))


def test_item_sem_campo_permitido_falha_fechada_e_nao_grava_nada():
    dataset = make_dataset()
    sem_uf = item(2)
    del sem_uf["siglaUf"]

    run = ingest(dataset, FakeApi({1: pagina(item(1), sem_uf)}))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.count() == 0


@pytest.mark.parametrize("valor", [{"a": 1}, [1, 2], True])
def test_valor_que_nao_e_escalar_rejeita_a_carga_inteira(valor):
    dataset = make_dataset()

    run = ingest(dataset, FakeApi({1: pagina(item(1), item(2, nome=valor))}))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.MALFORMED_ROW
    assert RawRecord.objects.count() == 0


@pytest.mark.parametrize("texto", ["a\ud800b", "\udfff"])
def test_texto_com_surrogate_solitario_recusa_como_json_invalido(tmp_path, texto):
    # `json.loads` aceita o escape; gravar em UTF-8 falharia com `UnicodeEncodeError` (`other`).
    api = FakeApi({1: pagina(item(1, nome=texto))})

    with pytest.raises(InvalidJsonError):
        fetch_pages(api, API, tmp_path / "deputados.json")


def test_o_ingest_marca_surrogate_como_esquema_e_nao_como_outro():
    dataset = make_dataset()

    run = ingest(dataset, FakeApi({1: pagina(item(1, nome="a\ud800b"))}))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA


def niveis_que_o_dumps_nao_grava():
    """Primeira profundidade (em passos de 25%) em que o `json.dumps` estoura nesta máquina."""
    niveis = 5_000
    while True:
        objeto = 1
        for _ in range(niveis):
            objeto = {"a": objeto}
        try:
            json.dumps(objeto, sort_keys=True)
        except RecursionError:
            return niveis
        niveis = niveis * 5 // 4
        # Acima disso a página passaria de `MAX_PAGE_BYTES`: sem o teto, pilha ilimitada não para.
        assert niveis < 800_000, "a pilha é grande demais para este cenário"


def test_item_que_le_mas_nao_regrava_por_aninhamento_vira_esquema(tmp_path):
    # P-43: o `json.loads` aceita mais níveis de objeto do que o `json.dumps` grava (~52 mil contra
    # ~29 mil com pilha de 8 MiB). O limite depende da pilha, então a profundidade é procurada.
    niveis = niveis_que_o_dumps_nao_grava()
    fundo = b'{"a":' * niveis + b"1" + b"}" * niveis
    corpo = pagina(item(1, x="MARCA")).replace(b'"MARCA"', fundo)
    (tmp_path / "pagina.json").write_bytes(corpo)
    # Premissa: a leitura da página passa; a falha é só na gravação.
    json_list.load_json(tmp_path / "pagina.json", json_list.MAX_PAGE_BYTES)
    dataset = make_dataset()

    run = ingest(dataset, FakeApi({1: corpo}))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert run.error_detail == "JSON aninhado demais"
    assert valores_gravados(run) == []


def test_valor_gigante_rejeita_a_carga_inteira():
    dataset = make_dataset()

    run = ingest(dataset, FakeApi({1: pagina(item(1), item(2, nome="A" * 1_000_000))}))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.MALFORMED_ROW
    assert RawRecord.objects.count() == 0


def test_mesmo_id_em_duas_paginas_falha_fechado():
    dataset = make_dataset()
    paginas = {
        1: pagina(*[item(i) for i in range(1, 101)]),
        2: pagina(item(100), item(101)),
    }

    run = ingest(dataset, FakeApi(paginas))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.count() == 0


@pytest.mark.parametrize(
    "corpo",
    [
        b"",
        b"nao e json",
        b'{"dados": [',
        b"[]",
        b'{"outra": []}',
        b'{"dados": "x"}',
        b'{"dados": [1, 2]}',
        b'{"dados": [[1]]}',
    ],
)
def test_resposta_que_nao_e_a_lista_esperada_falha_fechada(corpo):
    dataset = make_dataset()
    controle = ingest(dataset, FakeApi({1: pagina(item(1))}))
    assert controle.state == IngestionRun.State.SUCCEEDED, "controle: o formato válido funciona"
    RawRecord.objects.all().delete()

    run = ingest(dataset, FakeApi({1: corpo}))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.count() == 0


# --- falha técnica e etiqueta (ADR 0005 decisão 9; ADR 0008 decisão 5) ---------------------------


def test_erro_de_download_numa_pagina_do_meio_nao_grava_e_nao_apaga_a_carga_anterior():
    dataset = make_dataset()
    primeira = ingest(dataset, FakeApi({1: pagina(item(1), item(2))}))
    assert primeira.state == IngestionRun.State.SUCCEEDED

    paginas = {1: pagina(*[item(i) for i in range(1, 101)])}
    segunda = ingest(dataset, FakeApi(paginas, erros={2: DownloadError("500")}))

    assert segunda.state == IngestionRun.State.FAILED
    assert segunda.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert RawRecord.objects.filter(run=segunda).count() == 0
    assert RawRecord.objects.filter(run=primeira).count() == 2


def test_bloqueio_em_qualquer_pagina_pausa_a_fonte_e_para():
    dataset = make_dataset()
    api = FakeApi({1: pagina(*[item(i) for i in range(1, 101)])}, erros={2: BlockedError("403")})

    run = ingest(dataset, api)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.BLOCKED
    assert len(api.calls) == 2, "parou na página bloqueada"
    dataset.source.refresh_from_db()
    assert dataset.source.status == Source.Status.PAUSED


def test_mais_paginas_que_o_teto_falha_fechado(monkeypatch):
    monkeypatch.setattr(json_list, "MAX_PAGES", 2)
    dataset = make_dataset()
    paginas = {
        n: pagina(*[item(i) for i in range((n - 1) * 100 + 1, n * 100 + 1)]) for n in (1, 2, 3)
    }
    api = FakeApi(paginas)

    run = ingest(dataset, api)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert len(api.calls) <= 3, "não segue pedindo páginas sem fim"
    assert RawRecord.objects.count() == 0


def test_teto_de_paginas_no_fetch_levanta_erro_proprio(tmp_path):
    paginas = {n: pagina(item(2 * n - 1), item(2 * n)) for n in range(1, 10)}

    with pytest.raises(TooManyPagesError):
        fetch_pages(FakeApi(paginas), API, tmp_path / "juntas.json", page_size=2, max_pages=3)


# --- teto de bytes por página no download (o mesmo que o leitor aplica depois) --------------------


def test_cada_pagina_e_baixada_com_o_teto_de_pagina(tmp_path):
    api = FakeApi({1: pagina(item(1), item(2)), 2: pagina(item(3))})

    fetch_pages(api, API, tmp_path / "juntas.json", page_size=2)

    assert len(api.calls) == 2, "controle: as duas páginas foram baixadas"
    assert api.max_bytes_usados == [json_list.MAX_PAGE_BYTES, json_list.MAX_PAGE_BYTES]


def test_o_teto_passado_ao_download_e_o_valor_atual_da_constante(tmp_path, monkeypatch):
    monkeypatch.setattr(json_list, "MAX_PAGE_BYTES", 12_345)
    api = FakeApi({1: pagina(item(1))})

    fetch_pages(api, API, tmp_path / "juntas.json", page_size=2)

    assert api.max_bytes_usados == [12_345]


# --- mesma carga, portão e cadastro --------------------------------------------------------------


def test_mesmo_conteudo_da_ultima_carga_nao_e_relido():
    dataset = make_dataset()
    primeira = ingest(dataset, FakeApi(tres_paginas()))

    segunda = ingest(dataset, FakeApi(tres_paginas()))

    assert segunda.state == IngestionRun.State.SUCCEEDED
    assert (segunda.rows_read, segunda.rows_loaded) == (0, 0)
    assert segunda.sha256_original == primeira.sha256_original
    assert RawRecord.objects.count() == 213


def test_a_ordem_das_paginas_nao_muda_o_sha256(tmp_path):
    a = {1: pagina(item(1), item(2)), 2: pagina(item(3))}
    b = {1: pagina(item(2), item(1)), 2: pagina(item(3))}

    um = fetch_pages(FakeApi(a), API, tmp_path / "a.json", page_size=2)
    dois = fetch_pages(FakeApi(b), API, tmp_path / "b.json", page_size=2)

    assert um.sha256 == dois.sha256


def test_conjunto_nao_habilitado_nao_e_coletado():
    dataset = make_dataset(enabled=False)
    api = FakeApi(tres_paginas())

    with pytest.raises(ValueError, match="não está habilitado"):
        ingest(dataset, api)

    assert api.calls == []
    assert IngestionRun.objects.count() == 0


def test_fonte_pausada_nao_recebe_requisicao():
    dataset = make_dataset(status=Source.Status.PAUSED)
    api = FakeApi(tres_paginas())

    with pytest.raises(ValueError, match="pausada"):
        ingest(dataset, api)

    assert api.calls == []


def test_decisao_do_dono_sem_justificativa_nao_habilita():
    dataset = make_dataset(enabled=False, license_justification="")
    dataset.enabled = True

    with pytest.raises(ValidationError):
        dataset.full_clean()


def test_o_catalogo_cadastra_deputados_so_com_a_allowlist_e_sem_habilitar():
    [entrada] = [
        d for d in catalog.DATASETS if d["source"] == "camara" and d["slug"] == "deputados"
    ]

    assert entrada["slug"] == "deputados"
    assert entrada["format"] == "json"
    assert entrada["allowed_columns"] == PERMITIDAS
    assert not {"email", "urlFoto", "cpf", "nomeCivil", "dataNascimento"} & set(
        entrada["allowed_columns"]
    )
    assert entrada["license_basis"] == "owner_decision"
    assert "itens=100" in entrada["url"]
    assert not entrada.get("enabled"), "quem habilita é o dono, no admin"


# --- leitor sozinho -------------------------------------------------------------------------------


def test_leitor_devolve_so_a_allowlist_e_conta_o_que_ignorou(tmp_path):
    caminho = tmp_path / "juntas.json"
    caminho.write_bytes(pagina(item(1), item(2)))
    leitor = JsonListReader(caminho, PERMITIDAS)

    linhas = list(leitor.rows())

    assert len(linhas) == 2 and leitor.rows_read == 2 and leitor.rejected_rows == 0
    assert all(set(valores) == set(PERMITIDAS) for _, valores in linhas)
    assert leitor.ignored_columns == {"email", "urlFoto", "uriPartido"}


def test_leitor_recusa_allowlist_vazia_ou_em_texto(tmp_path):
    caminho = tmp_path / "juntas.json"
    caminho.write_bytes(pagina(item(1)))

    with pytest.raises(ValueError):
        JsonListReader(caminho, [])
    with pytest.raises(ValueError):
        JsonListReader(caminho, "id")


def test_leitor_nao_aceita_json_fora_do_formato(tmp_path):
    caminho = tmp_path / "juntas.json"
    caminho.write_bytes(b'{"dados": "x"}')

    with pytest.raises(InvalidJsonError):
        list(JsonListReader(caminho, PERMITIDAS).rows())


def test_leitor_recusa_json_acima_do_teto_de_elementos(tmp_path, monkeypatch):
    monkeypatch.setattr(json_list, "MAX_JSON_ELEMENTS", 20)
    caminho = tmp_path / "juntas.json"
    caminho.write_bytes(b'{"dados": [{"id": 1, "e": [' + b",".join([b"[]"] * 20) + b"]}]}")

    with pytest.raises(InvalidJsonError, match="^JSON com elementos demais$"):
        list(JsonListReader(caminho, PERMITIDAS).rows())


def test_carga_json_com_nomes_ignorados_acima_do_teto_falha_como_esquema():
    chave = "K" * 100_001
    dataset = make_dataset()

    run = ingest(dataset, FakeApi({1: pagina(item(1, **{chave: "v"}))}))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert run.error_detail == "nomes de colunas ignoradas com mais de 100000 caracteres"
    assert run.dropped_columns == []
    assert RawRecord.objects.count() == 0


def test_fetch_barra_id_repetido_com_erro_proprio(tmp_path):
    paginas = {1: pagina(item(1), item(2)), 2: pagina(item(2))}

    with pytest.raises(DuplicateItemError):
        fetch_pages(FakeApi(paginas), API, tmp_path / "juntas.json", page_size=2)


def test_soma_das_paginas_vale_o_teto_na_hora_e_nao_so_na_gravacao(tmp_path, monkeypatch):
    # O teto é o do arquivo que `write_dados` gravaria (P-37): a página seguinte não é baixada
    # depois de a soma já ter passado dele.
    quatro = {1: pagina(item(1), item(2)), 2: pagina(item(3), item(4))}
    tamanho = fetch_pages(FakeApi(quatro), API, tmp_path / "quatro.json", page_size=2).size_bytes
    paginas = {**quatro, 3: pagina(item(5), item(6)), 4: pagina(item(7))}

    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", tamanho)
    cabe = fetch_pages(FakeApi(quatro), API, tmp_path / "cabe.json", page_size=2)
    assert cabe.size_bytes == tamanho

    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", tamanho + 1)
    api = FakeApi(paginas)
    with pytest.raises(InvalidJsonError, match="^arquivo grande demais$"):
        fetch_pages(api, API, tmp_path / "nao-cabe.json", page_size=2)
    assert len(api.calls) == 3, "não pede a página 4 depois de já ter passado do teto"
    assert not (tmp_path / "nao-cabe.json").exists()


# --- coluna opcional: "ao menos um item da carga tem a coluna" ------------------------------------


def sem(i, coluna):
    """Item sem uma chave (a fonte não a mandou), como o Senado faz com `urlDocumento`."""
    dado = item(i)
    del dado[coluna]
    return dado


def ler(tmp_path, itens, **kwargs):
    caminho = tmp_path / "juntas.json"
    caminho.write_bytes(pagina(*itens))
    leitor = JsonListReader(caminho, PERMITIDAS, **kwargs)
    return [valores for _, valores in leitor.rows()]


def test_coluna_opcional_ausente_em_alguns_itens_vira_vazio_e_a_carga_passa(tmp_path):
    linhas = ler(
        tmp_path, [sem(1, "siglaUf"), item(2), sem(3, "siglaUf")], optional_columns=["siglaUf"]
    )

    assert [linha["siglaUf"] for linha in linhas] == ["", "SP", ""]


def test_a_coluna_so_no_ultimo_item_basta_e_a_ordem_nao_importa(tmp_path):
    linhas = ler(
        tmp_path, [sem(1, "siglaUf"), sem(2, "siglaUf"), item(3)], optional_columns=["siglaUf"]
    )

    assert [linha["siglaUf"] for linha in linhas] == ["", "", "SP"]


def test_coluna_opcional_ausente_em_todos_os_itens_falha_fechada(tmp_path):
    with pytest.raises(MissingFieldError):
        ler(tmp_path, [sem(1, "siglaUf"), sem(2, "siglaUf")], optional_columns=["siglaUf"])


def test_a_chave_presente_com_nulo_conta_como_presente(tmp_path):
    linhas = ler(tmp_path, [item(1, siglaUf=None), sem(2, "siglaUf")], optional_columns=["siglaUf"])

    assert [linha["siglaUf"] for linha in linhas] == ["", ""]


def test_so_a_coluna_declarada_opcional_e_tolerada(tmp_path):
    with pytest.raises(MissingFieldError):
        ler(tmp_path, [sem(1, "nome"), item(2)], optional_columns=["siglaUf"])


def test_a_mensagem_da_falha_cita_so_o_nome_da_coluna(tmp_path):
    with pytest.raises(MissingFieldError) as erro:
        ler(
            tmp_path,
            [sem(1, "siglaUf"), sem(2, "siglaUf")],
            optional_columns=["siglaUf"],
        )

    assert "siglaUf" in str(erro.value)
    assert "DEPUTADO" not in str(erro.value)


def test_lista_vazia_com_coluna_opcional_nao_levanta_erro(tmp_path):
    assert ler(tmp_path, [], optional_columns=["siglaUf"]) == []


@pytest.mark.parametrize(
    "opcionais", ["siglaUf", ["nao_esta_na_allowlist"], ["siglaUf", "siglaUf"]]
)
def test_opcional_em_texto_fora_da_allowlist_ou_repetido_e_recusado(tmp_path, opcionais):
    caminho = tmp_path / "juntas.json"
    caminho.write_bytes(pagina(item(1)))

    with pytest.raises(ValueError):
        JsonListReader(caminho, PERMITIDAS, optional_columns=opcionais)


def test_sem_opcionais_o_comportamento_antigo_continua(tmp_path):
    with pytest.raises(MissingFieldError):
        ler(tmp_path, [sem(1, "siglaUf"), item(2)])
