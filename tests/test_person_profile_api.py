"""API interna do perfil da pessoa (ADR 0015 decisão 2, ADR 0005 e ADR 0008, ADR 0009 fatia 3).

`GET /internal/v1/pessoas/<ciclo>-<sq>/`. Dados todos sintéticos. O que mais importa aqui é a
saída: só campos de uma lista explícita, nunca o nome social nem id interno, sempre com a
atribuição da fonte. Os testes de 404 e 405 pedem antes um 200 de controle: sem isso, uma rota
que não existe passaria por "404 esperado".
"""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.elections.models import Candidacy, CandidacyVotes, Election, Person
from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

CICLO = 2026
SQ = 1_000_000_001
URL = f"/internal/v1/pessoas/{CICLO}-{SQ}/"
NOME_SOCIAL_SECRETO = "Nome Social Interno de Teste"

CHAVES_RAIZ = {"pessoa", "candidaturas"}
CHAVES_PESSOA = {"ciclo", "id_tse", "nome"}
CHAVES_CANDIDATURA = {
    "eleicao",
    "cargo",
    "abrangencia",
    "uf",
    "unidade_eleitoral",
    "numero_urna",
    "partido",
    "federacao",
    "coligacao",
    "situacao",
    "resultado",
    "votos",
    "cargo_sem_votos_na_fonte",
    "sem_votos_na_fonte",
    "atribuicao",
}
CHAVES_VOTOS = {"nominais", "validos", "destinacao", "atribuicao"}
# Os 4 cargos que a medição da Sessão 154 achou no consulta_cand e que o arquivo de votos do TSE
# não traz (938 de 938 sem linha de votos; run 46880943575). Escritos como saem da fonte.
CARGOS_SEM_VOTOS_NA_FONTE = ["1º SUPLENTE", "2º SUPLENTE", "VICE-GOVERNADOR", "VICE-PRESIDENTE"]
CHAVES_ELEICAO = {"codigo", "turno", "ano", "descricao", "data"}
CHAVES_UNIDADE = {"codigo", "nome"}
CHAVES_PARTIDO = {"numero", "sigla", "nome"}
CHAVES_FEDERACAO = {"sigla", "nome"}
CHAVES_COLIGACAO = {"nome", "composicao"}
CHAVES_ATRIBUICAO = {
    "fonte",
    "conjunto",
    "coletado_em",
    "gerado_pela_fonte_em",
    "url_origem",
    "licenca",
}
CHAVES_LICENCA = {"id", "url"}


@pytest.fixture
def run():
    source = Source.objects.create(
        slug="tse",
        name="TSE",
        institution="Tribunal Superior Eleitoral",
        official_url="https://example.org",
        access_type=Source.AccessType.DOWNLOAD,
    )
    dataset = Dataset.objects.create(
        source=source,
        slug="consulta-cand-2026",
        name="Consulta de candidatos 2026",
        url="https://example.org/consulta_cand.zip",
        format=Dataset.Format.ZIP_CSV,
        license_basis=Dataset.LicenseBasis.DECLARED,
        license_id="cc-by",
        license_url="https://example.org/licencas/cc-by",
    )
    return IngestionRun.objects.create(dataset=dataset, source_url=dataset.url)


def _eleicao(**extra):
    campos = {
        "tse_code": 6259,
        "round": 1,
        "year": 2026,
        "kind_code": 2,
        "kind_name": "Eleição Ordinária",
        "description": "Eleições Gerais Estaduais 2026",
        "date": date(2026, 10, 4),
        **extra,
    }
    return Election.objects.create(**campos)


def _pessoa(**extra):
    campos = {"cycle_year": CICLO, "tse_candidate_id": SQ, "public_name": "Fulano da Urna"}
    return Person.objects.create(**{**campos, **extra})


def _candidatura(run, eleicao, pessoa, **extra):
    campos = {
        "election": eleicao,
        "person": pessoa,
        "ballot_number": 12345,
        "office_code": 6,
        "office_name": "DEPUTADO FEDERAL",
        "scope": "ESTADUAL",
        "state": "SP",
        "electoral_unit_code": "SP",
        "electoral_unit_name": "SÃO PAULO",
        "party_number": 12,
        "party_acronym": "XYZ",
        "party_name": "Partido de Teste",
        "ingestion_run": run,
        "source_generated_at": timezone.now(),
        **extra,
    }
    return Candidacy.objects.create(**campos)


@pytest.fixture
def run_de_votos(run):
    """Outro conjunto, carga e licença: a atribuição dos votos não é a da candidatura."""
    dataset = Dataset.objects.create(
        source=run.dataset.source,
        slug="votacao-candidato-munzona-2026",
        name="Votação por candidato, município e zona 2026",
        url="https://example.org/votacao.zip",
        format=Dataset.Format.ZIP_CSV_SUM,
        license_basis=Dataset.LicenseBasis.DECLARED,
        license_id="cc-by-votos",
        license_url="https://example.org/licencas/votos",
    )
    return IngestionRun.objects.create(dataset=dataset, source_url=dataset.url)


def _votos(run_de_votos, candidatura, nominais=500, validos=450, **extra):
    campos = {
        "candidacy": candidatura,
        "nominal_votes": nominais,
        "valid_votes": validos,
        "rows_summed": 7,
        "ingestion_run": run_de_votos,
        "source_generated_at": timezone.now(),
        **extra,
    }
    return CandidacyVotes.objects.create(**campos)


@pytest.fixture
def pessoa_simples(run):
    pessoa = _pessoa()
    _candidatura(run, _eleicao(), pessoa)
    return pessoa


def _perfil(client, url=URL):
    resposta = client.get(url)
    assert resposta.status_code == 200, f"controle: esperava 200 em {url}"
    return resposta.json()


def test_perfil_de_pessoa_existente(client, pessoa_simples):
    resposta = client.get(URL)

    assert resposta.status_code == 200
    assert resposta["Content-Type"].startswith("application/json")
    corpo = resposta.json()
    assert corpo["pessoa"] == {"ciclo": 2026, "id_tse": SQ, "nome": "Fulano da Urna"}
    [candidatura] = corpo["candidaturas"]
    assert candidatura["cargo"] == "DEPUTADO FEDERAL"
    assert candidatura["abrangencia"] == "ESTADUAL"
    assert candidatura["uf"] == "SP"
    assert candidatura["unidade_eleitoral"] == {"codigo": "SP", "nome": "SÃO PAULO"}
    assert candidatura["numero_urna"] == 12345
    assert candidatura["partido"] == {"numero": 12, "sigla": "XYZ", "nome": "Partido de Teste"}
    assert candidatura["eleicao"] == {
        "codigo": 6259,
        "turno": 1,
        "ano": 2026,
        "descricao": "Eleições Gerais Estaduais 2026",
        "data": "2026-10-04",
    }


def test_duas_candidaturas_saem_ordenadas_por_turno(client, run):
    pessoa = _pessoa()
    # Criado de propósito na ordem inversa: a ordem da resposta não pode ser a de inserção.
    _candidatura(run, _eleicao(tse_code=6260, round=2, date=date(2026, 10, 25)), pessoa)
    _candidatura(run, _eleicao(tse_code=6259, round=1), pessoa)

    corpo = _perfil(client)

    assert [c["eleicao"]["turno"] for c in corpo["candidaturas"]] == [1, 2]


def test_nome_social_nunca_aparece_no_corpo(client, run):
    pessoa = _pessoa(social_name=NOME_SOCIAL_SECRETO)
    _candidatura(run, _eleicao(), pessoa)

    resposta = client.get(URL)

    assert resposta.status_code == 200, "controle: esperava 200"
    texto = resposta.content.decode()
    assert NOME_SOCIAL_SECRETO not in texto
    assert "social" not in texto.lower()


def test_campos_internos_de_identidade_nunca_aparecem_no_corpo(client, run):
    pessoa = _pessoa(civil_name="Zz Civil Interno", birth_date=date(1975, 3, 4), birth_state="MG")
    _candidatura(run, _eleicao(), pessoa)

    resposta = client.get(URL)

    assert resposta.status_code == 200, "controle: esperava 200"
    texto = resposta.content.decode()
    assert "Zz Civil Interno" not in texto
    for valor in ("1975-03-04", "04/03/1975", "MG"):
        assert valor not in texto
    for chave in ("civil_name", "birth_date", "birth_state"):
        assert chave not in texto


def test_so_saem_as_chaves_da_lista_explicita(client, run):
    pessoa = _pessoa(social_name=NOME_SOCIAL_SECRETO)
    _candidatura(
        run,
        _eleicao(),
        pessoa,
        federation_acronym="FED",
        federation_name="Federação de Teste",
        coalition_name="Coligação de Teste",
        coalition_composition="A / B / C",
        status_code=2,
        status_name="Deferido",
        result_code=1,
        result_name="Eleito",
    )

    corpo = _perfil(client)

    assert set(corpo) == CHAVES_RAIZ
    assert set(corpo["pessoa"]) == CHAVES_PESSOA
    [candidatura] = corpo["candidaturas"]
    assert set(candidatura) == CHAVES_CANDIDATURA
    assert set(candidatura["eleicao"]) == CHAVES_ELEICAO
    assert set(candidatura["unidade_eleitoral"]) == CHAVES_UNIDADE
    assert set(candidatura["partido"]) == CHAVES_PARTIDO
    assert set(candidatura["federacao"]) == CHAVES_FEDERACAO
    assert set(candidatura["coligacao"]) == CHAVES_COLIGACAO
    assert set(candidatura["atribuicao"]) == CHAVES_ATRIBUICAO
    assert set(candidatura["atribuicao"]["licenca"]) == CHAVES_LICENCA


def test_situacao_e_resultado_preenchidos_saem_como_texto(client, run):
    _candidatura(
        run,
        _eleicao(),
        _pessoa(),
        status_code=2,
        status_name="Deferido",
        result_code=1,
        result_name="Eleito",
    )

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["situacao"] == "Deferido"
    assert candidatura["resultado"] == "Eleito"


def test_atribuicao_traz_fonte_conjunto_datas_link_e_licenca(client, run):
    gerado = timezone.now().replace(microsecond=0)
    _candidatura(run, _eleicao(), _pessoa(), source_generated_at=gerado)

    [candidatura] = _perfil(client)["candidaturas"]

    atribuicao = candidatura["atribuicao"]
    assert atribuicao["fonte"] == "TSE"
    assert atribuicao["conjunto"] == "Consulta de candidatos 2026"
    assert atribuicao["url_origem"] == "https://example.org/consulta_cand.zip"
    assert atribuicao["licenca"] == {"id": "cc-by", "url": "https://example.org/licencas/cc-by"}
    assert datetime.fromisoformat(atribuicao["coletado_em"]) == run.started_at
    assert datetime.fromisoformat(atribuicao["gerado_pela_fonte_em"]) == gerado


def test_sem_federacao_coligacao_situacao_e_resultado_saem_null(client, pessoa_simples):
    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["federacao"] is None
    assert candidatura["coligacao"] is None
    assert candidatura["situacao"] is None
    assert candidatura["resultado"] is None


# --- Votos (ADR 0039, fatia 2) ---


def test_candidatura_sem_votos_sai_com_votos_null(client, pessoa_simples):
    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["votos"] is None


def test_votos_trazem_nominais_validos_e_a_atribuicao_propria(client, run, run_de_votos):
    gerado_dos_votos = datetime(2026, 12, 1, 11, 31, 46, tzinfo=UTC)
    candidatura = _candidatura(run, _eleicao(), _pessoa())
    _votos(
        run_de_votos, candidatura, nominais=500, validos=450, source_generated_at=gerado_dos_votos
    )

    [saida] = _perfil(client)["candidaturas"]

    votos = saida["votos"]
    assert (votos["nominais"], votos["validos"]) == (500, 450)
    atribuicao = votos["atribuicao"]
    assert atribuicao["fonte"] == "TSE"
    assert atribuicao["conjunto"] == "Votação por candidato, município e zona 2026"
    assert atribuicao["url_origem"] == "https://example.org/votacao.zip"
    assert atribuicao["licenca"] == {
        "id": "cc-by-votos",
        "url": "https://example.org/licencas/votos",
    }
    assert datetime.fromisoformat(atribuicao["coletado_em"]) == run_de_votos.started_at
    assert datetime.fromisoformat(atribuicao["gerado_pela_fonte_em"]) == gerado_dos_votos
    # A atribuição da candidatura continua sendo a do `consulta-cand`.
    assert saida["atribuicao"]["conjunto"] == "Consulta de candidatos 2026"
    assert saida["atribuicao"]["licenca"]["id"] == "cc-by"


def test_so_saem_as_chaves_da_lista_explicita_nos_votos(client, run, run_de_votos):
    _votos(run_de_votos, _candidatura(run, _eleicao(), _pessoa()))

    [candidatura] = _perfil(client)["candidaturas"]

    votos = candidatura["votos"]
    assert set(votos) == CHAVES_VOTOS
    assert set(votos["atribuicao"]) == CHAVES_ATRIBUICAO
    assert set(votos["atribuicao"]["licenca"]) == CHAVES_LICENCA


def test_zero_voto_sai_como_zero_e_nao_como_null(client, run, run_de_votos):
    _votos(run_de_votos, _candidatura(run, _eleicao(), _pessoa()), nominais=0, validos=0)

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["votos"] is not None
    assert (candidatura["votos"]["nominais"], candidatura["votos"]["validos"]) == (0, 0)


def test_cada_candidatura_leva_os_votos_da_sua_eleicao_e_a_sem_votos_sai_null(
    client, run, run_de_votos
):
    pessoa = _pessoa()
    primeira = _candidatura(run, _eleicao(), pessoa)
    segunda = _candidatura(run, _eleicao(tse_code=6260, round=2, date=date(2026, 10, 25)), pessoa)
    _candidatura(run, _eleicao(tse_code=6261, round=3, date=date(2026, 11, 1)), pessoa)
    _votos(run_de_votos, primeira, nominais=900, validos=900)
    _votos(run_de_votos, segunda, nominais=1200, validos=1100)

    candidaturas = _perfil(client)["candidaturas"]

    assert [c["eleicao"]["turno"] for c in candidaturas] == [1, 2, 3]
    assert [c["votos"] and c["votos"]["nominais"] for c in candidaturas] == [900, 1200, None]
    assert candidaturas[1]["votos"]["validos"] == 1100


@pytest.mark.parametrize("rotulo", ["Válido", "Anulado sub judice", "Anulado", "Válido (legenda)"])
def test_a_destinacao_dos_votos_sai_como_o_rotulo_do_tse(client, run, run_de_votos, rotulo):
    _votos(run_de_votos, _candidatura(run, _eleicao(), _pessoa()), destination=rotulo)

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["votos"]["destinacao"] == rotulo


def test_destinacao_vazia_de_carga_antiga_sai_null(client, run, run_de_votos):
    _votos(run_de_votos, _candidatura(run, _eleicao(), _pessoa()), destination="")

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["votos"] is not None
    assert candidatura["votos"]["destinacao"] is None


@pytest.mark.parametrize("cargo", CARGOS_SEM_VOTOS_NA_FONTE)
def test_vice_e_suplente_sem_votos_levam_a_marca_de_cargo_sem_votos_na_fonte(client, run, cargo):
    _candidatura(run, _eleicao(), _pessoa(), office_name=cargo)

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["votos"] is None
    assert candidatura["cargo_sem_votos_na_fonte"] is True


@pytest.mark.parametrize(
    "cargo", ["DEPUTADO FEDERAL", "DEPUTADO ESTADUAL", "SENADOR", "GOVERNADOR"]
)
def test_titular_sem_votos_nao_leva_a_marca_porque_a_causa_nao_foi_medida(client, run, cargo):
    _candidatura(run, _eleicao(), _pessoa(), office_name=cargo)

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["votos"] is None
    assert candidatura["cargo_sem_votos_na_fonte"] is False


@pytest.mark.parametrize("cargo", ["  vice-governador ", "Vice-Governador", "1º suplente"])
def test_a_marca_de_cargo_ignora_caixa_e_espacos_nas_pontas(client, run, cargo):
    _candidatura(run, _eleicao(), _pessoa(), office_name=cargo)

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["cargo_sem_votos_na_fonte"] is True


@pytest.mark.parametrize("cargo", ["DEPUTADO FEDERAL", "VICE-GOVERNADOR"])
def test_candidatura_com_votos_nunca_leva_a_marca_nem_para_vice(client, run, run_de_votos, cargo):
    _votos(run_de_votos, _candidatura(run, _eleicao(), _pessoa(), office_name=cargo))

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["votos"] is not None
    assert candidatura["cargo_sem_votos_na_fonte"] is False


def test_a_marca_de_cargo_e_por_candidatura(client, run):
    pessoa = _pessoa()
    _candidatura(run, _eleicao(), pessoa, office_name="VICE-GOVERNADOR")
    _candidatura(run, _eleicao(tse_code=6260, round=2), pessoa, office_name="GOVERNADOR")

    candidaturas = _perfil(client)["candidaturas"]

    assert [c["cargo_sem_votos_na_fonte"] for c in candidaturas] == [True, False]


# --- Titular sem linha de votos: nota factual só com a coleta feita (ADR 0039, Sessão 160) ---
# `sem_votos_na_fonte` é `null` ou `{"gerado_pela_fonte_em": ...}`: o arquivo de votos daquela
# eleição já foi coletado (há linha de outra candidatura) e esta candidatura, que não é vice nem
# suplente, não veio nele. Não diz zero voto nem a causa.

GERADO_EM = datetime(2026, 12, 5, 11, 31, 38, tzinfo=UTC)
NOTA_DE_GERADO_EM = {"gerado_pela_fonte_em": "2026-12-05T11:31:38+00:00"}


def _outra_candidatura_com_votos(run, run_de_votos, eleicao, numero=22222, gerado_em=GERADO_EM):
    """Alguém da mesma eleição que veio no arquivo: prova que a coleta de votos foi feita."""
    outra = _pessoa(tse_candidate_id=SQ + numero, public_name="Outra Pessoa")
    candidatura = _candidatura(run, eleicao, outra, ballot_number=numero)
    _votos(run_de_votos, candidatura, source_generated_at=gerado_em)
    return candidatura


@pytest.mark.parametrize("cargo", ["DEPUTADO FEDERAL", "SENADOR"])
def test_titular_sem_linha_numa_eleicao_com_votos_coletados_leva_a_data_do_arquivo(
    client, run, run_de_votos, cargo
):
    eleicao = _eleicao()
    _outra_candidatura_com_votos(run, run_de_votos, eleicao)
    _candidatura(run, eleicao, _pessoa(), office_name=cargo)

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["votos"] is None
    assert candidatura["cargo_sem_votos_na_fonte"] is False
    assert candidatura["sem_votos_na_fonte"] == NOTA_DE_GERADO_EM


def test_sem_nenhuma_linha_de_votos_na_eleicao_nao_ha_nota(client, run):
    _candidatura(run, _eleicao(), _pessoa())

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["votos"] is None
    assert candidatura["sem_votos_na_fonte"] is None


def test_votos_so_de_outra_eleicao_nao_contam_como_coleta_desta(client, run, run_de_votos):
    _outra_candidatura_com_votos(run, run_de_votos, _eleicao(tse_code=6260, round=2))
    _candidatura(run, _eleicao(), _pessoa())

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["sem_votos_na_fonte"] is None


def test_titular_com_linha_de_votos_nao_leva_nota(client, run, run_de_votos):
    eleicao = _eleicao()
    _outra_candidatura_com_votos(run, run_de_votos, eleicao)
    _votos(run_de_votos, _candidatura(run, eleicao, _pessoa()))

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["votos"] is not None
    assert candidatura["sem_votos_na_fonte"] is None


@pytest.mark.parametrize("cargo", CARGOS_SEM_VOTOS_NA_FONTE)
def test_vice_e_suplente_so_levam_a_nota_do_cargo(client, run, run_de_votos, cargo):
    eleicao = _eleicao()
    _outra_candidatura_com_votos(run, run_de_votos, eleicao)
    _candidatura(run, eleicao, _pessoa(), office_name=cargo)

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["cargo_sem_votos_na_fonte"] is True
    assert candidatura["sem_votos_na_fonte"] is None


def test_a_data_da_nota_e_a_da_carga_mais_recente_da_eleicao(client, run, run_de_votos):
    eleicao = _eleicao()
    _outra_candidatura_com_votos(
        run, run_de_votos, eleicao, numero=22222, gerado_em=datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    )
    _outra_candidatura_com_votos(run, run_de_votos, eleicao, numero=33333, gerado_em=GERADO_EM)
    _outra_candidatura_com_votos(
        run, run_de_votos, eleicao, numero=44444, gerado_em=datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
    )
    _candidatura(run, eleicao, _pessoa())

    [candidatura] = _perfil(client)["candidaturas"]

    assert candidatura["sem_votos_na_fonte"] == NOTA_DE_GERADO_EM


def test_a_data_da_nota_e_a_da_propria_eleicao_e_nao_a_de_outra(client, run, run_de_votos):
    primeira, segunda = _eleicao(), _eleicao(tse_code=6260, round=2)
    _outra_candidatura_com_votos(run, run_de_votos, primeira, numero=22222, gerado_em=GERADO_EM)
    _outra_candidatura_com_votos(
        run, run_de_votos, segunda, numero=33333, gerado_em=datetime(2026, 12, 9, 7, 0, tzinfo=UTC)
    )
    pessoa = _pessoa()
    _candidatura(run, primeira, pessoa)
    _candidatura(run, segunda, pessoa)

    candidaturas = _perfil(client)["candidaturas"]

    assert [c["sem_votos_na_fonte"]["gerado_pela_fonte_em"] for c in candidaturas] == [
        "2026-12-05T11:31:38+00:00",
        "2026-12-09T07:00:00+00:00",
    ]


def test_a_nota_e_por_candidatura(client, run, run_de_votos):
    pessoa = _pessoa()
    primeira, segunda = _eleicao(), _eleicao(tse_code=6260, round=2)
    _outra_candidatura_com_votos(run, run_de_votos, primeira)
    _candidatura(run, primeira, pessoa)
    _candidatura(run, segunda, pessoa)  # nenhuma linha de votos nesta eleição

    candidaturas = _perfil(client)["candidaturas"]

    assert [c["sem_votos_na_fonte"] is not None for c in candidaturas] == [True, False]


def test_numero_de_consultas_nao_cresce_com_titulares_sem_linha_de_votos(client, run, run_de_votos):
    pessoa = _pessoa()
    primeira = _eleicao()
    _outra_candidatura_com_votos(run, run_de_votos, primeira, numero=22222)
    _candidatura(run, primeira, pessoa)
    _perfil(client)  # controle (e aquece o que o Django guarda em cache)
    with CaptureQueriesContext(connection) as com_uma:
        client.get(URL)

    for indice, (codigo, turno) in enumerate([(6260, 2), (6261, 3)]):
        eleicao = _eleicao(tse_code=codigo, round=turno, date=date(2026, 10, 25 + indice))
        _outra_candidatura_com_votos(run, run_de_votos, eleicao, numero=33333 + indice)
        _candidatura(run, eleicao, pessoa)
    with CaptureQueriesContext(connection) as com_tres:
        resposta = client.get(URL)

    candidaturas = resposta.json()["candidaturas"]
    assert [c["sem_votos_na_fonte"] is not None for c in candidaturas] == [True, True, True]
    assert len(com_tres) == len(com_uma)


def test_numero_de_consultas_nao_cresce_com_candidaturas_com_votos(client, run, run_de_votos):
    pessoa = _pessoa()
    _votos(run_de_votos, _candidatura(run, _eleicao(), pessoa))
    _perfil(client)  # controle (e aquece o que o Django guarda em cache)
    with CaptureQueriesContext(connection) as com_uma:
        client.get(URL)

    outras = [
        _candidatura(run, _eleicao(tse_code=6260, round=2, date=date(2026, 10, 25)), pessoa),
        _candidatura(run, _eleicao(tse_code=6261, round=3, date=date(2026, 11, 1)), pessoa),
    ]
    for candidatura in outras:
        _votos(run_de_votos, candidatura)
    with CaptureQueriesContext(connection) as com_tres:
        client.get(URL)

    assert len(com_tres) == len(com_uma)


def test_mesmo_sq_em_outro_ciclo_e_outra_pessoa(client, run):
    _candidatura(run, _eleicao(), _pessoa(public_name="Pessoa de 2026"))
    outra = _pessoa(cycle_year=2022, public_name="Pessoa de 2022")
    _candidatura(run, _eleicao(tse_code=6000, year=2022, date=date(2022, 10, 2)), outra)

    de_2026 = _perfil(client)
    de_2022 = _perfil(client, f"/internal/v1/pessoas/2022-{SQ}/")

    assert de_2026["pessoa"]["nome"] == "Pessoa de 2026"
    assert de_2022["pessoa"]["nome"] == "Pessoa de 2022"
    assert len(de_2026["candidaturas"]) == len(de_2022["candidaturas"]) == 1


def test_pessoa_inexistente_da_404_sem_repetir_o_pedido(client, pessoa_simples):
    _perfil(client)  # controle: a rota existe e a pessoa conhecida responde

    resposta = client.get("/internal/v1/pessoas/2026-9999999999/")

    assert resposta.status_code == 404
    assert "9999999999" not in resposta.content.decode()


@pytest.mark.parametrize(
    "ciclo_sq",
    [
        "2026-abc",
        "2026-",
        "-1000000001",
        "26-1000000001",
        "2026-1000000000001",
        "2026_1",
        "20261",
        # Dígitos árabe-índicos: valem 2026 e 1000000001 em int(), mas não são 0-9.
        "٢٠٢٦-1000000001",
        "2026-١٠٠٠٠٠٠٠٠١",
    ],
)
def test_id_malformado_da_404(client, pessoa_simples, ciclo_sq):
    _perfil(client)  # controle

    resposta = client.get(f"/internal/v1/pessoas/{ciclo_sq}/")

    assert resposta.status_code == 404


@pytest.mark.parametrize(
    "ciclo_sq",
    [
        # Dígitos de outras escritas que NÃO casam com a pessoa da fixture: com `\d` na rota daria
        # 404 do mesmo jeito (pessoa inexistente), mas só depois de ir ao banco.
        "٢٠٢٦-٩٩٩",
        "٣٠٣٠-١",
        # Largura total casa com a fixture: com `\d` na rota daria 200.
        "２０２６-1000000001",
    ],
)
def test_digito_nao_ascii_da_404_sem_consultar_o_banco(
    client, pessoa_simples, ciclo_sq, django_assert_num_queries
):
    _perfil(client)  # controle

    with django_assert_num_queries(0):
        resposta = client.get(f"/internal/v1/pessoas/{ciclo_sq}/")

    assert resposta.status_code == 404


@pytest.mark.parametrize(
    "ciclo_sq",
    [
        # Zero à esquerda no SQ: o int() leria 1000000001 (outra URL para a mesma pessoa).
        "2026-01000000001",
        "2026-0001",
        "2026-0",
        # Não casa com a fixture: o 404 vem da rota, não da ausência do registro.
        "2026-0999999999",
    ],
)
def test_zero_a_esquerda_no_sq_da_404_sem_consultar_o_banco(
    client, pessoa_simples, ciclo_sq, django_assert_num_queries
):
    _perfil(client)  # controle

    with django_assert_num_queries(0):
        resposta = client.get(f"/internal/v1/pessoas/{ciclo_sq}/")

    assert resposta.status_code == 404


@pytest.mark.parametrize("metodo", ["post", "put", "patch", "delete"])
def test_so_aceita_leitura(client, pessoa_simples, metodo):
    _perfil(client)  # controle

    resposta = getattr(client, metodo)(URL)

    assert resposta.status_code == 405


def test_numero_de_consultas_nao_cresce_com_as_candidaturas(client, run):
    pessoa = _pessoa()
    _candidatura(run, _eleicao(), pessoa)
    _perfil(client)  # controle (e aquece o que o Django guarda em cache)
    with CaptureQueriesContext(connection) as com_uma:
        client.get(URL)

    _candidatura(run, _eleicao(tse_code=6260, round=2, date=date(2026, 10, 25)), pessoa)
    _candidatura(run, _eleicao(tse_code=6261, round=3, date=date(2026, 11, 1)), pessoa)
    with CaptureQueriesContext(connection) as com_tres:
        client.get(URL)

    assert len(com_tres) == len(com_uma)


# --- Contrato com o front (P-25) ---
# `tests/contratos/pessoa.json` é lido também por `web/tests/pessoa-contrato.test.mjs`, que o serve
# ao validador do front (`buscarPerfil`). Aqui a API real tem de mandar a mesma FORMA (chaves e tipo
# JSON de cada valor, `null` como tipo próprio); os valores não são comparados.

FIXTURE_DO_CONTRATO = Path(__file__).parent / "contratos" / "pessoa.json"


def _forma(valor):
    if isinstance(valor, dict):
        return {chave: _forma(item) for chave, item in valor.items()}
    if isinstance(valor, list):
        return [_forma(item) for item in valor]
    if valor is None:
        return "null"
    if isinstance(valor, bool):  # antes de `int`: `bool` é subclasse de `int`
        return "boolean"
    if isinstance(valor, int):
        return "integer"
    if isinstance(valor, float):
        return "number"
    return type(valor).__name__


def test_a_forma_da_resposta_da_api_e_a_do_fixture_que_o_front_valida(client, run, run_de_votos):
    fixture = json.loads(FIXTURE_DO_CONTRATO.read_text(encoding="utf-8"))
    completa, vazia, sem_linha = fixture["candidaturas"]
    # Controle: o fixture exercita as duas formas (com e sem votos). Sem isso, a comparação passaria
    # sobre um fixture que só tem `null`.
    assert isinstance(completa["votos"], dict) and vazia["votos"] is None
    assert isinstance(sem_linha["sem_votos_na_fonte"], dict)
    assert completa["sem_votos_na_fonte"] is None and vazia["sem_votos_na_fonte"] is None
    assert isinstance(completa["federacao"], dict) and vazia["federacao"] is None
    assert isinstance(completa["situacao"], str) and vazia["situacao"] is None

    pessoa = _pessoa()
    candidatura = _candidatura(
        run,
        _eleicao(),
        pessoa,
        federation_acronym="FED",
        federation_name="Federação de Teste",
        coalition_name="Coligação de Teste",
        coalition_composition="A / B / C",
        status_code=2,
        status_name="Deferido",
        result_code=1,
        result_name="Eleito",
    )
    _votos(run_de_votos, candidatura, destination="Válido (legenda)")
    _candidatura(
        run,
        _eleicao(tse_code=6260, round=2, date=date(2026, 10, 25)),
        pessoa,
        office_name="VICE-GOVERNADOR",
    )
    terceira = _eleicao(tse_code=6261, round=3, date=date(2026, 11, 1))
    _outra_candidatura_com_votos(run, run_de_votos, terceira)
    _candidatura(run, terceira, pessoa, office_name="GOVERNADOR")

    corpo = _perfil(client)

    assert _forma(corpo) == _forma(fixture)
