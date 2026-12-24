"""API interna dos parlamentares ligados à pessoa do TSE (ADR 0047).

`GET /internal/v1/pessoas/<ciclo>-<sq>/parlamentares/`. Dados sintéticos. Só a ligação
`confirmed` sai, e só ids públicos para o link (legislatura e id da Câmara; código do Senado);
nome, evidência e campos internos nunca. Os testes de 404 e 405 pedem antes um 200 de controle:
sem isso, uma rota que não existe passaria por "404 esperado".
"""

from datetime import UTC, date, datetime

import pytest
from django.contrib.auth import get_user_model

from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

CICLO = 2026
SQ = 40002532272
URL = f"/internal/v1/pessoas/{CICLO}-{SQ}/parlamentares/"
COLETADO_EM = datetime(2026, 11, 10, 15, 30, tzinfo=UTC)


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
        url="https://example.org/api/v2/deputados?itens=100",
        format=Dataset.Format.JSON,
        license_basis=Dataset.LicenseBasis.OWNER_DECISION,
        license_justification="Decisão do dono de teste.",
    )
    return IngestionRun.objects.create(
        dataset=dataset, source_url=dataset.url, started_at=COLETADO_EM
    )


def _pessoa(**extra):
    from apps.elections.models import Person

    campos = {
        "cycle_year": CICLO,
        "tse_candidate_id": SQ,
        "public_name": "Fulano da Urna",
        **extra,
    }
    return Person.objects.create(**campos)


def _deputado(run, **extra):
    from apps.legislature.models import Deputy

    campos = {
        "legislature_id": 57,
        "camara_id": 204554,
        "name": "Ana da Câmara",
        "party_acronym": "XYZ",
        "state": "SP",
        "ingestion_run": run,
        **extra,
    }
    return Deputy.objects.create(**campos)


def _senador(run, **extra):
    from apps.legislature.models import Senator

    campos = {
        "senate_id": 5895,
        "name": "Ana do Senado",
        "party_acronym": "XYZ",
        "state": "SP",
        "ingestion_run": run,
        **extra,
    }
    return Senator.objects.create(**campos)


def _ligacao(pessoa, *, deputado=None, senador=None, state="confirmed", **extra):
    from apps.legislature.models import ParliamentarianPersonLink

    campos = {
        "person": pessoa,
        "deputy": deputado,
        "senator": senador,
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


@pytest.fixture
def pessoa():
    return _pessoa()


def _parlamentares(client, url=URL):
    resposta = client.get(url)
    assert resposta.status_code == 200, f"controle: esperava 200 em {url}"
    return resposta.json()


def test_pessoa_com_deputado_e_senador_confirmados(client, run, pessoa):
    _ligacao(pessoa, deputado=_deputado(run))
    _ligacao(pessoa, senador=_senador(run))

    assert _parlamentares(client) == {
        "deputados": [{"legislatura": 57, "id_camara": 204554}],
        "senadores": [{"id_senado": 5895}],
    }


def test_ligacao_confirmada_de_outra_pessoa_nao_aparece(client, run, pessoa):
    outra = _pessoa(tse_candidate_id=1000000001)
    _ligacao(outra, deputado=_deputado(run))

    assert _parlamentares(client) == {"deputados": [], "senadores": []}


def test_pessoa_sem_ligacao_devolve_listas_vazias(client, pessoa):
    assert _parlamentares(client) == {"deputados": [], "senadores": []}


@pytest.mark.parametrize("estado", ["proposed", "refused", "revoked"])
def test_ligacao_nao_confirmada_nao_aparece(client, run, pessoa, estado):
    _ligacao(pessoa, deputado=_deputado(run), state=estado)
    _ligacao(pessoa, senador=_senador(run), state=estado)

    assert _parlamentares(client) == {"deputados": [], "senadores": []}


def test_ordem_deterministica_dos_deputados_e_senadores(client, run, pessoa):
    _ligacao(pessoa, deputado=_deputado(run, legislature_id=56, camara_id=999))
    _ligacao(pessoa, deputado=_deputado(run, legislature_id=57, camara_id=204554))
    _ligacao(pessoa, deputado=_deputado(run, legislature_id=57, camara_id=100))
    _ligacao(pessoa, senador=_senador(run, senate_id=5895))
    _ligacao(pessoa, senador=_senador(run, senate_id=5012))

    assert _parlamentares(client) == {
        "deputados": [
            {"legislatura": 57, "id_camara": 100},
            {"legislatura": 57, "id_camara": 204554},
            {"legislatura": 56, "id_camara": 999},
        ],
        "senadores": [{"id_senado": 5012}, {"id_senado": 5895}],
    }


def test_nome_evidencia_e_campos_internos_nunca_aparecem(client, run):
    pessoa = _pessoa(
        public_name="Fulano Publico",
        social_name="Zz Nome Social Interno",
        civil_name="Zz Nome Civil Pessoa",
        birth_date=date(1980, 3, 4),
        birth_state="MG",
    )
    deputado = _deputado(
        run,
        civil_name="Zz Nome Civil Deputado",
        birth_date=date(1981, 5, 6),
        birth_state="RJ",
    )
    senador = _senador(
        run,
        civil_name="Zz Nome Civil Senador",
        birth_date=date(1982, 7, 8),
        birth_state="CE",
    )
    _ligacao(
        pessoa,
        deputado=deputado,
        matched_name="ZZ EVIDENCIA NOME NORMALIZADO",
        matched_birth_date=date(1980, 3, 4),
        parliamentarian_birth_state="RJ",
        person_birth_state="MG",
    )
    _ligacao(pessoa, senador=senador)

    resposta = client.get(URL)
    assert resposta.status_code == 200, "controle: a pessoa e os parlamentares existem"
    corpo = resposta.json()
    assert set(corpo) == {"deputados", "senadores"}
    assert set(corpo["deputados"][0]) == {"legislatura", "id_camara"}
    assert set(corpo["senadores"][0]) == {"id_senado"}
    texto = resposta.content.decode()
    for valor in (
        "Fulano Publico",
        "Fulano da Urna",
        "Ana da Câmara",
        "Ana do Senado",
        "Zz Nome Social Interno",
        "Zz Nome Civil Pessoa",
        "Zz Nome Civil Deputado",
        "Zz Nome Civil Senador",
        "ZZ EVIDENCIA NOME NORMALIZADO",
        "1980-03-04",
        "1981-05-06",
        "1982-07-08",
    ):
        assert valor not in texto
    for chave in (
        "nome",
        "matched_name",
        "matched_birth_date",
        "birth_date",
        "birth_state",
        "civil_name",
        "social_name",
    ):
        assert chave not in texto


def test_revogar_ligacao_some_na_proxima_chamada(client, run, pessoa):
    from apps.legislature.person_link_review import decide

    ligacao = _ligacao(pessoa, deputado=_deputado(run))
    assert _parlamentares(client) == {
        "deputados": [{"legislatura": 57, "id_camara": 204554}],
        "senadores": [],
    }
    operador = get_user_model().objects.create_superuser(username="operador")

    assert decide([ligacao.pk], "revoked", operador).decided == 1

    assert _parlamentares(client) == {"deputados": [], "senadores": []}


def test_consulta_pessoa_e_ligacoes_sem_crescer_com_as_ligacoes(
    client, run, pessoa, django_assert_num_queries
):
    _ligacao(pessoa, deputado=_deputado(run))
    client.get(URL)  # controle (e aquece o que o Django guarda em cache)

    with django_assert_num_queries(2):
        client.get(URL)

    _ligacao(pessoa, deputado=_deputado(run, legislature_id=56, camara_id=999))
    _ligacao(pessoa, senador=_senador(run))

    with django_assert_num_queries(2):
        resposta = client.get(URL)
    assert resposta.status_code == 200
    assert len(resposta.json()["deputados"]) == 2
    assert len(resposta.json()["senadores"]) == 1


def test_pessoa_inexistente_da_404_sem_repetir_o_pedido(client, pessoa):
    _parlamentares(client)  # controle: a rota existe e a pessoa conhecida responde

    resposta = client.get(f"/internal/v1/pessoas/{CICLO}-9999999999/parlamentares/")

    assert resposta.status_code == 404
    assert resposta.json() == {"erro": "não encontrado"}
    assert "9999999999" not in resposta.content.decode()


@pytest.mark.parametrize(
    "ciclo_sq",
    [
        "abc",
        "2026-",
        "-1000000001",
        "26-1",
        "2026-0",
        "2026-040002532272",
        "2026-1000000000001",
        "2026_1",
        "20261",
        "٢٠٢٦-123",
        "2026-١٢٣",
        "2026-123/parlamentares/extra",
    ],
)
def test_id_malformado_da_404_sem_consultar_o_banco(
    client, pessoa, ciclo_sq, django_assert_num_queries
):
    _parlamentares(client)  # controle

    with django_assert_num_queries(0):
        resposta = client.get(f"/internal/v1/pessoas/{ciclo_sq}/parlamentares/")

    assert resposta.status_code == 404


@pytest.mark.parametrize("metodo", ["post", "put", "patch", "delete"])
def test_so_aceita_leitura(client, pessoa, metodo):
    _parlamentares(client)  # controle

    assert getattr(client, metodo)(URL).status_code == 405
