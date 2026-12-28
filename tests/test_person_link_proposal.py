"""Proposta de ligação parlamentar × pessoa do TSE (ADR 0047, fatia 2).

Dados sintéticos com os formatos já normalizados nas fatias 1a–1c: nome civil, data de
nascimento e UF de nascimento internos em `Person`, `Deputy` e `Senator`. A regra é nome civil
normalizado (sem acento, maiúsculo, só letras/dígitos, espaços colapsados) + data de nascimento
exata; a UF de nascimento é conferência (divergência ou ausência não impede a proposta e fica na
evidência). Sem par ou com mais de um candidato não propõe; par com ligação em qualquer estado
não é re-proposto; o comando é idempotente, sem rede, e imprime só contagens.
"""

import logging
import socket
from datetime import date
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection
from django.db.models import QuerySet
from django.utils import timezone

from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

HASH = "a" * 64
SEGREDO = "SEGREDO-DE-TESTE-NAO-PODE-APARECER"
NOME_PADRAO = "José da Silva"
DATA_PADRAO = date(1980, 3, 4)


@pytest.fixture
def run():
    fonte = Source.objects.create(
        slug="camara",
        name="Câmara",
        institution="Câmara dos Deputados",
        official_url="https://example.org",
        access_type=Source.AccessType.API,
    )
    dataset = Dataset.objects.create(
        source=fonte,
        slug="deputados",
        name="Deputados",
        url="https://example.org/deputados",
        format=Dataset.Format.JSON,
    )
    return IngestionRun.objects.create(
        dataset=dataset,
        source_url=dataset.url,
        state=IngestionRun.State.SUCCEEDED,
        finished_at=timezone.now(),
        sha256_original=HASH,
    )


def deputado(run, **mudancas):
    from apps.legislature.models import Deputy

    campos = {
        "legislature_id": 57,
        "camara_id": 1,
        "name": "Ana da Câmara",
        "party_acronym": "XYZ",
        "state": "SP",
        "civil_name": NOME_PADRAO,
        "birth_date": DATA_PADRAO,
        "birth_state": "SP",
        "ingestion_run": run,
        **mudancas,
    }
    return Deputy.objects.create(**campos)


def senador(run, **mudancas):
    from apps.legislature.models import Senator

    campos = {
        "senate_id": 5895,
        "name": "Ana do Senado",
        "party_acronym": "XYZ",
        "state": "SP",
        "civil_name": NOME_PADRAO,
        "birth_date": DATA_PADRAO,
        "birth_state": "SP",
        "ingestion_run": run,
        **mudancas,
    }
    return Senator.objects.create(**campos)


def pessoa(**mudancas):
    from apps.elections.models import Person

    campos = {
        "cycle_year": 2026,
        "tse_candidate_id": 1000000001,
        "public_name": "Ana da Urna",
        "civil_name": NOME_PADRAO,
        "birth_date": DATA_PADRAO,
        "birth_state": "SP",
        **mudancas,
    }
    return Person.objects.create(**campos)


def propor():
    from apps.legislature.person_link_proposal import propose_links

    return propose_links()


def ligacoes():
    from apps.legislature.models import ParliamentarianPersonLink

    return list(ParliamentarianPersonLink.objects.order_by("pk"))


def comando():
    saida = StringIO()
    call_command("propose_person_links", stdout=saida)
    return saida.getvalue()


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("José da Silva", "JOSE DA SILVA"),
        ("  jose   DA  silva ", "JOSE DA SILVA"),
        ("José-Da Silva", "JOSE DA SILVA"),
        ("João D'Ávila", "JOAO D AVILA"),
        ("Maria 2ª", "MARIA 2A"),
        ("ﬁlho 2º", "FILHO 2O"),
        ("", ""),
        (" ... - ", ""),
    ],
)
def test_normaliza_nome_civil_sem_acento_maiusculo_sem_pontuacao_e_espacos(entrada, esperado):
    from apps.legislature.person_link_proposal import normalize_civil_name

    assert normalize_civil_name(entrada) == esperado


def test_propoe_ligacao_quando_nome_normalizado_e_data_casam(run):
    ana = deputado(run, civil_name="José da Silva", birth_date=date(1980, 3, 4))
    candidato = pessoa(civil_name="JOSE DA SILVA", birth_date=date(1980, 3, 4))
    antes = (
        ana.name,
        ana.party_acronym,
        ana.state,
        ana.civil_name,
        ana.birth_date,
        ana.birth_state,
        ana.ingestion_run_id,
    )

    resultado = propor()

    assert (
        resultado.deputies,
        resultado.senators,
        resultado.with_identity,
        resultado.persons,
    ) == (1, 0, 1, 1)
    assert (
        resultado.proposed,
        resultado.existing,
        resultado.unpaired,
        resultado.ambiguous,
    ) == (1, 0, 0, 0)
    [link] = ligacoes()
    assert (link.deputy, link.senator, link.person) == (ana, None, candidato)
    assert link.state == "proposed"
    assert link.rule == "civil_name_and_birth_date"
    assert link.matched_name == "JOSE DA SILVA"
    assert link.matched_birth_date == date(1980, 3, 4)
    assert link.parliamentarian_birth_state == "SP"
    assert link.person_birth_state == "SP"
    assert (link.decided_by_id, link.decided_at) == (None, None)
    ana.refresh_from_db()
    assert (
        ana.name,
        ana.party_acronym,
        ana.state,
        ana.civil_name,
        ana.birth_date,
        ana.birth_state,
        ana.ingestion_run_id,
    ) == antes


def test_propoe_ligacao_de_senador(run):
    jose = senador(run)
    candidato = pessoa()

    resultado = propor()

    [link] = ligacoes()
    assert (resultado.proposed, resultado.senators) == (1, 1)
    assert (link.deputy, link.senator, link.person) == (None, jose, candidato)


@pytest.mark.parametrize("tipo", ["deputado", "senador"])
def test_data_diferente_nao_casa(run, tipo):
    if tipo == "deputado":
        deputado(run)
    else:
        senador(run)
    pessoa(birth_date=date(1980, 3, 5))

    resultado = propor()

    assert (resultado.proposed, resultado.unpaired, resultado.ambiguous) == (0, 1, 0)
    assert ligacoes() == []


def test_nome_diferente_nao_casa(run):
    deputado(run)
    pessoa(civil_name="José da Silveira")

    resultado = propor()

    assert (resultado.proposed, resultado.unpaired, resultado.ambiguous) == (0, 1, 0)
    assert ligacoes() == []


def test_dois_candidatos_com_o_mesmo_nome_e_data_nao_propoe(run):
    deputado(run)
    pessoa(tse_candidate_id=1)
    pessoa(tse_candidate_id=2, cycle_year=2022)

    resultado = propor()

    assert (resultado.persons, resultado.proposed, resultado.unpaired, resultado.ambiguous) == (
        2,
        0,
        0,
        1,
    )
    assert ligacoes() == []


def test_uf_divergente_vai_para_a_proposta_com_as_duas_ufs(run):
    deputado(run, birth_state="SP")
    pessoa(birth_state="RJ")

    resultado = propor()

    [link] = ligacoes()
    assert resultado.proposed == 1
    assert (link.parliamentarian_birth_state, link.person_birth_state) == ("SP", "RJ")


@pytest.mark.parametrize(
    ("uf_parlamentar", "uf_pessoa"),
    [("", "SP"), ("SP", "")],
    ids=["sem_uf_no_parlamentar", "sem_uf_na_pessoa"],
)
def test_uf_ausente_em_um_lado_nao_impede_e_grava_vazio(run, uf_parlamentar, uf_pessoa):
    deputado(run, birth_state=uf_parlamentar)
    pessoa(birth_state=uf_pessoa)

    resultado = propor()

    [link] = ligacoes()
    assert resultado.proposed == 1
    assert (link.parliamentarian_birth_state, link.person_birth_state) == (
        uf_parlamentar,
        uf_pessoa,
    )


def test_parlamentar_sem_nome_civil_ou_sem_data_e_ignorado(run):
    deputado(run, camara_id=1, civil_name="", birth_date=DATA_PADRAO)
    deputado(run, camara_id=2, civil_name=NOME_PADRAO, birth_date=None)
    senador(run, senate_id=1, civil_name="", birth_date=DATA_PADRAO)
    senador(run, senate_id=2, civil_name=NOME_PADRAO, birth_date=None)
    pessoa(civil_name=NOME_PADRAO, birth_date=DATA_PADRAO)

    resultado = propor()

    assert (
        resultado.deputies,
        resultado.senators,
        resultado.with_identity,
        resultado.persons,
    ) == (2, 2, 0, 1)
    assert (
        resultado.proposed,
        resultado.existing,
        resultado.unpaired,
        resultado.ambiguous,
    ) == (0, 0, 0, 0)
    assert ligacoes() == []


def test_comando_propoe_e_imprime_so_contagens(run):
    deputado(run, camara_id=1, civil_name="Ana Candidata", birth_date=date(1980, 1, 1))
    deputado(run, camara_id=2, civil_name="Beto Sem Par", birth_date=date(1970, 2, 3))
    deputado(run, camara_id=3, civil_name="Sem Data", birth_date=None)
    senador(run, senate_id=1, civil_name="Beto Candidato", birth_date=date(1970, 2, 2))
    senador(run, senate_id=2, civil_name="Carla Candidata", birth_date=date(1975, 3, 3))
    pessoa(tse_candidate_id=1, civil_name="ANA CANDIDATA", birth_date=date(1980, 1, 1))
    pessoa(tse_candidate_id=2, civil_name="Beto Candidato", birth_date=date(1970, 2, 2))
    pessoa(tse_candidate_id=3, civil_name="Carla Candidata", birth_date=date(1975, 3, 3))
    pessoa(tse_candidate_id=4, civil_name="CARLA CANDIDATA", birth_date=date(1975, 3, 3))
    pessoa(tse_candidate_id=5, civil_name=SEGREDO, birth_date=None)

    saida = comando()

    assert saida == (
        "Deputados 3, senadores 2, com identidade 4, pessoas 4; "
        "propostas 2, já existentes 0, sem par 1, ambíguos 1.\n"
    )
    assert SEGREDO not in saida
    assert len(ligacoes()) == 2


@pytest.mark.parametrize("tipo", ["deputado", "senador"])
def test_rodar_duas_vezes_e_idempotente(run, tipo):
    if tipo == "deputado":
        deputado(run)
    else:
        senador(run)
    pessoa()

    primeiro = propor()
    segundo = propor()

    assert (primeiro.proposed, primeiro.existing) == (1, 0)
    assert (segundo.proposed, segundo.existing) == (0, 1)
    assert len(ligacoes()) == 1


@pytest.mark.parametrize("tipo", ["deputado", "senador"])
@pytest.mark.parametrize("estado", ["proposed", "confirmed", "refused", "revoked"])
def test_par_existente_em_qualquer_estado_nao_e_reproposto(run, tipo, estado):
    from django.contrib.auth import get_user_model

    from apps.legislature.models import ParliamentarianPersonLink

    ana = deputado(run) if tipo == "deputado" else senador(run)
    candidato = pessoa()
    campos = {
        "person": candidato,
        "deputy" if tipo == "deputado" else "senator": ana,
        "matched_name": "JOSE DA SILVA",
        "matched_birth_date": DATA_PADRAO,
        "parliamentarian_birth_state": "SP",
        "person_birth_state": "SP",
        "state": estado,
    }
    if estado != "proposed":
        campos["decided_by"] = get_user_model().objects.create_user("operador")
        campos["decided_at"] = timezone.now()
    antes = ParliamentarianPersonLink.objects.create(**campos)
    antes_valores = (
        antes.state,
        antes.decided_by_id,
        antes.decided_at,
        antes.matched_name,
        antes.matched_birth_date,
    )

    resultado = propor()

    assert (resultado.proposed, resultado.existing) == (0, 1)
    assert ParliamentarianPersonLink.objects.count() == 1
    antes.refresh_from_db()
    assert (
        antes.state,
        antes.decided_by_id,
        antes.decided_at,
        antes.matched_name,
        antes.matched_birth_date,
    ) == antes_valores


def test_nome_que_normaliza_vazio_e_ignorado_dos_dois_lados(run):
    deputado(run, camara_id=1, civil_name="...")
    deputado(run, camara_id=2, civil_name=" - ")
    senador(run, senate_id=1, civil_name="---")
    pessoa(tse_candidate_id=1, civil_name="...")
    pessoa(tse_candidate_id=2, civil_name="  ")

    resultado = propor()

    assert (
        resultado.deputies,
        resultado.senators,
        resultado.with_identity,
        resultado.persons,
    ) == (2, 1, 0, 0)
    assert (
        resultado.proposed,
        resultado.existing,
        resultado.unpaired,
        resultado.ambiguous,
    ) == (0, 0, 0, 0)
    assert ligacoes() == []


def test_deputado_em_duas_legislaturas_gera_uma_proposta_por_linha(run):
    primeiro = deputado(run, legislature_id=57, camara_id=1)
    segundo = deputado(run, legislature_id=58, camara_id=1)
    candidato = pessoa()

    resultado = propor()

    assert resultado.proposed == 2
    vinculos = ligacoes()
    assert {link.deputy for link in vinculos} == {primeiro, segundo}
    assert {link.person for link in vinculos} == {candidato}


def test_nao_faz_nenhuma_requisicao_de_rede(run, monkeypatch):
    def proibido(*args, **kwargs):
        raise AssertionError("o comando tentou usar a rede")

    deputado(run)
    pessoa()
    monkeypatch.setattr(socket.socket, "connect", proibido)
    monkeypatch.setattr(socket, "create_connection", proibido)

    comando()

    assert len(ligacoes()) == 1


def mensagem_de_falha(classe):
    return (
        f"A proposta de ligações falhou de forma inesperada ({classe}). "
        "Pode rodar de novo: par já gravado não é proposto outra vez."
    )


def falha_na_gravacao(monkeypatch, erro):
    def falha(self, objs, *args, **kwargs):
        raise erro

    monkeypatch.setattr(QuerySet, "bulk_create", falha)


def test_recusa_do_banco_nao_mostra_o_nome_nem_a_data(run, capsys, caplog):
    from apps.legislature.models import ParliamentarianPersonLink

    deputado(run)
    pessoa()
    # Restrição temporária, desfeita com a transação do teste: faz o PostgreSQL recusar a linha e
    # escrever o DETAIL de verdade, com os valores dela.
    with connection.cursor() as cursor:
        cursor.execute(
            f"ALTER TABLE {ParliamentarianPersonLink._meta.db_table} "
            "ADD CONSTRAINT p45_recusa CHECK (matched_name = '')"
        )
    with pytest.raises(IntegrityError) as bruto:
        propor()
    assert "JOSE DA SILVA" in str(bruto.value) and "1980-03-04" in str(bruto.value)

    caplog.set_level(logging.DEBUG)
    capsys.readouterr()
    caplog.clear()
    saida, erros = StringIO(), StringIO()

    with pytest.raises(CommandError) as erro:
        call_command("propose_person_links", stdout=saida, stderr=erros)

    assert str(erro.value) == mensagem_de_falha("IntegrityError")
    assert erro.value.__cause__ is None and erro.value.__context__ is None
    do_processo = capsys.readouterr()
    canais = saida.getvalue() + erros.getvalue() + do_processo.out + do_processo.err + caplog.text
    assert "JOSE DA SILVA" not in canais and "1980-03-04" not in canais


def test_falha_inesperada_mostra_so_a_classe_da_excecao(run, monkeypatch):
    deputado(run)
    pessoa()
    falha_na_gravacao(monkeypatch, RuntimeError(f"DETAIL: Failing row contains ({SEGREDO})"))

    with pytest.raises(CommandError) as erro:
        comando()

    assert str(erro.value) == mensagem_de_falha("RuntimeError")


def test_classe_com_nome_que_nao_e_identificador_vira_interrogacao(run, monkeypatch):
    deputado(run)
    pessoa()
    forjada = type("Falsa\nforjada: tudo certo", (Exception,), {})
    falha_na_gravacao(monkeypatch, forjada(SEGREDO))

    with pytest.raises(CommandError) as erro:
        comando()

    assert str(erro.value) == mensagem_de_falha("?")
