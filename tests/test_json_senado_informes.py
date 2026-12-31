"""Coleta dos informes legislativos dos processos do Senado (`/processo/{id}.json`, ADR 0037).

ADR 0005 (allowlist, falha fechada, falha técnica nunca apaga), ADR 0008 (série, portão de
licença) e ADR 0037. O cliente é falso: responde o detalhe do processo cujo id está no caminho da
URL, sem rede. Dados sintéticos, no formato medido em 2026-11-28 e 2026-11-29: o detalhe é um
OBJETO com `id` inteiro e `autuacoes` (lista de 1), e o informe traz campos que a coleta descarta
(`descricao` cita pessoas, `documentosAssociados` tem `autoria`).

A coleta devolve um arquivo `{"dados": [linha, ...]}` com uma linha plana por informe, só com
texto: `processo`, `id`, `data`, `ente_sigla` e, se existirem, `colegiado_sigla` e `situacao_sigla`
(a chave ausente é omitida, nunca `""`). Os ids vêm do BRUTO da última carga bem-sucedida de
`senado/votacoes`, sem importar `apps.legislature`.
"""

import hashlib
import json
import unicodedata
from pathlib import Path

import pytest
from django.utils import timezone

from apps.sources.http_client import BlockedError, DownloadError, DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.json_list import DuplicateItemError, InvalidJsonError
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

pytestmark = pytest.mark.django_db

API = "https://legis.example.org/dadosabertos/processo"
COLUNAS = ["processo", "id", "data", "colegiado_sigla", "ente_sigla", "situacao_sigla"]
OPCIONAIS = ["colegiado_sigla", "situacao_sigla"]
MAX_ID = 2**31 - 1
NOME_NA_DESCRICAO = "O Senador Fulano de Tal (XYZ/SP) presidiu a audiência"
NOME_NA_AUTORIA = "Beltrano de Tal, advogado da entidade"
NOME_DO_COLEGIADO = "Comissão de Constituição e Justiça"
SEGREDO = "SEGREDO"
PROCESSO_SECRETO = 7654321
INFORME_SECRETO = 9876543


def informe(i, **extra):
    base = {
        "id": i,
        "data": "2026-03-04 10:30:00",
        "colegiado": {"sigla": "CCJ", "nome": NOME_DO_COLEGIADO},
        "enteAdministrativo": {"sigla": "SACCJ", "nome": "Secretaria de Apoio à Comissão"},
        "siglaSituacaoIniciada": "AGINCL(RQ)",
        "idSituacaoIniciada": 77,
        "descricao": NOME_NA_DESCRICAO,
        "documentosAssociados": [{"autoria": NOME_NA_AUTORIA}],
    }
    return {**base, **extra}


def sem(i, chave):
    dado = informe(i)
    del dado[chave]
    return dado


def detalhe(i, informes=(), **extra):
    corpo = {
        "id": i,
        "autuacoes": [
            {"informesLegislativos": list(informes), "movimentacoes": [], "situacoes": []}
        ],
        "autoria": [{"nome": NOME_NA_AUTORIA}],
    }
    return {**corpo, **extra}


def detalhe_sem_a_chave(i):
    corpo = detalhe(i)
    del corpo["autuacoes"][0]["informesLegislativos"]
    return corpo


def com_a_autuacao(i, autuacao):
    return detalhe(i, autuacoes=autuacao)


def processo_com(informe_dado, i=5):
    return {i: detalhe(i, [informe_dado])}


class FakeApi:
    """Responde, para cada URL, o detalhe do processo pedido no caminho (`.../<id>.json`)."""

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


def ids_chamados(api):
    return [int(u.rsplit("/", 1)[1].removesuffix(".json")) for u in api.calls]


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
        "license_justification": "Decisão do dono em 2026-11-29.",
    }
    votacoes = Dataset.objects.create(
        slug="votacoes",
        name="Votações do Senado",
        url="https://legis.example.org/dadosabertos/votacao.json",
        format=Dataset.Format.JSON_SENADO_VOTACOES,
        allowed_columns=["codigoSessaoVotacao", "idProcesso"],
        **comum,
    )
    kwargs.setdefault("allowed_columns", COLUNAS)
    informes = Dataset.objects.create(
        slug="informes",
        name="Informes do Senado",
        url=API,
        format=Dataset.Format.JSON_SENADO_STEP,
        **{**comum, **kwargs},
    )
    return votacoes, informes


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


def fetch_senate_steps(*args, **kwargs):
    """A coleta, importada só ao usar: cada teste falha por si."""
    from apps.sources.json_senado_informes import fetch_senate_steps as coleta

    return coleta(*args, **kwargs)


def buscar(tmp_path, detalhes, ids=None):
    api = FakeApi(detalhes)
    resultado = fetch_senate_steps(
        api, API, tmp_path / "informes.json", list(detalhes) if ids is None else ids
    )
    linhas = json.loads(Path(resultado.path).read_text())["dados"]
    return api, resultado, linhas


def recusa(tmp_path, detalhes=None, ids=None, corpos=None, erro=InvalidJsonError):
    """A coleta recusa com `erro` e não deixa arquivo nenhum (nem o `.bruto`)."""
    api = FakeApi(detalhes, corpos)
    quais = ids if ids is not None else list({**(detalhes or {}), **(corpos or {})})
    with pytest.raises(erro) as achado:
        fetch_senate_steps(api, API, tmp_path / "informes.json", quais)
    assert list(tmp_path.iterdir()) == []
    return api, achado


# --- pedido: um GET por processo, em série --------------------------------------------------------


def test_cada_processo_e_um_pedido_com_o_id_no_caminho_em_ordem_numerica_crescente(tmp_path):
    # 3 < 11 < 12 como número; como texto a ordem seria 11, 12, 3.
    api, _, _ = buscar(tmp_path, {12: detalhe(12), 3: detalhe(3), 11: detalhe(11)})
    assert api.calls == [f"{API}/3.json", f"{API}/11.json", f"{API}/12.json"]


def test_ids_repetidos_na_entrada_sao_pedidos_uma_vez(tmp_path):
    api = FakeApi({5: detalhe(5), 6: detalhe(6)})
    fetch_senate_steps(api, API, tmp_path / "informes.json", [5, 5, 6])
    assert ids_chamados(api) == [5, 6]


def test_o_maior_id_aceito_e_o_do_int32_e_vai_inteiro_no_caminho(tmp_path):
    api, _, _ = buscar(tmp_path, {MAX_ID: detalhe(MAX_ID)})
    assert api.calls == [f"{API}/2147483647.json"]


def test_cada_detalhe_e_baixado_com_o_teto_de_bytes_do_modulo(tmp_path, monkeypatch):
    from apps.sources import json_senado_informes

    assert json_senado_informes.MAX_BYTES == 5 * 1024 * 1024
    monkeypatch.setattr(json_senado_informes, "MAX_BYTES", 54_321)
    api, _, _ = buscar(tmp_path, {1: detalhe(1), 2: detalhe(2), 3: detalhe(3)})
    assert api.max_bytes_usados == [54_321] * 3


@pytest.mark.parametrize("ruim", [True, "1", 1.0, None, 0, -1, MAX_ID + 1, [1]])
def test_id_que_nao_e_inteiro_valido_recusa_antes_de_qualquer_requisicao(tmp_path, ruim):
    # `True` e `1.0` são iguais a 1 em Python; o 5 bom vem antes e não pode ser pedido sozinho.
    api, _ = recusa(tmp_path, {5: detalhe(5), 1: detalhe(1)}, ids=[5, ruim])
    assert api.calls == []


@pytest.mark.parametrize(
    "url",
    [
        f"{API}?x=1",
        f"{API}?",
        f"{API}#parte",
        f"{API}#",
        f"{API}/",
        f"{API}/?x=1",
        f"{API}?idProcesso=1/",
    ],
)
def test_url_do_conjunto_com_query_fragmento_ou_barra_final_recusa_antes_de_pedir(tmp_path, url):
    # A URL do conjunto é a BASE (o id entra depois dela, no caminho), nunca um template.
    api = FakeApi({5: detalhe(5, [informe(1)])})
    with pytest.raises(InvalidJsonError) as achado:
        fetch_senate_steps(api, url, tmp_path / "informes.json", [5])
    assert api.calls == []
    assert list(tmp_path.iterdir()) == []
    assert "x=1" not in str(achado.value)


def test_lista_de_ids_vazia_recusa_sem_requisicao(tmp_path):
    api, _ = recusa(tmp_path, {5: detalhe(5)}, ids=[])
    assert api.calls == []


def test_301_processos_recusam_antes_de_qualquer_requisicao(tmp_path):
    ids = list(range(1, 302))
    api, _ = recusa(tmp_path, {i: detalhe(i) for i in ids}, ids=ids)
    assert api.calls == []


def test_300_processos_passam_um_pedido_cada(tmp_path):
    ids = list(range(1, 301))
    api, _, linhas = buscar(tmp_path, {i: detalhe(i, [informe(1)]) for i in ids})
    assert ids_chamados(api) == ids
    assert len(linhas) == 300


def test_o_teto_de_processos_vem_do_modulo(tmp_path, monkeypatch):
    from apps.sources import json_senado_informes

    assert json_senado_informes.MAX_PROCESSES == 300
    monkeypatch.setattr(json_senado_informes, "MAX_PROCESSES", 3)
    api, _ = recusa(tmp_path, {i: detalhe(i) for i in range(1, 5)}, ids=[1, 2, 3, 4])
    assert api.calls == []


# --- o arquivo gravado -------------------------------------------------------------------------


def test_cada_informe_vira_uma_linha_plana_so_com_texto_e_a_chave_ausente_e_omitida(tmp_path):
    completo = informe(5)
    sem_colegiado_nem_situacao = {
        **sem(7, "siglaSituacaoIniciada"),
        "data": "2026-03-05 09:00:00",
        "colegiado": {},
    }
    _, _, linhas = buscar(
        tmp_path,
        {20: detalhe(20, [completo, sem_colegiado_nem_situacao]), 3: detalhe(3, [informe(9)])},
    )

    assert linhas == [
        {
            "processo": "3",
            "id": "9",
            "data": "2026-03-04 10:30:00",
            "colegiado_sigla": "CCJ",
            "ente_sigla": "SACCJ",
            "situacao_sigla": "AGINCL(RQ)",
        },
        {
            "processo": "20",
            "id": "5",
            "data": "2026-03-04 10:30:00",
            "colegiado_sigla": "CCJ",
            "ente_sigla": "SACCJ",
            "situacao_sigla": "AGINCL(RQ)",
        },
        {"processo": "20", "id": "7", "data": "2026-03-05 09:00:00", "ente_sigla": "SACCJ"},
    ]


def test_o_arquivo_nao_leva_texto_livre_nomes_nem_autoria(tmp_path):
    _, resultado, linhas = buscar(tmp_path, {5: detalhe(5, [informe(1), informe(2), informe(3)])})
    # O arquivo vazio também "não leva" texto: as 3 linhas, com as siglas reais, têm de existir.
    assert [(linha["id"], linha["colegiado_sigla"], linha["ente_sigla"]) for linha in linhas] == [
        ("1", "CCJ", "SACCJ"),
        ("2", "CCJ", "SACCJ"),
        ("3", "CCJ", "SACCJ"),
    ]
    texto = Path(resultado.path).read_text()
    for fora in (NOME_NA_DESCRICAO, NOME_NA_AUTORIA, NOME_DO_COLEGIADO, "Secretaria de Apoio"):
        assert fora not in texto
    for chave in ("descricao", "documentosAssociados", "idSituacaoIniciada", "autoria", "nome"):
        assert chave not in texto


def test_o_arquivo_e_o_json_compacto_ordenado_com_sha256_e_tamanho_do_conteudo(tmp_path):
    api = FakeApi({4: detalhe(4, [informe(1, siglaSituacaoIniciada="AUDIÊNCIA")])})
    resultado = fetch_senate_steps(api, API, tmp_path / "informes.json", [4])

    dados = Path(resultado.path).read_bytes()
    linhas = json.loads(dados)["dados"]
    esperado = json.dumps(
        {"dados": linhas}, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    assert dados == esperado
    assert "AUDIÊNCIA".encode() in dados
    assert resultado.path == tmp_path / "informes.json"
    assert resultado.sha256 == hashlib.sha256(dados).hexdigest()
    assert resultado.size_bytes == len(dados)
    assert (resultado.etag, resultado.last_modified) == ("", "")
    assert [p.name for p in tmp_path.iterdir()] == ["informes.json"]


def test_linhas_ordenadas_por_processo_e_id_como_numero(tmp_path):
    # Como texto: "10" < "9" e "10" < "2". Como número, 9 vem antes de 10.
    _, _, linhas = buscar(
        tmp_path,
        {
            10: detalhe(10, [informe(2)]),
            9: detalhe(9, [informe(10), informe(2), informe(9)]),
        },
    )
    assert [(linha["processo"], linha["id"]) for linha in linhas] == [
        ("9", "2"),
        ("9", "9"),
        ("9", "10"),
        ("10", "2"),
    ]


def test_o_mesmo_id_de_informe_em_dois_processos_da_duas_linhas(tmp_path):
    _, _, linhas = buscar(tmp_path, {1: detalhe(1, [informe(5)]), 2: detalhe(2, [informe(5)])})
    assert [(linha["processo"], linha["id"]) for linha in linhas] == [("1", "5"), ("2", "5")]


def test_o_mesmo_conteudo_em_outra_ordem_de_ids_e_de_informes_da_o_mesmo_sha256(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    normal = {1: detalhe(1, [informe(1), informe(2)]), 2: detalhe(2, [informe(3)])}
    invertido = {2: detalhe(2, [informe(3)]), 1: detalhe(1, [informe(2), informe(1)])}

    api_a = FakeApi(normal)
    api_b = FakeApi(invertido)
    primeiro = fetch_senate_steps(api_a, API, tmp_path / "a" / "i.json", [1, 2])
    segundo = fetch_senate_steps(api_b, API, tmp_path / "b" / "i.json", [2, 1])

    assert primeiro.sha256 == segundo.sha256
    assert Path(primeiro.path).read_bytes() == Path(segundo.path).read_bytes()
    # Arquivos vazios também seriam iguais: as 3 linhas têm de existir.
    linhas = json.loads(Path(primeiro.path).read_text())["dados"]
    assert [(linha["processo"], linha["id"]) for linha in linhas] == [
        ("1", "1"),
        ("1", "2"),
        ("2", "3"),
    ]
    assert ids_chamados(api_a) == [1, 2]
    assert ids_chamados(api_b) == [1, 2]


def test_mudar_so_o_que_nao_e_projetado_nao_muda_o_sha256(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    antes = FakeApi({1: detalhe(1, [informe(1)])})
    depois = FakeApi(
        {
            1: detalhe(
                1,
                [
                    informe(
                        1,
                        descricao="texto editado",
                        documentosAssociados=[],
                        idSituacaoIniciada=999,
                        colegiado={"sigla": "CCJ", "nome": "outro nome"},
                    )
                ],
            )
        }
    )
    primeiro = fetch_senate_steps(antes, API, tmp_path / "a" / "i.json", [1])
    segundo = fetch_senate_steps(depois, API, tmp_path / "b" / "i.json", [1])
    assert primeiro.sha256 == segundo.sha256
    # Arquivos vazios também seriam iguais: a linha, com os valores projetados, tem de existir.
    for resultado in (primeiro, segundo):
        assert json.loads(Path(resultado.path).read_text())["dados"] == [
            {
                "processo": "1",
                "id": "1",
                "data": "2026-03-04 10:30:00",
                "colegiado_sigla": "CCJ",
                "ente_sigla": "SACCJ",
                "situacao_sigla": "AGINCL(RQ)",
            }
        ]


# --- chaves ausentes e opcionais -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("campo", "coluna"),
    [
        (("colegiado", {}), "colegiado_sigla"),
        (("colegiado", {"nome": NOME_DO_COLEGIADO}), "colegiado_sigla"),
        (("siglaSituacaoIniciada", None), "situacao_sigla"),
    ],
    ids=["colegiado vazio", "colegiado sem sigla", "sem situacao"],
)
def test_coluna_opcional_ausente_na_fonte_e_omitida_nunca_vazia_nem_nula(tmp_path, campo, coluna):
    chave, valor = campo
    dado = sem(1, chave) if valor is None else informe(1, **{chave: valor})
    _, _, linhas = buscar(tmp_path, processo_com(dado))

    assert len(linhas) == 1
    assert coluna not in linhas[0]
    assert set(linhas[0]) == set(COLUNAS) - {coluna}


def test_informe_sem_a_chave_colegiado_tambem_omite_a_coluna(tmp_path):
    _, _, linhas = buscar(tmp_path, processo_com(sem(1, "colegiado")))
    assert "colegiado_sigla" not in linhas[0]
    assert linhas[0]["ente_sigla"] == "SACCJ"


def test_informes_ausente_ou_vazio_valem_zero_linhas_sem_recusar(tmp_path):
    _, _, linhas = buscar(
        tmp_path,
        {1: detalhe_sem_a_chave(1), 2: detalhe(2, []), 3: detalhe(3, [informe(8)])},
    )
    assert [(linha["processo"], linha["id"]) for linha in linhas] == [("3", "8")]


# --- siglas ------------------------------------------------------------------------------------

ONDE = {"colegiado": "colegiado_sigla", "ente": "ente_sigla", "situacao": "situacao_sigla"}


def com_sigla(onde, valor):
    if onde == "colegiado":
        return informe(1, colegiado={"sigla": valor})
    if onde == "ente":
        return informe(1, enteAdministrativo={"sigla": valor})
    return informe(1, siglaSituacaoIniciada=valor)


@pytest.mark.parametrize("onde", list(ONDE))
@pytest.mark.parametrize(
    "valor",
    [
        "Mesa",
        "AUDIÊNCIA",
        "AGINCL(RQ)",
        "APRCD(DT)",
        "APROV_APRES_PLEN",
        "ação",
        "a-b",
        "CI",
        "1A",
        "X" * 40,
        "é" * 40,
    ],
)
def test_sigla_de_letras_digitos_sublinhado_hifen_e_parenteses_passa(tmp_path, onde, valor):
    _, _, linhas = buscar(tmp_path, processo_com(com_sigla(onde, valor)))
    assert linhas[0][ONDE[onde]] == valor


@pytest.mark.parametrize("onde", list(ONDE))
@pytest.mark.parametrize("valor", ["CCß", "CCÆ", "CCı", "CCſ"])
def test_letra_latina_fora_do_ascii_passa_na_sigla(tmp_path, onde, valor):
    """O nome Unicode de `ß`, `Æ`, `ı` e `ſ` começa com LATIN: são letras latinas e passam.

    Decisão registrada (a mesma do T2, `senate_step_parsing.py` do PR #449). O valor gravado é o
    de entrada: o NFC não muda nenhuma das 4 (`ſ` só vira `s` no NFKC, que a coleta não usa).
    """
    assert unicodedata.normalize("NFC", valor) == valor
    _, _, linhas = buscar(tmp_path, processo_com(com_sigla(onde, valor)))
    assert linhas[0][ONDE[onde]] == valor


@pytest.mark.parametrize("onde", list(ONDE))
@pytest.mark.parametrize("valor", ["CCª", "CCº"])
def test_indicador_ordinal_nao_e_letra_latina_e_recusa_a_sigla(tmp_path, onde, valor):
    """`ª` e `º` são letras para o Python (`isalpha`), mas o nome Unicode é FEMININE/MASCULINE
    ORDINAL INDICATOR, sem LATIN: recusam.

    Decisão registrada (a mesma do T2, `senate_step_parsing.py` do PR #449), a rever com o dono se
    a fonte trouxer uma sigla como "1ª".
    """
    assert valor[-1].isalpha()
    assert not unicodedata.name(valor[-1]).startswith("LATIN")
    recusa(tmp_path, processo_com(com_sigla(onde, valor)))


@pytest.mark.parametrize("onde", list(ONDE))
@pytest.mark.parametrize("forma", ["NFC", "NFD"])
def test_sigla_acentuada_e_gravada_normalizada_em_nfc_seja_qual_for_a_forma_de_entrada(
    tmp_path, onde, forma
):
    # Na forma NFD o `Ê` chega como `E` + acento combinante (2 caracteres); grava-se o NFC (1).
    entrada = unicodedata.normalize(forma, "AUDIÊNCIA")
    assert (len(entrada) == len("AUDIÊNCIA")) == (forma == "NFC")
    _, resultado, linhas = buscar(tmp_path, processo_com(com_sigla(onde, entrada)))
    assert linhas[0][ONDE[onde]] == unicodedata.normalize("NFC", "AUDIÊNCIA")
    assert unicodedata.normalize("NFD", "AUDIÊNCIA") not in Path(resultado.path).read_text()


@pytest.mark.parametrize("onde", list(ONDE))
def test_o_teto_de_40_caracteres_conta_depois_da_normalizacao_nfc(tmp_path, onde):
    # 40 é o teto do ADR 0037 (decisão 6) e do modelo do T2; o maior valor medido tem 16.
    cabe = unicodedata.normalize("NFD", "É" * 40)  # 80 caracteres antes, 40 depois
    assert len(cabe) == 80
    _, _, linhas = buscar(tmp_path, processo_com(com_sigla(onde, cabe)))
    assert linhas[0][ONDE[onde]] == "É" * 40
    (tmp_path / "x").mkdir()
    recusa(tmp_path / "x", processo_com(com_sigla(onde, unicodedata.normalize("NFD", "É" * 41))))


@pytest.mark.parametrize("onde", list(ONDE))
@pytest.mark.parametrize(
    "valor",
    [
        "",
        " ",
        "a b",
        "A" * 41,
        "é" * 41,
        "1234",
        "12345678901",
        "123-45",
        "()",
        "_",
        "-",
        "CCЈ",
        "ССJ",
        "ΑBC",
        "漢字",
        "ª",
        "AB\n",
        "\nAB",
        "A\x00B",
        "A\tB",
        "AB.",
        "A/B",
        "A,B",
        "A;B",
        "<b>",
        "A'B",
        'A"B',
        "A\ud800B",
        "\udfff",
        "１２",
        "A²",
        "A​B",
        "A B",
        "A B",
        None,
        5,
        True,
        1.5,
        ["CCJ"],
        {"sigla": "CCJ"},
    ],
)
def test_sigla_fora_do_formato_ou_que_nao_e_texto_recusa_a_carga(tmp_path, onde, valor):
    recusa(tmp_path, processo_com(com_sigla(onde, valor)))


def test_enteadministrativo_sem_sigla_recusa_mesmo_com_nome(tmp_path):
    recusa(tmp_path, processo_com(informe(1, enteAdministrativo={"nome": "Secretaria"})))
    recusa(tmp_path, processo_com(informe(1, enteAdministrativo={})))


@pytest.mark.parametrize("ruim", [None, [], ["SACCJ"], "SACCJ", 5])
def test_enteadministrativo_que_nao_e_objeto_recusa(tmp_path, ruim):
    recusa(tmp_path, processo_com(informe(1, enteAdministrativo=ruim)))


def test_enteadministrativo_ausente_recusa(tmp_path):
    recusa(tmp_path, processo_com(sem(1, "enteAdministrativo")))


@pytest.mark.parametrize("ruim", [None, [], ["CCJ"], "CCJ", 5])
def test_colegiado_que_nao_e_objeto_recusa(tmp_path, ruim):
    recusa(tmp_path, processo_com(informe(1, colegiado=ruim)))


# --- o informe: id, data, tipo -----------------------------------------------------------------


@pytest.mark.parametrize("bom", [1, 2, MAX_ID])
def test_id_de_informe_inteiro_de_1_ao_int32_passa(tmp_path, bom):
    _, _, linhas = buscar(tmp_path, processo_com(informe(bom)))
    assert linhas[0]["id"] == str(bom)


@pytest.mark.parametrize("ruim", [True, False, "1", 1.0, 1.5, None, 0, -1, MAX_ID + 1, [1]])
def test_id_de_informe_que_nao_e_inteiro_valido_recusa(tmp_path, ruim):
    recusa(tmp_path, processo_com(informe(1, id=ruim)))


def test_informe_sem_id_recusa(tmp_path):
    recusa(tmp_path, processo_com(sem(1, "id")))


@pytest.mark.parametrize("ruim", [1, "x", None, [], ["a"], True])
def test_informe_que_nao_e_objeto_recusa(tmp_path, ruim):
    recusa(tmp_path, {5: detalhe(5, [informe(1), ruim])})


@pytest.mark.parametrize(
    "bom",
    [
        "2026-03-04 10:30:00",
        "2024-02-29 12:00:00",
        "2026-01-01 00:00:00",
        "1988-01-01 00:00:00",
        "2100-12-31 23:59:59",
    ],
)
def test_data_no_formato_do_senado_passa(tmp_path, bom):
    _, _, linhas = buscar(tmp_path, processo_com(informe(1, data=bom)))
    assert linhas[0]["data"] == bom


@pytest.mark.parametrize(
    "ruim",
    [
        "2026-03-04T10:30:00",
        "2026-03-04",
        "04/03/2026 10:30:00",
        "2026-13-04 10:30:00",
        "2026-02-30 10:30:00",
        "2025-02-29 10:30:00",
        "2026-03-04 24:00:00",
        "2026-03-04 10:60:00",
        "2026-03-04 10:30:60",
        "0000-01-01 00:00:00",
        "0001-01-01 00:00:00",
        "1987-12-31 23:59:59",
        "2101-01-01 00:00:00",
        "9999-12-31 23:59:59",
        "2026-03-04 10:30:00\n",
        " 2026-03-04 10:30:00",
        "2026-03-04 10:30:00.123",
        "2026-03-04  10:30:00",
        "２０２６-03-04 10:30:00",
        "",
        None,
        20260304,
        ["2026-03-04 10:30:00"],
    ],
)
def test_data_fora_do_formato_ou_impossivel_recusa(tmp_path, ruim):
    recusa(tmp_path, processo_com(informe(1, data=ruim)))


def test_informe_sem_data_recusa(tmp_path):
    recusa(tmp_path, processo_com(sem(1, "data")))


# --- o corpo: forma e id -----------------------------------------------------------------------


@pytest.mark.parametrize("corpo", [b"[]", b'"x"', b"null", b"5", b"nao e json", b"", b"{"])
def test_corpo_que_nao_e_um_objeto_json_recusa(tmp_path, corpo):
    recusa(tmp_path, corpos={5: corpo}, ids=[5])


def test_json_muito_aninhado_recusa_como_json_invalido_pelo_recursion_error(tmp_path):
    # Premissa afirmada: a recusa vem de um `RecursionError` do `json.loads`, e não de outro erro.
    corpo = b"[" * 200_000
    _, achado = recusa(tmp_path, corpos={5: corpo}, ids=[5])
    assert isinstance(achado.value.__context__, RecursionError)


def test_arquivo_maior_que_o_teto_recusa_mesmo_que_o_cliente_o_tenha_gravado(tmp_path, monkeypatch):
    # O cliente falso ignora `max_bytes`: quem recusa é o `stat` do próprio módulo.
    from apps.sources import json_senado_informes

    corpo = json.dumps(detalhe(5, [informe(1)])).encode()
    assert len(corpo) > 100
    monkeypatch.setattr(json_senado_informes, "MAX_BYTES", 100)
    recusa(tmp_path, corpos={5: corpo}, ids=[5])


@pytest.mark.parametrize("constante", ["NaN", "Infinity", "-Infinity"])
def test_constante_nao_json_recusa_ate_num_campo_que_a_coleta_descarta(tmp_path, constante):
    texto = json.dumps(detalhe(5, [informe(1)])).replace(
        '"idSituacaoIniciada": 77', f'"idSituacaoIniciada": {constante}'
    )
    assert constante in texto
    recusa(tmp_path, corpos={5: texto.encode()}, ids=[5])


def test_chave_repetida_no_objeto_recusa_ate_em_campo_que_a_coleta_descarta(tmp_path):
    # Sem o gancho que recusa chave duplicada, a última vence e nada mais falharia.
    informe_com_descricao_dupla = json.dumps(informe(1)).replace(
        '"descricao"', '"descricao": "x", "descricao"'
    )
    texto = (
        f'{{"id": 5, "autuacoes": [{{"informesLegislativos": [{informe_com_descricao_dupla}]}}]}}'
    )
    assert texto.count('"descricao"') == 2
    recusa(tmp_path, corpos={5: texto.encode()}, ids=[5], erro=DuplicateItemError)


def test_chave_repetida_no_topo_do_detalhe_recusa(tmp_path):
    texto = '{"id": 5, "id": 5, "autuacoes": [{"informesLegislativos": []}]}'
    recusa(tmp_path, corpos={5: texto.encode()}, ids=[5], erro=DuplicateItemError)


@pytest.mark.parametrize("devolvido", [6, 4, True, "5", 5.0, None, [5]])
def test_id_do_corpo_diferente_do_pedido_ou_que_nao_e_inteiro_recusa(tmp_path, devolvido):
    # Pedido 5; cache de borda ou erro da fonte atribuiria os informes ao processo errado.
    # `True` não é o id 1: o pedido é 1 no caso `True`.
    pedido = 1 if devolvido is True else 5
    recusa(tmp_path, {pedido: detalhe(pedido, [informe(1)], id=devolvido)})


def test_corpo_sem_id_recusa(tmp_path):
    corpo = detalhe(5, [informe(1)])
    del corpo["id"]
    recusa(tmp_path, {5: corpo})


@pytest.mark.parametrize("quantas", [0, 2, 3])
def test_autuacoes_que_nao_tem_exatamente_uma_recusa(tmp_path, quantas):
    autuacao = {"informesLegislativos": [informe(1)]}
    recusa(tmp_path, {5: com_a_autuacao(5, [autuacao] * quantas)})


@pytest.mark.parametrize("ruim", [None, {}, "x", 5, [5], [None], [[]]])
def test_autuacoes_que_nao_e_lista_de_um_objeto_recusa(tmp_path, ruim):
    recusa(tmp_path, {5: com_a_autuacao(5, ruim)})


def test_corpo_sem_autuacoes_recusa(tmp_path):
    corpo = detalhe(5)
    del corpo["autuacoes"]
    recusa(tmp_path, {5: corpo})


@pytest.mark.parametrize("ruim", [None, {}, {"id": 1}, "x", 5, True])
def test_informes_presente_e_que_nao_e_lista_recusa_inclusive_nulo(tmp_path, ruim):
    recusa(tmp_path, {5: com_a_autuacao(5, [{"informesLegislativos": ruim}])})


# --- cópias e conflito -------------------------------------------------------------------------


def test_copia_exata_na_mesma_resposta_vale_uma_linha(tmp_path):
    _, _, linhas = buscar(
        tmp_path, {5: detalhe(5, [informe(1), informe(2), informe(1), informe(1)])}
    )
    assert [linha["id"] for linha in linhas] == ["1", "2"]


def test_so_os_campos_nao_projetados_diferentes_nao_contam_como_conflito(tmp_path):
    outra_copia = informe(
        1,
        descricao="texto editado",
        documentosAssociados=[],
        idSituacaoIniciada=999,
        colegiado={"sigla": "CCJ", "nome": "outro nome"},
        enteAdministrativo={"sigla": "SACCJ", "nome": "outro nome"},
    )
    _, _, linhas = buscar(tmp_path, {5: detalhe(5, [informe(1), outra_copia])})
    assert len(linhas) == 1


@pytest.mark.parametrize(
    "outra",
    [
        {"data": "2026-03-04 10:30:01"},
        {"enteAdministrativo": {"sigla": "SACCJ2"}},
        {"colegiado": {"sigla": "CAE"}},
        {"colegiado": {}},
        {"siglaSituacaoIniciada": "TRAMITA"},
        {"siglaSituacaoIniciada": None},
    ],
    ids=["data", "ente", "colegiado", "colegiado vazio", "situacao", "sem situacao"],
)
def test_mesmo_id_com_campo_projetado_diferente_na_mesma_resposta_recusa(tmp_path, outra):
    copia = informe(1, **outra)
    if outra.get("siglaSituacaoIniciada", "") is None:
        del copia["siglaSituacaoIniciada"]
    recusa(tmp_path, {5: detalhe(5, [informe(1), copia])}, erro=DuplicateItemError)


def test_o_mesmo_id_com_conteudo_diferente_em_processos_diferentes_nao_recusa(tmp_path):
    _, _, linhas = buscar(
        tmp_path,
        {
            1: detalhe(1, [informe(5, data="2026-03-04 10:30:00")]),
            2: detalhe(2, [informe(5, data="2026-03-09 08:00:00")]),
        },
    )
    assert [linha["data"] for linha in linhas] == ["2026-03-04 10:30:00", "2026-03-09 08:00:00"]


def test_2000_informes_brutos_por_processo_passam_e_2001_recusam_mesmo_sendo_copias(tmp_path):
    # Cópias do mesmo informe: distintos = 1. O teto conta os BRUTOS (ADR 0037, decisão 11).
    _, _, linhas = buscar(tmp_path, {5: detalhe(5, [informe(1)] * 2000)})
    assert len(linhas) == 1

    (tmp_path / "sobra").mkdir()
    recusa(tmp_path / "sobra", {5: detalhe(5, [informe(1)] * 2001)})


def test_o_teto_de_informes_por_processo_vem_do_modulo(tmp_path, monkeypatch):
    from apps.sources import json_senado_informes

    assert json_senado_informes.MAX_STEPS_PER_PROCESS == 2000
    monkeypatch.setattr(json_senado_informes, "MAX_STEPS_PER_PROCESS", 2)
    recusa(tmp_path, {5: detalhe(5, [informe(1), informe(2), informe(3)])})


# --- carga sem nenhuma linha -------------------------------------------------------------------


@pytest.mark.parametrize("quantos", [1, 2, 9, 10, 12])
def test_nenhum_processo_com_a_chave_dos_informes_recusa_a_carga_qualquer_que_seja_o_numero(
    tmp_path, quantos
):
    # A fonte pode ter renomeado a chave: sem isto a carga fecharia `succeeded` com 0 linhas.
    recusa(tmp_path, {i: detalhe_sem_a_chave(i) for i in range(1, quantos + 1)})


def test_chave_dos_informes_renomeada_em_todos_os_processos_recusa(tmp_path):
    def renomeado(i):
        corpo = detalhe(i, [informe(1)])
        autuacao = corpo["autuacoes"][0]
        autuacao["informes"] = autuacao.pop("informesLegislativos")
        return corpo

    api, _ = recusa(tmp_path, {i: renomeado(i) for i in range(1, 4)})
    assert ids_chamados(api) == [1, 2, 3]


@pytest.mark.parametrize("quantos", [1, 9])
def test_menos_de_10_processos_com_a_chave_vazia_em_todos_passam_com_zero_linhas(tmp_path, quantos):
    # Abaixo do limiar (ADR 0037, decisão 9: "dezenas de processos"), a coleta aceita zero
    # informes; a ingestão recusa a carga com 0 linhas (P-55, Sessão 337).
    api, _, linhas = buscar(tmp_path, {i: detalhe(i, []) for i in range(1, quantos + 1)})
    assert linhas == []
    assert ids_chamados(api) == list(range(1, quantos + 1))


@pytest.mark.parametrize("quantos", [10, 12])
def test_10_ou_mais_processos_com_a_chave_vazia_em_todos_recusam_a_carga(tmp_path, quantos):
    # A 2ª cláusula da decisão 9: a fonte devolve `[]` para todos e a carga fecharia `succeeded`
    # com 0 linhas ("Em dia" no painel). A chave EXISTE em todos: só esta regra recusa.
    # Ids fora de 1..n, para a mensagem não coincidir com a contagem por acaso.
    ids = [PROCESSO_SECRETO + n for n in range(quantos)]
    api, achado = recusa(tmp_path, {i: detalhe(i, []) for i in ids})
    assert ids_chamados(api) == ids
    mensagem = str(achado.value)
    assert str(quantos) in mensagem
    assert not [i for i in ids if str(i) in mensagem]


def test_9_processos_sem_a_chave_e_1_com_lista_vazia_tambem_recusam(tmp_path):
    # 10 processos, 1 com a chave (passa na 1ª cláusula) e zero informes: a 2ª recusa.
    detalhes = {i: detalhe_sem_a_chave(i) for i in range(1, 10)}
    detalhes[10] = detalhe(10, [])
    api, _ = recusa(tmp_path, detalhes)
    assert ids_chamados(api) == list(range(1, 11))


def test_9_processos_com_lista_vazia_e_1_com_informe_passam(tmp_path):
    detalhes = {i: detalhe(i, []) for i in range(1, 10)}
    detalhes[10] = detalhe(10, [informe(1)])
    _, _, linhas = buscar(tmp_path, detalhes)
    assert [(linha["processo"], linha["id"]) for linha in linhas] == [("10", "1")]


def test_o_limiar_de_processos_para_recusar_zero_informes_vem_do_modulo(tmp_path, monkeypatch):
    from apps.sources import json_senado_informes

    assert json_senado_informes.MIN_PROCESSES_FOR_EMPTY_REFUSAL == 10
    monkeypatch.setattr(json_senado_informes, "MIN_PROCESSES_FOR_EMPTY_REFUSAL", 2)
    recusa(tmp_path, {1: detalhe(1, []), 2: detalhe(2, [])})
    (tmp_path / "um").mkdir()
    _, _, linhas = buscar(tmp_path / "um", {1: detalhe(1, [])})
    assert linhas == []


def test_1_processo_com_a_chave_e_informes_e_9_sem_a_chave_passam(tmp_path):
    detalhes = {i: detalhe_sem_a_chave(i) for i in range(1, 10)}
    detalhes[10] = detalhe(10, [informe(1)])
    _, _, linhas = buscar(tmp_path, detalhes)
    assert [linha["processo"] for linha in linhas] == ["10"]


# --- tetos da carga: linhas e chaves novas ---------------------------------------------------


def informes_baratos(quantos):
    return [informe(j, descricao="", documentosAssociados=[]) for j in range(1, quantos + 1)]


def test_50000_linhas_passam_e_50001_recusam_sem_arquivo(tmp_path):
    from apps.sources import json_senado_informes

    assert json_senado_informes.MAX_ITEMS == 50_000
    cheio = informes_baratos(2000)
    detalhes = {i: detalhe(i, cheio) for i in range(1, 26)}  # 25 x 2.000 = 50.000

    api, _, linhas = buscar(tmp_path, detalhes)
    assert len(linhas) == 50_000
    assert len(api.calls) == 25

    (tmp_path / "mais").mkdir()
    detalhes[26] = detalhe(26, [informe(1)])
    recusa(tmp_path / "mais", detalhes)


def test_o_teto_de_linhas_e_conferido_a_cada_processo_e_nao_so_no_fim(tmp_path, monkeypatch):
    from apps.sources import json_senado_informes

    monkeypatch.setattr(json_senado_informes, "MAX_ITEMS", 3)
    detalhes = {i: detalhe(i, [informe(1), informe(2)]) for i in range(1, 5)}
    api, _ = recusa(tmp_path, detalhes)
    assert ids_chamados(api) == [1, 2]


def test_soma_dos_informes_vale_o_teto_na_hora_e_nao_so_na_gravacao(tmp_path, monkeypatch):
    from apps.sources import json_list

    # O teto é o do arquivo que `write_dados` gravaria (P-37): o processo seguinte não é baixado
    # depois de a soma já ter passado dele. As 3 primeiras linhas cabem no teto exato (2 + 1);
    # a 4ª cruza dentro do 2º processo (2 + 2 informes), então ele já cai ali, sem pedir o 3º.
    medidas = {
        1000: detalhe(1000, [informe(1), informe(2)]),
        1001: detalhe(1001, [informe(1)]),
    }
    medida = tmp_path / "medida"
    medida.mkdir()
    _, resultado, _ = buscar(medida, medidas)
    tamanho = resultado.size_bytes

    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", tamanho)
    cabe = tmp_path / "cabe"
    cabe.mkdir()
    _, resultado_cabe, linhas = buscar(cabe, medidas)
    assert resultado_cabe.size_bytes == tamanho
    assert resultado_cabe.path.stat().st_size == tamanho
    assert len(linhas) == 3

    monkeypatch.setattr(json_list, "MAX_FILE_BYTES", tamanho + 1)
    nao_cabe = tmp_path / "nao-cabe"
    nao_cabe.mkdir()
    detalhes = {
        1000: detalhe(1000, [informe(1), informe(2)]),
        1001: detalhe(1001, [informe(1), informe(2)]),
        1002: detalhe(1002, [informe(1)]),
    }
    api, achado = recusa(nao_cabe, detalhes)
    assert str(achado.value) == "arquivo grande demais"
    assert ids_chamados(api) == [1000, 1001], (
        "não pede o terceiro processo depois de já ter passado do teto"
    )


def chaves_novas(quantas, prefixo="k"):
    return {f"{prefixo}{n}": "v" for n in range(quantas)}


def test_8_chaves_novas_num_informe_passam_e_9_recusam(tmp_path):
    _, _, linhas = buscar(tmp_path, processo_com(informe(1, **chaves_novas(8))))
    assert sorted(c for c in linhas[0] if c.startswith("?")) == sorted(f"?k{n}" for n in range(8))

    (tmp_path / "mais").mkdir()
    recusa(tmp_path / "mais", processo_com(informe(1, **chaves_novas(9))))


def test_9_nomes_inseguros_num_informe_tambem_contam_para_o_teto_de_8(tmp_path):
    inseguros = {f"a-{n}": "v" for n in range(9)}
    recusa(tmp_path, processo_com(informe(1, **inseguros)))


@pytest.mark.parametrize(
    ("distintas", "recusa_esperada"), [(32, False), (33, True)], ids=["32 passam", "33 recusam"]
)
def test_32_chaves_novas_distintas_na_carga_passam_e_33_recusam(
    tmp_path, distintas, recusa_esperada
):
    # Uma chave por processo (nenhum processo chega perto do teto de 8 por informe).
    detalhes = {n + 1: detalhe(n + 1, [informe(1, **{f"campo{n}": "v"})]) for n in range(distintas)}
    if recusa_esperada:
        recusa(tmp_path, detalhes)
    else:
        _, _, linhas = buscar(tmp_path, detalhes)
        assert len({c for linha in linhas for c in linha if c.startswith("?")}) == 32


@pytest.mark.parametrize(
    ("seguras", "recusa_esperada"), [(31, False), (32, True)], ids=["31+1 passam", "32+1 recusam"]
)
def test_a_coluna_fixa_do_nome_inseguro_conta_no_teto_de_32_da_carga(
    tmp_path, seguras, recusa_esperada
):
    # Processo 1: um nome inseguro (vira `?_nome_invalido`); os demais: uma chave segura cada.
    detalhes = {1: detalhe(1, [informe(1, **{"a-b": "v"})])}
    for n in range(seguras):
        detalhes[n + 2] = detalhe(n + 2, [informe(1, **{f"campo{n}": "v"})])
    if recusa_esperada:
        api, _ = recusa(tmp_path, detalhes)
        assert len(api.calls) == seguras + 1
    else:
        _, _, linhas = buscar(tmp_path, detalhes)
        colunas = {c for linha in linhas for c in linha if c.startswith("?")}
        assert len(colunas) == 32
        assert "?_nome_invalido" in colunas


def test_chave_real_chamada_nome_invalido_cai_na_mesma_coluna_fixa_e_conta_uma_vez(tmp_path):
    # Comportamento aceito: a chave segura `_nome_invalido` vira `?_nome_invalido`, a MESMA coluna
    # fixa do nome rejeitado. Sem erro e uma coluna só; a única perda é que o `dropped_columns`
    # mistura "chave segura chamada _nome_invalido" com "nome rejeitado".
    detalhes = {1: detalhe(1, [informe(1, _nome_invalido="v", **{"a-b": "v"})])}
    for n in range(31):
        detalhes[n + 2] = detalhe(n + 2, [informe(1, **{f"campo{n}": "v"})])
    _, _, linhas = buscar(tmp_path, detalhes)
    assert [c for c in linhas[0] if c.startswith("?")] == ["?_nome_invalido"]
    assert linhas[0]["?_nome_invalido"] == ""
    assert len({c for linha in linhas for c in linha if c.startswith("?")}) == 32


def test_o_teto_de_8_chaves_novas_vale_por_informe_bruto_e_a_linha_junta_as_copias(tmp_path):
    # Duas cópias do mesmo `id`, 8 chaves novas diferentes em cada: cada cópia cabe no teto, e a
    # linha única leva as 16 colunas `?` (o teto de 32 da carga continua valendo).
    copias = [informe(1, **chaves_novas(8, "a")), informe(1, **chaves_novas(8, "b"))]
    _, _, linhas = buscar(tmp_path, {5: detalhe(5, copias)})
    assert len(linhas) == 1
    assert len([c for c in linhas[0] if c.startswith("?")]) == 16


def test_a_mesma_chave_nova_em_todos_os_processos_conta_uma_vez(tmp_path):
    detalhes = {i: detalhe(i, [informe(1, campoNovo="v")]) for i in range(1, 41)}
    _, _, linhas = buscar(tmp_path, detalhes)
    assert len(linhas) == 40


def test_o_nome_inseguro_conta_uma_vez_mesmo_com_muitos_na_carga(tmp_path):
    detalhes = {
        i: detalhe(i, [informe(1, **{f"a-{i}": "v"})]) for i in range(1, 41)
    }  # 40 nomes inseguros diferentes, 1 coluna só
    _, _, linhas = buscar(tmp_path, detalhes)
    assert {c for linha in linhas for c in linha if c.startswith("?")} == {"?_nome_invalido"}


# --- erros do cliente e arquivos ---------------------------------------------------------------


def test_erro_de_download_e_bloqueio_passam_sem_mudanca(tmp_path):
    for erro in (DownloadError("falhou"), BlockedError("bloqueado")):
        api = FakeApi({5: detalhe(5)}, erros={5: erro})
        with pytest.raises(type(erro)) as achado:
            fetch_senate_steps(api, API, tmp_path / "informes.json", [5])
        assert achado.value is erro
    assert list(tmp_path.iterdir()) == []


def test_404_num_processo_do_meio_desfaz_a_carga_e_nao_pede_os_seguintes(tmp_path):
    detalhes = {1: detalhe(1, [informe(1)]), 3: detalhe(3, [informe(1)])}
    api = FakeApi(detalhes)  # o 2 não existe: o falso responde 404 (`DownloadError`)

    with pytest.raises(DownloadError):
        fetch_senate_steps(api, API, tmp_path / "informes.json", [1, 2, 3])

    assert ids_chamados(api) == [1, 2]
    assert list(tmp_path.iterdir()) == []


def test_recusa_no_segundo_processo_nao_deixa_arquivo_do_primeiro(tmp_path):
    recusa(tmp_path, {1: detalhe(1, [informe(1)]), 2: detalhe(2, [informe(1, data="ontem")])})


def test_o_arquivo_bruto_de_cada_resposta_e_apagado_a_cada_processo(tmp_path):
    vistos = []

    class Espiao(FakeApi):
        def download(self, url, destination, *, max_bytes=None):
            vistos.append(sorted(p.name for p in Path(destination).parent.iterdir()))
            return super().download(url, destination, max_bytes=max_bytes)

    api = Espiao({1: detalhe(1, [informe(1)]), 2: detalhe(2, [informe(1)])})
    fetch_senate_steps(api, API, tmp_path / "informes.json", [1, 2])

    assert vistos == [[], []]


def test_surrogate_solitario_fora_dos_campos_projetados_nao_chega_ao_arquivo(tmp_path):
    # `descricao` não é gravada: o surrogate dela não pode derrubar a carga (nem gravar).
    _, resultado, linhas = buscar(
        tmp_path, processo_com(informe(1, descricao="a\ud800b", novo_campo="\udfff"))
    )
    assert len(linhas) == 1
    Path(resultado.path).read_bytes().decode("utf-8")


# --- coluna nova: alerta só pelo nome ------------------------------------------------------------


def test_chave_nova_do_informe_vira_coluna_com_o_nome_e_valor_vazio_nunca_o_valor(tmp_path):
    _, resultado, linhas = buscar(
        tmp_path, processo_com(informe(1, campoNovo=f"{SEGREDO} no valor", outroNovo={"a": [1]}))
    )
    assert linhas[0]["?campoNovo"] == ""
    assert linhas[0]["?outroNovo"] == ""
    assert SEGREDO not in Path(resultado.path).read_text()


def test_as_chaves_conhecidas_e_descartadas_de_proposito_nao_geram_coluna(tmp_path):
    _, _, linhas = buscar(tmp_path, processo_com(informe(1)))
    assert [chave for chave in linhas[0] if chave.startswith("?")] == []
    assert set(linhas[0]) == set(COLUNAS)


@pytest.mark.parametrize("nome", ["campoNovo", "_x1", "A", "x" * 40])
def test_nome_de_chave_nova_ascii_curto_e_seguro_vira_coluna(tmp_path, nome):
    _, _, linhas = buscar(tmp_path, processo_com(informe(1, **{nome: "v"})))
    assert linhas[0][f"?{nome}"] == ""


@pytest.mark.parametrize(
    "nome",
    ["", "a b", "a-b", "a.b", "x" * 41, "ação", "a\n", "a\x00", "?x", "a\ud800", "a​"],
)
def test_nome_de_chave_nova_inseguro_e_ignorado_e_vira_a_coluna_fixa_sem_o_nome_nem_o_valor(
    tmp_path, nome
):
    # Decisão do dono (2026-11-29): a carga NÃO falha; o nome e o valor nunca vão ao arquivo.
    _, resultado, linhas = buscar(
        tmp_path, processo_com(informe(1, **{nome: f"{SEGREDO} no valor"}))
    )
    assert len(linhas) == 1
    assert linhas[0]["?_nome_invalido"] == ""
    assert [c for c in linhas[0] if c.startswith("?")] == ["?_nome_invalido"]
    texto = Path(resultado.path).read_text()
    assert SEGREDO not in texto
    if nome:
        assert nome not in texto


def test_varios_nomes_inseguros_no_mesmo_informe_viram_uma_coluna_so(tmp_path):
    _, _, linhas = buscar(
        tmp_path, processo_com(informe(1, **{"a-b": "v", "a.b": "v", "": "v", "campoNovo": "v"}))
    )
    assert sorted(c for c in linhas[0] if c.startswith("?")) == ["?_nome_invalido", "?campoNovo"]


@pytest.mark.parametrize("chave", ["descricao", "documentosAssociados", "idSituacaoIniciada"])
def test_cada_chave_conhecida_e_descartada_de_proposito_nao_gera_coluna(tmp_path, chave):
    minimo = {"id": 1, "data": "2026-03-04 10:30:00", "enteAdministrativo": {"sigla": "SACCJ"}}
    valor = {"descricao": "texto", "documentosAssociados": [{"autoria": "x"}]}.get(chave, 77)
    _, _, linhas = buscar(tmp_path, processo_com({**minimo, chave: valor}))
    assert [c for c in linhas[0] if c.startswith("?")] == []


@pytest.mark.parametrize("copia_com_a_chave", [0, 1])
def test_a_coluna_nova_de_uma_copia_sobrevive_a_remocao_da_copia_em_qualquer_ordem(
    tmp_path, copia_com_a_chave
):
    copias = [informe(1), informe(1)]
    copias[copia_com_a_chave]["campoNovo"] = "v"
    _, _, linhas = buscar(tmp_path, {5: detalhe(5, copias)})

    assert len(linhas) == 1
    assert linhas[0]["?campoNovo"] == ""


# --- pelo ingest -------------------------------------------------------------------------------


def valores_gravados(run):
    return list(RawRecord.objects.filter(run=run).order_by("pk").values_list("values", flat=True))


def test_os_ids_pedidos_saem_do_bruto_das_votacoes_e_em_ordem_numerica():
    votacoes, informes = make_datasets()
    carga_de_votacoes(votacoes, ["10", "3", "10"])
    api = FakeApi({3: detalhe(3, [informe(1)]), 10: detalhe(10, [informe(1)])})

    run = ingest(informes, api)

    assert run.state == IngestionRun.State.SUCCEEDED
    assert api.calls == [f"{API}/3.json", f"{API}/10.json"]


def test_o_ingest_grava_so_as_6_colunas_e_conta_o_que_descartou_sem_o_valor():
    votacoes, informes = make_datasets()
    carga_de_votacoes(votacoes, ["1", "2"])
    api = FakeApi(
        {
            1: detalhe(1, [informe(1, campoNovo=SEGREDO), informe(2)]),
            2: detalhe(2, [informe(1)]),
        }
    )

    run = ingest(informes, api)

    assert run.state == IngestionRun.State.SUCCEEDED and run.rows_loaded == 3
    gravados = valores_gravados(run)
    assert all(set(v) == set(COLUNAS) for v in gravados)
    texto = json.dumps(gravados, ensure_ascii=False)
    for fora in (NOME_NA_DESCRICAO, NOME_NA_AUTORIA, NOME_DO_COLEGIADO, SEGREDO):
        assert fora not in texto
    assert "?campoNovo" in run.dropped_columns
    assert not [c for c in run.dropped_columns if c.startswith("?") and c != "?campoNovo"]
    assert SEGREDO not in json.dumps(run.dropped_columns)


def test_o_ingest_entrega_texto_vazio_nas_colunas_opcionais_que_a_coleta_omitiu():
    votacoes, informes = make_datasets()
    carga_de_votacoes(votacoes, ["1"])
    sem_nada = {**sem(2, "siglaSituacaoIniciada"), "colegiado": {}}
    api = FakeApi({1: detalhe(1, [informe(1), sem_nada])})

    run = ingest(informes, api)

    assert run.state == IngestionRun.State.SUCCEEDED
    primeiro, segundo = valores_gravados(run)
    assert (primeiro["colegiado_sigla"], primeiro["situacao_sigla"]) == ("CCJ", "AGINCL(RQ)")
    assert (segundo["colegiado_sigla"], segundo["situacao_sigla"]) == ("", "")
    assert (segundo["processo"], segundo["id"], segundo["ente_sigla"]) == ("1", "2", "SACCJ")


@pytest.mark.parametrize("coluna", OPCIONAIS)
def test_coluna_opcional_ausente_em_todos_os_informes_falha_no_esquema(coluna):
    votacoes, informes = make_datasets()
    carga_de_votacoes(votacoes, ["1", "2"])
    chave = {"colegiado_sigla": "colegiado", "situacao_sigla": "siglaSituacaoIniciada"}[coluna]
    api = FakeApi({1: detalhe(1, [sem(1, chave)]), 2: detalhe(2, [sem(1, chave)])})

    run = ingest(informes, api)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.filter(run=run).count() == 0


def test_allowlist_do_conjunto_sem_uma_coluna_opcional_ainda_coleta():
    permitidas = [c for c in COLUNAS if c != "situacao_sigla"]
    votacoes, informes = make_datasets(allowed_columns=permitidas)
    carga_de_votacoes(votacoes, ["1"])

    run = ingest(informes, FakeApi({1: detalhe(1, [informe(1)])}))

    assert run.state == IngestionRun.State.SUCCEEDED
    assert set(valores_gravados(run)[0]) == set(permitidas)


def test_sem_votacoes_coletadas_o_ingest_falha_no_esquema_sem_pedir_nada():
    _, informes = make_datasets()
    api = FakeApi({1: detalhe(1, [informe(1)])})

    run = ingest(informes, api)

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert api.calls == []


def test_ingest_de_informes_sem_nenhuma_linha_falha_como_esquema():
    votacoes, informes = make_datasets()
    carga_de_votacoes(votacoes, ["1"])

    run = ingest(informes, FakeApi({1: detalhe(1, [])}))

    assert (run.state, run.error_code, run.error_detail) == (
        IngestionRun.State.FAILED,
        IngestionRun.ErrorCode.SCHEMA,
        "a carga não tem linhas de dados.",
    )
    assert (run.rows_read, run.rows_loaded) == (0, 0)
    assert RawRecord.objects.filter(run=run).count() == 0


def test_o_ingest_marca_dado_recusado_como_esquema_sem_gravar_nada():
    votacoes, informes = make_datasets()
    carga_de_votacoes(votacoes, ["1"])

    run = ingest(informes, FakeApi({1: detalhe(1, [informe(1, data="ontem")])}))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.SCHEMA
    assert RawRecord.objects.filter(run=run).count() == 0


def test_processo_que_a_fonte_nao_tem_vira_falha_de_download_e_nao_de_esquema():
    votacoes, informes = make_datasets()
    carga_de_votacoes(votacoes, ["1", "2"])

    run = ingest(informes, FakeApi({1: detalhe(1, [informe(1)])}))

    assert run.state == IngestionRun.State.FAILED
    assert run.error_code == IngestionRun.ErrorCode.DOWNLOAD
    assert RawRecord.objects.filter(run=run).count() == 0


def test_bloqueio_num_detalhe_pausa_a_fonte():
    votacoes, informes = make_datasets()
    carga_de_votacoes(votacoes, ["1"])

    run = ingest(informes, FakeApi(erros={1: BlockedError("bloqueado")}))

    assert run.error_code == IngestionRun.ErrorCode.BLOCKED
    informes.source.refresh_from_db()
    assert informes.source.status == Source.Status.PAUSED


def test_12_mil_informes_passam_pelo_leitor_acima_do_teto_padrao_de_10_mil():
    # 6 processos x 2.000 informes: o `max_items` padrão do leitor (10.000) recusaria.
    votacoes, informes = make_datasets()
    ids = [str(i) for i in range(1, 7)]
    carga_de_votacoes(votacoes, ids)
    api = FakeApi(
        {
            i: detalhe(
                i, [informe(j, descricao="", documentosAssociados=[]) for j in range(1, 2001)]
            )
            for i in range(1, 7)
        }
    )

    run = ingest(informes, api)

    assert run.state == IngestionRun.State.SUCCEEDED
    assert run.rows_loaded == 12_000
