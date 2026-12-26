"""API interna do perfil do senador (ADR 0028, molde do ADR 0021 decisão 4 e do ADR 0027).

`GET /internal/v1/senadores/<codigo>/`. Dados sintéticos. O que mais importa é a saída: só campos
de uma lista explícita, nunca id interno, sempre com a atribuição da fonte. Os testes de 404 e 405
pedem antes um 200 de controle: sem isso, uma rota que não existe passaria por "404 esperado".
"""

from datetime import UTC, date, datetime

import pytest
from django.contrib.auth import get_user_model

from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

CODIGO = 5895
URL = f"/internal/v1/senadores/{CODIGO}/"
COLETADO_EM = datetime(2026, 11, 12, 15, 30, tzinfo=UTC)
URL_ORIGEM = "https://example.org/dadosabertos/senador/lista/atual.json"

CHAVES_RAIZ = {"senador", "pessoas_no_tse", "partidos_nos_votos", "atribuicao"}
CHAVES_SENADOR = {"id_senado", "nome", "partido", "uf", "em_exercicio", "saiu_da_lista_em"}
CHAVES_ATRIBUICAO = {"fonte", "conjunto", "coletado_em", "url_origem", "licenca"}
CHAVES_LICENCA = {"id", "url"}


@pytest.fixture
def run():
    source = Source.objects.create(
        slug="senado",
        name="Senado Federal: Dados Abertos",
        institution="Senado Federal",
        official_url="https://example.org",
        access_type=Source.AccessType.API,
    )
    dataset = Dataset.objects.create(
        source=source,
        slug="senadores",
        name="Senadores em exercício",
        url=URL_ORIGEM,
        format=Dataset.Format.JSON_SENADO,
        license_basis=Dataset.LicenseBasis.OWNER_DECISION,
        license_justification="Decisão do dono de teste.",
    )
    return IngestionRun.objects.create(
        dataset=dataset, source_url=dataset.url, started_at=COLETADO_EM
    )


def _senador(run, **extra):
    from apps.legislature.models import Senator

    campos = {
        "senate_id": CODIGO,
        "name": "Ana do Senado",
        "party_acronym": "XYZ",
        "state": "SP",
        "ingestion_run": run,
        **extra,
    }
    return Senator.objects.create(**campos)


@pytest.fixture
def senador(run):
    return _senador(run)


def _pessoa(**extra):
    from apps.elections.models import Person

    campos = {
        "cycle_year": 2026,
        "tse_candidate_id": 40002532272,
        "public_name": "Fulano da Urna",
        **extra,
    }
    return Person.objects.create(**campos)


def _ligacao(senador, pessoa, *, state="confirmed", **extra):
    from apps.legislature.models import ParliamentarianPersonLink

    campos = {
        "senator": senador,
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


def test_perfil_de_senador_existente(client, senador):
    assert _perfil(client)["senador"] == {
        "id_senado": CODIGO,
        "nome": "Ana do Senado",
        "partido": "XYZ",
        "uf": "SP",
        "em_exercicio": True,
        "saiu_da_lista_em": None,
    }


def test_so_saem_as_chaves_da_lista_explicita(client, senador):
    corpo = _perfil(client)

    assert set(corpo) == CHAVES_RAIZ
    assert set(corpo["senador"]) == CHAVES_SENADOR
    assert set(corpo["atribuicao"]) == CHAVES_ATRIBUICAO
    assert set(corpo["atribuicao"]["licenca"]) == CHAVES_LICENCA


def test_campos_internos_de_identidade_nunca_aparecem_no_perfil(client, run):
    from datetime import date

    _senador(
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


def test_nada_de_id_interno_nem_execucao_no_corpo(client, senador):
    _perfil(client)  # controle: sem o 200, um 404 também "não tem id interno"
    texto = client.get(URL).content.decode()

    assert f'"id": {senador.pk}' not in texto
    assert "ingestion_run" not in texto


def test_atribuicao_traz_fonte_conjunto_data_origem_e_licenca_nula(client, senador):
    atribuicao = _perfil(client)["atribuicao"]

    assert atribuicao["fonte"] == "Senado Federal: Dados Abertos"
    assert atribuicao["conjunto"] == "Senadores em exercício"
    assert datetime.fromisoformat(atribuicao["coletado_em"]) == COLETADO_EM
    assert atribuicao["url_origem"] == URL_ORIGEM
    assert atribuicao["licenca"] == {"id": None, "url": None}


def test_ligacao_confirmada_de_outro_senador_nao_aparece_no_perfil(client, run, senador):
    outro = _senador(run, senate_id=5896, name="Outro Senador")
    _ligacao(outro, _pessoa())

    assert _perfil(client)["pessoas_no_tse"] == []


def test_ligacao_confirmada_com_pessoa_do_tse_aparece_no_perfil(client, senador):
    _ligacao(senador, _pessoa())

    assert _perfil(client)["pessoas_no_tse"] == [{"ciclo": 2026, "id_tse": 40002532272}]


def test_sem_ligacao_confirmada_pessoas_no_tse_e_lista_vazia(client, senador):
    assert _perfil(client)["pessoas_no_tse"] == []


@pytest.mark.parametrize("estado", ["proposed", "refused", "revoked"])
def test_ligacao_nao_confirmada_nao_aparece_no_perfil(client, senador, estado):
    _ligacao(senador, _pessoa(), state=estado)

    assert _perfil(client)["pessoas_no_tse"] == []


def test_duas_ligacoes_confirmadas_saem_do_ciclo_mais_novo_para_o_mais_antigo(client, senador):
    _ligacao(senador, _pessoa(cycle_year=2022, tse_candidate_id=1000000001))
    _ligacao(senador, _pessoa(cycle_year=2026, tse_candidate_id=40002532272))

    assert _perfil(client)["pessoas_no_tse"] == [
        {"ciclo": 2026, "id_tse": 40002532272},
        {"ciclo": 2022, "id_tse": 1000000001},
    ]


def test_duas_pessoas_do_mesmo_ciclo_saem_do_id_maior_para_o_menor(client, senador):
    _ligacao(senador, _pessoa(tse_candidate_id=1000000001))
    _ligacao(senador, _pessoa(tse_candidate_id=40002532272))

    assert _perfil(client)["pessoas_no_tse"] == [
        {"ciclo": 2026, "id_tse": 40002532272},
        {"ciclo": 2026, "id_tse": 1000000001},
    ]


def test_revogar_ligacao_some_do_perfil_na_proxima_chamada(client, senador):
    from apps.legislature.person_link_review import decide

    ligacao = _ligacao(senador, _pessoa())
    assert _perfil(client)["pessoas_no_tse"] == [{"ciclo": 2026, "id_tse": 40002532272}]
    operador = get_user_model().objects.create_superuser(username="operador")

    assert decide([ligacao.pk], "revoked", operador).decided == 1

    assert _perfil(client)["pessoas_no_tse"] == []


def test_evidencia_e_campos_internos_nunca_aparecem_na_ligacao_do_perfil(client, senador):
    pessoa = _pessoa(
        public_name="Fulano Publico",
        social_name="Zz Nome Social Interno",
        civil_name="Zz Nome Civil Pessoa",
        birth_date=date(1980, 3, 4),
        birth_state="MG",
    )
    _ligacao(
        senador,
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


def test_partido_vazio_sai_como_null(client, run):
    _senador(run, party_acronym="")

    assert _perfil(client)["senador"]["partido"] is None


def test_senador_fora_da_lista_mostra_a_data_da_coleta(client, run):
    saiu = datetime(2026, 11, 13, 8, 0, tzinfo=UTC)
    _senador(run, in_office=False, left_list_at=saiu)

    perfil = _perfil(client)["senador"]

    assert perfil["em_exercicio"] is False
    assert perfil["saiu_da_lista_em"] == saiu.isoformat()


@pytest.mark.parametrize("codigo", ["999999", "1"])
def test_senador_inexistente_da_404_sem_repetir_o_pedido(client, senador, codigo):
    _perfil(client)  # controle: a rota existe e o senador conhecido responde

    resposta = client.get(f"/internal/v1/senadores/{codigo}/")

    assert resposta.status_code == 404
    assert resposta.json() == {"erro": "não encontrado"}
    assert codigo not in resposta.content.decode()


@pytest.mark.parametrize(
    "codigo",
    [
        "abc",
        "-1",
        "0x1",
        "1234567890",
        "58-95",
        "5895-",
        "5_895",
        "5895/1",
        "٥٨٩٥",  # dígitos árabe-índicos: o int() do Python os lê como 5895
        # zero à esquerda: o int() leria 5895 (outra URL para o mesmo senador); o 0 não é código
        "05895",
        "0001",
        "0",
        "0999999",  # não casa com a fixture: o 404 vem da rota, não da ausência do registro
    ],
)
def test_codigo_malformado_da_404_sem_consultar_o_banco(
    client, senador, codigo, django_assert_num_queries
):
    _perfil(client)  # controle

    with django_assert_num_queries(0):
        resposta = client.get(f"/internal/v1/senadores/{codigo}/")

    assert resposta.status_code == 404


@pytest.mark.parametrize("metodo", ["post", "put", "patch", "delete"])
def test_so_aceita_leitura(client, senador, metodo):
    _perfil(client)  # controle

    assert getattr(client, metodo)(URL).status_code == 405


def test_o_perfil_custa_tres_consultas_so(client, run, senador, django_assert_num_queries):
    # Senador (com a origem), ligações confirmadas com pessoa do TSE e siglas dos votos, mesmo
    # com mais de uma ligação e mais de um voto.
    _ligacao(senador, _pessoa(cycle_year=2022, tse_candidate_id=1000000001))
    _ligacao(senador, _pessoa())
    _voto_em(run, date(2026, 2, 24), "PDT")
    _voto_em(run, date(2026, 3, 24), "PSB")
    _perfil(client)  # controle (e aquece o que o Django guarda em cache)

    with django_assert_num_queries(3):
        resposta = client.get(URL)
    assert len(resposta.json()["pessoas_no_tse"]) == 2
    assert len(resposta.json()["partidos_nos_votos"]) == 2


# Siglas vistas nos votos nominais (ADR 0027, Atualização): períodos de votos consecutivos com a
# mesma sigla, em ordem de data. Não é data de filiação.


def _voto_em(run, dia, sigla, *, senate_id=CODIGO, secreta=False, sigla_do_voto="Sim"):
    from apps.legislature.models import SenateVote, SenateVoting

    numero = SenateVoting.objects.count() + 1
    votacao = SenateVoting.objects.create(
        session_voting_code=numero,
        voted_on=dia,
        type_acronym="PL",
        number="1",
        year=2026,
        identification=f"PL 1/2026 ({numero})",
        summary="Votação de teste.",
        result="A",
        secret=secreta,
        process_id=100,
        matter_id=200,
        ingestion_run=run,
    )
    return SenateVote.objects.create(
        voting=votacao,
        senate_id=senate_id,
        name="Ana do Senado",
        party_acronym=sigla,
        state="SP",
        vote_code="Votou" if secreta else sigla_do_voto,
        ingestion_run=run,
    )


def _periodo(sigla, primeiro, ultimo):
    return {"partido": sigla, "primeiro_voto": primeiro, "ultimo_voto": ultimo}


def test_duas_siglas_viram_dois_periodos_em_ordem_de_data(client, run, senador):
    # Inseridos fora de ordem de propósito: quem ordena é a data da sessão, não a do cadastro.
    _voto_em(run, date(2026, 4, 8), "PSB")
    _voto_em(run, date(2026, 3, 24), "PDT")
    _voto_em(run, date(2026, 2, 24), "PDT")

    assert _perfil(client)["partidos_nos_votos"] == [
        _periodo("PDT", "2026-02-24", "2026-03-24"),
        _periodo("PSB", "2026-04-08", "2026-04-08"),
    ]


def test_voto_em_votacao_secreta_entra_no_resumo(client, run, senador):
    _voto_em(run, date(2026, 2, 24), "PL")
    _voto_em(run, date(2026, 10, 14), "S/Partido", secreta=True)

    assert _perfil(client)["partidos_nos_votos"] == [
        _periodo("PL", "2026-02-24", "2026-02-24"),
        _periodo("S/Partido", "2026-10-14", "2026-10-14"),
    ]


def test_votacao_sem_voto_do_senador_entra_no_periodo(client, run, senador):
    # A fonte registra ausência e licença (`AP`, `LS`) com a sigla do partido: contam, e por isso
    # a tela diz "votações", não "votos".
    _voto_em(run, date(2026, 2, 24), "PL")
    _voto_em(run, date(2026, 4, 8), "PSD", sigla_do_voto="AP")

    assert _perfil(client)["partidos_nos_votos"] == [
        _periodo("PL", "2026-02-24", "2026-02-24"),
        _periodo("PSD", "2026-04-08", "2026-04-08"),
    ]


def test_sem_voto_a_lista_de_partidos_e_vazia(client, senador):
    assert _perfil(client)["partidos_nos_votos"] == []


def test_votos_de_outro_senador_nao_entram(client, run, senador):
    _voto_em(run, date(2026, 2, 24), "PL")
    _voto_em(run, date(2026, 3, 24), "OUTRO", senate_id=CODIGO + 1)

    assert _perfil(client)["partidos_nos_votos"] == [_periodo("PL", "2026-02-24", "2026-02-24")]
