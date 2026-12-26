"""API interna do perfil do deputado (ADR 0015 decisão 2, ADR 0021 decisão 4, ADR 0008 decisão 3).

`GET /internal/v1/deputados/<legislatura>-<id>/`. Dados todos sintéticos. O que mais importa aqui
é a saída: só campos de uma lista explícita, nunca `uri` nem id interno, sempre com a atribuição
da fonte. Os testes de 404 e 405 pedem antes um 200 de controle: sem isso, uma rota que não
existe passaria por "404 esperado".
"""

from datetime import UTC, date, datetime

import pytest
from django.contrib.auth import get_user_model

from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

LEGISLATURA = 57
ID_CAMARA = 204554
URL = f"/internal/v1/deputados/{LEGISLATURA}-{ID_CAMARA}/"
COLETADO_EM = datetime(2026, 11, 10, 15, 30, tzinfo=UTC)
URL_ORIGEM = "https://example.org/api/v2/deputados?itens=100"

CHAVES_RAIZ = {"deputado", "pessoas_no_tse", "partidos_nos_votos", "atribuicao"}
CHAVES_DEPUTADO = {
    "legislatura",
    "id_camara",
    "nome",
    "partido",
    "uf",
    "em_exercicio",
    "saiu_da_lista_em",
}
CHAVES_ATRIBUICAO = {"fonte", "conjunto", "coletado_em", "url_origem", "licenca"}
CHAVES_LICENCA = {"id", "url"}


@pytest.fixture
def run():
    source = Source.objects.create(
        slug="camara",
        name="Câmara dos Deputados: Dados Abertos",
        institution="Câmara dos Deputados",
        official_url="https://example.org",
        access_type=Source.AccessType.API,
    )
    dataset = Dataset.objects.create(
        source=source,
        slug="deputados",
        name="Deputados em exercício (legislatura atual)",
        url=URL_ORIGEM,
        format=Dataset.Format.JSON,
        license_basis=Dataset.LicenseBasis.OWNER_DECISION,
        license_justification="Decisão do dono de teste.",
    )
    return IngestionRun.objects.create(
        dataset=dataset, source_url=dataset.url, started_at=COLETADO_EM
    )


def _deputado(run, **extra):
    from apps.legislature.models import Deputy

    campos = {
        "legislature_id": LEGISLATURA,
        "camara_id": ID_CAMARA,
        "name": "Ana da Câmara",
        "party_acronym": "XYZ",
        "state": "SP",
        "ingestion_run": run,
        **extra,
    }
    return Deputy.objects.create(**campos)


@pytest.fixture
def deputado(run):
    return _deputado(run)


def _pessoa(**extra):
    from apps.elections.models import Person

    campos = {
        "cycle_year": 2026,
        "tse_candidate_id": 40002532272,
        "public_name": "Fulano da Urna",
        **extra,
    }
    return Person.objects.create(**campos)


def _ligacao(deputado, pessoa, *, state="confirmed", **extra):
    from apps.legislature.models import ParliamentarianPersonLink

    campos = {
        "deputy": deputado,
        "person": pessoa,
        "state": state,
        "matched_name": "FULANO DA URNA",
        "matched_birth_date": date(1980, 3, 4),
        "parliamentarian_birth_state": "SP",
        "person_birth_state": "SP",
        **extra,
    }
    if state != "proposed":
        revisor = get_user_model().objects.get_or_create(username="revisor")[0]
        campos.setdefault("decided_by", revisor)
        campos.setdefault("decided_at", datetime(2026, 12, 24, 12, 0, tzinfo=UTC))
    return ParliamentarianPersonLink.objects.create(**campos)


def _perfil(client, url=URL):
    resposta = client.get(url)
    assert resposta.status_code == 200, f"controle: esperava 200 em {url}"
    return resposta.json()


def test_perfil_de_deputado_existente(client, deputado):
    corpo = _perfil(client)

    assert corpo["deputado"] == {
        "legislatura": LEGISLATURA,
        "id_camara": ID_CAMARA,
        "nome": "Ana da Câmara",
        "partido": "XYZ",
        "uf": "SP",
        "em_exercicio": True,
        "saiu_da_lista_em": None,
    }


def test_so_saem_as_chaves_da_lista_explicita(client, deputado):
    corpo = _perfil(client)

    assert set(corpo) == CHAVES_RAIZ
    assert set(corpo["deputado"]) == CHAVES_DEPUTADO
    assert set(corpo["atribuicao"]) == CHAVES_ATRIBUICAO
    assert set(corpo["atribuicao"]["licenca"]) == CHAVES_LICENCA


def test_nada_de_uri_nem_id_interno_no_corpo(client, deputado):
    _perfil(client)  # controle: sem o 200, um 404 também "não tem uri"
    texto = client.get(URL).content.decode()

    assert "uri" not in texto
    assert "dadosabertos" not in texto
    assert f'"id": {deputado.pk}' not in texto
    assert "ingestion_run" not in texto


def test_atribuicao_traz_fonte_conjunto_data_origem_e_licenca_nula(client, run, deputado):
    atribuicao = _perfil(client)["atribuicao"]

    assert atribuicao["fonte"] == "Câmara dos Deputados: Dados Abertos"
    assert atribuicao["conjunto"] == "Deputados em exercício (legislatura atual)"
    assert datetime.fromisoformat(atribuicao["coletado_em"]) == COLETADO_EM
    assert atribuicao["url_origem"] == URL_ORIGEM
    assert atribuicao["licenca"] == {"id": None, "url": None}


def test_campos_internos_de_identidade_nunca_aparecem_no_perfil(client, run):
    _deputado(
        run,
        civil_name="Zz Civil Interno",
        birth_date=date(1975, 3, 4),
        birth_state="MG",
    )

    corpo = _perfil(client)

    texto = str(corpo)
    assert "Zz Civil Interno" not in texto
    for valor in ("1975-03-04", "04/03/1975", "MG"):
        assert valor not in texto
    for chave in ("civil_name", "birth_date", "birth_state"):
        assert chave not in texto


def test_ligacao_confirmada_de_outro_deputado_nao_aparece_no_perfil(client, run, deputado):
    outro = _deputado(run, camara_id=204555, name="Outro Deputado")
    _ligacao(outro, _pessoa())

    assert _perfil(client)["pessoas_no_tse"] == []


def test_ligacao_confirmada_com_pessoa_do_tse_aparece_no_perfil(client, deputado):
    _ligacao(deputado, _pessoa())

    assert _perfil(client)["pessoas_no_tse"] == [{"ciclo": 2026, "id_tse": 40002532272}]


def test_sem_ligacao_confirmada_pessoas_no_tse_e_lista_vazia(client, deputado):
    assert _perfil(client)["pessoas_no_tse"] == []


@pytest.mark.parametrize("estado", ["proposed", "refused", "revoked"])
def test_ligacao_nao_confirmada_nao_aparece_no_perfil(client, deputado, estado):
    _ligacao(deputado, _pessoa(), state=estado)

    assert _perfil(client)["pessoas_no_tse"] == []


def test_duas_ligacoes_confirmadas_saem_do_ciclo_mais_novo_para_o_mais_antigo(client, deputado):
    _ligacao(deputado, _pessoa(cycle_year=2022, tse_candidate_id=1000000001))
    _ligacao(deputado, _pessoa(cycle_year=2026, tse_candidate_id=40002532272))

    assert _perfil(client)["pessoas_no_tse"] == [
        {"ciclo": 2026, "id_tse": 40002532272},
        {"ciclo": 2022, "id_tse": 1000000001},
    ]


def test_duas_pessoas_do_mesmo_ciclo_saem_do_id_maior_para_o_menor(client, deputado):
    _ligacao(deputado, _pessoa(tse_candidate_id=1000000001))
    _ligacao(deputado, _pessoa(tse_candidate_id=40002532272))

    assert _perfil(client)["pessoas_no_tse"] == [
        {"ciclo": 2026, "id_tse": 40002532272},
        {"ciclo": 2026, "id_tse": 1000000001},
    ]


def test_revogar_ligacao_some_do_perfil_na_proxima_chamada(client, deputado):
    from apps.legislature.person_link_review import decide

    ligacao = _ligacao(deputado, _pessoa())
    assert _perfil(client)["pessoas_no_tse"] == [{"ciclo": 2026, "id_tse": 40002532272}]
    operador = get_user_model().objects.create_superuser(username="operador")

    assert decide([ligacao.pk], "revoked", operador).decided == 1

    assert _perfil(client)["pessoas_no_tse"] == []


def test_evidencia_e_campos_internos_nunca_aparecem_na_ligacao_do_perfil(client, deputado):
    pessoa = _pessoa(
        public_name="Fulano Publico",
        social_name="Zz Nome Social Interno",
        civil_name="Zz Nome Civil Pessoa",
        birth_date=date(1980, 3, 4),
        birth_state="MG",
    )
    _ligacao(
        deputado,
        pessoa,
        matched_name="ZZ EVIDENCIA NOME NORMALIZADO",
        matched_birth_date=date(1981, 5, 6),
        parliamentarian_birth_state="RJ",
        person_birth_state="MG",
    )

    corpo = _perfil(client)

    texto = str(corpo)
    assert corpo["pessoas_no_tse"] == [{"ciclo": 2026, "id_tse": 40002532272}]
    for valor in (
        "Zz Nome Social Interno",
        "Zz Nome Civil Pessoa",
        "Fulano Publico",
        "ZZ EVIDENCIA NOME NORMALIZADO",
        "1980-03-04",
        "1981-05-06",
        "MG",
        "RJ",
    ):
        assert valor not in texto
    for chave in ("matched_name", "matched_birth_date", "birth_state", "social_name", "civil_name"):
        assert chave not in texto


def test_ligacao_confirmada_de_deputado_fora_da_lista_continua_no_perfil(client, run, deputado):
    from apps.legislature.models import Deputy

    Deputy.objects.filter(pk=deputado.pk).update(
        in_office=False, left_list_at=datetime(2026, 11, 20, 8, 0, tzinfo=UTC)
    )
    _ligacao(deputado, _pessoa())

    assert _perfil(client)["pessoas_no_tse"] == [{"ciclo": 2026, "id_tse": 40002532272}]


def test_a_atribuicao_e_a_da_ultima_execucao_que_viu_o_deputado(client, run):
    from apps.legislature.models import Deputy

    deputado = _deputado(run)
    nova = IngestionRun.objects.create(
        dataset=run.dataset,
        source_url=run.dataset.url,
        started_at=datetime(2026, 11, 11, 9, 0, tzinfo=UTC),
    )
    Deputy.objects.filter(pk=deputado.pk).update(ingestion_run=nova)

    atribuicao = _perfil(client)["atribuicao"]

    assert datetime.fromisoformat(atribuicao["coletado_em"]) == datetime(
        2026, 11, 11, 9, 0, tzinfo=UTC
    )


def test_partido_vazio_sai_como_null(client, run):
    _deputado(run, party_acronym="")

    assert _perfil(client)["deputado"]["partido"] is None


def test_mesmo_id_da_camara_em_outra_legislatura_e_outro_deputado(client, run):
    _deputado(run)
    _deputado(run, legislature_id=58, name="Ana da Câmara (58)", state="RJ")

    na_57 = _perfil(client)["deputado"]
    na_58 = _perfil(client, f"/internal/v1/deputados/58-{ID_CAMARA}/")["deputado"]

    assert (na_57["legislatura"], na_57["nome"], na_57["uf"]) == (57, "Ana da Câmara", "SP")
    assert (na_58["legislatura"], na_58["nome"], na_58["uf"]) == (58, "Ana da Câmara (58)", "RJ")


@pytest.mark.parametrize("url", ["57-999999", "58-204554"])
def test_deputado_inexistente_da_404_sem_repetir_o_pedido(client, deputado, url):
    _perfil(client)  # controle: a rota existe e o deputado conhecido responde

    resposta = client.get(f"/internal/v1/deputados/{url}/")

    assert resposta.status_code == 404
    assert resposta.json() == {"erro": "não encontrado"}
    assert url.split("-")[1] not in resposta.content.decode()


@pytest.mark.parametrize(
    "legislatura_id",
    [
        "abc",
        "57-",
        "-1",
        "57-0x1",
        "57-1234567890",
        "1234567890-1",
        "57_1",
        "571",
        "57-1-2",
        # dígitos árabe-índicos (o int() do Python os lê como 57-204554), em cada grupo e nos dois
        "٥٧-204554",
        "57-٢٠٤٥٥٤",
        "٥٧-٢٠٤٥٥٤",
        # zero à esquerda: o int() leria 57-204554 (uma segunda URL para o mesmo recurso), então a
        # rota recusa em cada grupo, isolado, e o 0 sozinho não é id nem legislatura
        "057-204554",
        "57-0204554",
        "0-204554",
        "57-0",
        # não casa com a fixture: o 404 vem da rota, não da ausência do registro
        "057-0999999",
    ],
)
def test_id_malformado_da_404_sem_consultar_o_banco(
    client, deputado, legislatura_id, django_assert_num_queries
):
    _perfil(client)  # controle

    with django_assert_num_queries(0):
        resposta = client.get(f"/internal/v1/deputados/{legislatura_id}/")

    assert resposta.status_code == 404


@pytest.mark.parametrize("metodo", ["post", "put", "patch", "delete"])
def test_so_aceita_leitura(client, deputado, metodo):
    _perfil(client)  # controle

    resposta = getattr(client, metodo)(URL)

    assert resposta.status_code == 405


def test_o_perfil_custa_tres_consultas_so(client, run, deputado, django_assert_num_queries):
    # Deputado (com a origem), ligações confirmadas com pessoa do TSE e siglas dos votos, mesmo
    # com mais de uma ligação e mais de um voto.
    _ligacao(deputado, _pessoa(cycle_year=2022, tse_candidate_id=1000000001))
    _ligacao(deputado, _pessoa())
    _voto_em(run, date(2026, 2, 3), "PL")
    _voto_em(run, date(2026, 4, 5), "PP")
    _perfil(client)  # controle (e aquece o que o Django guarda em cache)

    with django_assert_num_queries(3):
        resposta = client.get(URL)
    assert len(resposta.json()["pessoas_no_tse"]) == 2
    assert len(resposta.json()["partidos_nos_votos"]) == 2


# Siglas vistas nas votações nominais (ADR 0027, Atualização): períodos seguidos com a
# mesma sigla, em ordem de data. Não é data de filiação.


def _voto_em(run, dia, sigla, *, camara_id=ID_CAMARA, legislatura=LEGISLATURA, voto="Sim"):
    from apps.legislature.models import CamaraVote, CamaraVoting

    numero = CamaraVoting.objects.count() + 1
    votacao = CamaraVoting.objects.create(
        camara_voting_id=f"{numero}-1",
        voted_on=dia,
        organ_acronym="PLEN",
        approval="1",
        total_yes=300,
        total_no=150,
        total_other=2,
        description="Votação de teste.",
        proposition_id=0,
        ingestion_run=run,
    )
    return CamaraVote.objects.create(
        voting=votacao,
        camara_id=camara_id,
        legislature_id=legislatura,
        party_acronym=sigla,
        vote=voto,
        ingestion_run=run,
    )


def _periodo(sigla, primeiro, ultimo):
    return {"partido": sigla, "primeiro_voto": primeiro, "ultimo_voto": ultimo}


def test_duas_siglas_viram_dois_periodos_em_ordem_de_data(client, run, deputado):
    # Inseridos fora de ordem de propósito: quem ordena é a data do voto, não a do cadastro.
    _voto_em(run, date(2026, 4, 5), "PP")
    _voto_em(run, date(2026, 3, 12), "PL")
    _voto_em(run, date(2026, 2, 3), "PL")

    assert _perfil(client)["partidos_nos_votos"] == [
        _periodo("PL", "2026-02-03", "2026-03-12"),
        _periodo("PP", "2026-04-05", "2026-04-05"),
    ]


def test_votacao_sem_posicao_registrada_entra_no_periodo(client, run, deputado):
    _voto_em(run, date(2026, 2, 3), "PL")
    _voto_em(run, date(2026, 4, 5), "PP", voto="")

    assert _perfil(client)["partidos_nos_votos"] == [
        _periodo("PL", "2026-02-03", "2026-02-03"),
        _periodo("PP", "2026-04-05", "2026-04-05"),
    ]


def test_volta_a_sigla_anterior_vira_tres_periodos(client, run, deputado):
    _voto_em(run, date(2026, 2, 3), "PL")
    _voto_em(run, date(2026, 3, 12), "PP")
    _voto_em(run, date(2026, 4, 5), "PL")

    assert _perfil(client)["partidos_nos_votos"] == [
        _periodo("PL", "2026-02-03", "2026-02-03"),
        _periodo("PP", "2026-03-12", "2026-03-12"),
        _periodo("PL", "2026-04-05", "2026-04-05"),
    ]


def test_uma_sigla_so_sai_como_um_periodo(client, run, deputado):
    _voto_em(run, date(2026, 2, 3), "PL")
    _voto_em(run, date(2026, 3, 12), "PL")

    assert _perfil(client)["partidos_nos_votos"] == [_periodo("PL", "2026-02-03", "2026-03-12")]


def test_sem_voto_a_lista_de_partidos_e_vazia(client, deputado):
    assert _perfil(client)["partidos_nos_votos"] == []


def test_so_sigla_vazia_a_lista_de_partidos_e_vazia(client, run, deputado):
    _voto_em(run, date(2026, 2, 3), "")

    assert _perfil(client)["partidos_nos_votos"] == []


def test_voto_sem_sigla_no_meio_nao_quebra_o_periodo(client, run, deputado):
    _voto_em(run, date(2026, 2, 3), "PL")
    _voto_em(run, date(2026, 3, 12), "")
    _voto_em(run, date(2026, 4, 5), "PL")

    assert _perfil(client)["partidos_nos_votos"] == [_periodo("PL", "2026-02-03", "2026-04-05")]


def test_votos_de_outro_deputado_ou_de_outra_legislatura_nao_entram(client, run, deputado):
    _voto_em(run, date(2026, 2, 3), "PL")
    _voto_em(run, date(2026, 3, 12), "OUTRO", camara_id=ID_CAMARA + 1)
    _voto_em(run, date(2026, 4, 5), "ANTIGA", legislatura=LEGISLATURA - 1)

    assert _perfil(client)["partidos_nos_votos"] == [_periodo("PL", "2026-02-03", "2026-02-03")]
