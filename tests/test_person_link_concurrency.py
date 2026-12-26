"""Concorrência real entre duas conexões PostgreSQL nas ligações parlamentar × pessoa (ADR 0047).

Dados sintéticos. Exercita, com duas conexões de verdade (o PostgreSQL do CI), o que os testes de
uma conexão não alcançam:

- duas revisões simultâneas no admin (`person_link_review.decide`): o `select_for_update` deixa só
  uma decidir; a outra espera e conta a linha como ignorada;
- duas propostas simultâneas (`propose_links`, deputado e senador): a segunda espera a trava,
  enxerga as ligações da primeira e as conta como já existentes;
- proposta × retirada da Câmara (`propose_links` × `deputy_identity_retirement.erase`): a proposta
  trava os `Deputy`; a retirada espera, limpa os campos e apaga a ligação recém-criada;
- proposta × retirada do TSE com par já ligado (`Person` apagada durante a espera da trava ou
  entre a leitura dos pares e a das pessoas): nada é proposto e o comando termina;
- proposta × retirada do TSE com par novo (`Person` apagada depois de lida): o `INSERT` da
  proposta perde a corrida para a FK (`IntegrityError`, sqlstate 23503) e nenhuma ligação fica no
  banco.

Cada worker abre a conexão antes de o teste começar, e as paradas da coordenação têm prazo (3 s):
onde o outro lado está bloqueado no lock do PostgreSQL, o lado que segura o lock espera o prazo
e segue (revisões, retirada da Câmara e propostas simultâneas levam ~3 s por caso). Os dois da
retirada do TSE coordenam por eventos e são rápidos. Nos testes de revisão e de retirada da
Câmara o prazo é a janela de detecção: sem o lock, os dois lados passam antes dele.
"""

import threading
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, connections
from django.utils import timezone

from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db(transaction=True)

PRAZO = 3.0


@pytest.fixture
def banco():
    fonte = Source.objects.create(
        slug="camara",
        name="Câmara dos Deputados",
        institution="Câmara dos Deputados",
        official_url="https://example.org",
        access_type=Source.AccessType.API,
    )
    dataset = Dataset.objects.create(
        source=fonte,
        slug="deputados-identidade",
        name="Identidade dos deputados",
        url="https://example.org/deputados.csv",
        format=Dataset.Format.CSV,
    )
    run = IngestionRun.objects.create(
        dataset=dataset,
        source_url=dataset.url,
        state=IngestionRun.State.SUCCEEDED,
        finished_at=timezone.now(),
        sha256_original="a" * 64,
    )
    return dataset, run


def _deputado(run, **mudancas):
    from apps.legislature.models import Deputy

    campos = {
        "legislature_id": 57,
        "camara_id": 1,
        "name": "Ana da Câmara",
        "party_acronym": "XYZ",
        "state": "SP",
        "ingestion_run": run,
    }
    return Deputy.objects.create(**{**campos, **mudancas})


def _pessoa(**mudancas):
    from apps.elections.models import Person

    campos = {
        "cycle_year": 2026,
        "tse_candidate_id": 1000000001,
        "public_name": "Ana da Urna",
        "civil_name": "Nome Civil da Ana",
        "birth_date": date(1980, 3, 4),
        "birth_state": "SP",
    }
    return Person.objects.create(**{**campos, **mudancas})


def _ligar(pessoa, deputado):
    from apps.legislature.models import ParliamentarianPersonLink

    return ParliamentarianPersonLink.objects.create(
        person=pessoa,
        deputy=deputado,
        matched_name="NOME CIVIL DA ANA",
        matched_birth_date=date(1980, 3, 4),
        parliamentarian_birth_state="SP",
        person_birth_state="SP",
    )


def _em_duas_conexoes(*funcoes):
    """Roda cada função numa thread com a própria conexão; devolve (resultados, erros).

    Abre cada conexão antes de soltar as funções: os prazos de cada teste medem a query, não o
    connect.
    """
    resultados, erros = [None] * len(funcoes), [None] * len(funcoes)
    prontas = [threading.Event() for _ in funcoes]
    largada = threading.Event()

    def executar(indice, funcao):
        try:
            connections[connection.alias].ensure_connection()
            prontas[indice].set()
            if not largada.wait(30.0):
                raise RuntimeError("largada não veio")
            resultados[indice] = funcao()
        except Exception as erro:  # devolvido ao teste, não perdido na thread
            erros[indice] = erro
        finally:
            prontas[indice].set()
            connections.close_all()

    threads = [
        threading.Thread(target=executar, args=(i, funcao), name=f"conexao-{i}")
        for i, funcao in enumerate(funcoes)
    ]
    for thread in threads:
        thread.start()
    # Só depois de todas as conexões abertas as funções começam: os prazos de cada teste medem a
    # query, não o connect de uma das pontas.
    for indice, evento in enumerate(prontas):
        assert evento.wait(30.0), f"a conexão da thread {indice} não abriu"
    largada.set()
    for thread in threads:
        thread.join(30.0)
    vivas = [thread.name for thread in threads if thread.is_alive()]
    assert not vivas, f"conexão não terminou no prazo: {vivas}"
    return resultados, erros


def test_duas_revisoes_simultaneas_so_uma_decide(banco, monkeypatch):
    from apps.legislature import person_link_review

    _, run = banco
    link = _ligar(_pessoa(), _deputado(run))
    ana = get_user_model().objects.create_superuser("ana")
    beto = get_user_model().objects.create_superuser("beto")
    relogio = timezone.now
    barreira = threading.Barrier(2, timeout=PRAZO)

    class Relogio:
        @staticmethod
        def now():
            try:
                barreira.wait()
            except threading.BrokenBarrierError:
                pass
            return relogio()

    monkeypatch.setattr(person_link_review, "timezone", Relogio)
    resultados, erros = _em_duas_conexoes(
        lambda: person_link_review.decide([link.pk], "confirmed", ana),
        lambda: person_link_review.decide([link.pk], "refused", beto),
    )

    assert erros == [None, None]
    decididos = [resultado.decided for resultado in resultados]
    assert sorted(decididos) == [0, 1]
    ganhou = resultados[decididos.index(1)]
    perdeu = resultados[decididos.index(0)]
    assert (ganhou.decided_ids, ganhou.skipped) == ((link.pk,), 0)
    assert (perdeu.decided_ids, perdeu.skipped) == ((), 1)
    link.refresh_from_db()
    if decididos[0]:
        assert (link.state, link.decided_by) == ("confirmed", ana)
    else:
        assert (link.state, link.decided_by) == ("refused", beto)
    assert link.decided_at is not None


def test_proposta_e_retirada_da_camara_simultaneas_nao_deixam_ligacao(banco):
    from apps.legislature import deputy_identity_retirement, person_link_proposal
    from apps.legislature.models import ParliamentarianPersonLink

    dataset, run = banco
    deputado = _deputado(
        run, civil_name="Nome Civil da Ana", birth_date=date(1980, 3, 4), birth_state="SP"
    )
    _pessoa()
    leu_deputados = threading.Event()
    retirada_terminou = threading.Event()

    def wrapper(execute, sql, params, many, context):
        resultado = execute(sql, params, many, context)
        if (
            'FROM "legislature_deputy"' in sql
            and '"birth_date"' in sql
            and not leu_deputados.is_set()
        ):
            leu_deputados.set()
            retirada_terminou.wait(PRAZO)
        return resultado

    def propor():
        with connection.execute_wrapper(wrapper):
            return person_link_proposal.propose_links()

    def retirar():
        try:
            assert leu_deputados.wait(PRAZO * 2), "a proposta não leu legislature_deputy"
            return deputy_identity_retirement.erase(dataset, {str(deputado.camara_id)})
        finally:
            retirada_terminou.set()

    resultados, erros = _em_duas_conexoes(propor, retirar)

    assert erros == [None, None]
    proposta, retirada = resultados
    assert proposta.proposed == 1
    assert retirada[0] == 1 and retirada[2] == 1
    deputado.refresh_from_db()
    assert (deputado.civil_name, deputado.birth_date, deputado.birth_state) == ("", None, "")
    assert ParliamentarianPersonLink.objects.count() == 0


def _senador(run):
    from apps.legislature.models import Senator

    return Senator.objects.create(
        senate_id=5895,
        name="Ana do Senado",
        party_acronym="XYZ",
        state="SP",
        civil_name="Nome Civil da Ana",
        birth_date=date(1980, 3, 4),
        birth_state="SP",
        ingestion_run=run,
    )


@pytest.mark.parametrize("tipo", ["deputy", "senator"])
def test_duas_propostas_simultaneas_a_segunda_ve_as_ligacoes_da_primeira(banco, tipo):
    from apps.legislature import person_link_proposal
    from apps.legislature.models import ParliamentarianPersonLink

    _, run = banco
    if tipo == "deputy":
        _deputado(run, civil_name="Nome Civil da Ana", birth_date=date(1980, 3, 4))
    else:
        _senador(run)
    _pessoa()
    primeira_travou = threading.Event()
    segunda_pediu_a_trava = threading.Event()
    segunda_terminou = threading.Event()
    segunda_nao_terminou = []

    def pede_a_trava(sql):
        return f'FROM "legislature_{tipo}"' in sql and "FOR UPDATE" in sql

    def na_primeira(execute, sql, params, many, context):
        resultado = execute(sql, params, many, context)
        if pede_a_trava(sql):
            primeira_travou.set()
            assert segunda_pediu_a_trava.wait(PRAZO * 2), "a segunda não chegou à trava"
            segunda_nao_terminou.append(not segunda_terminou.wait(PRAZO))
        return resultado

    def na_segunda(execute, sql, params, many, context):
        if pede_a_trava(sql):
            segunda_pediu_a_trava.set()
        return execute(sql, params, many, context)

    def primeira():
        with connection.execute_wrapper(na_primeira):
            return person_link_proposal.propose_links()

    def segunda():
        try:
            assert primeira_travou.wait(PRAZO * 2), "a primeira não travou as linhas"
            with connection.execute_wrapper(na_segunda):
                return person_link_proposal.propose_links()
        finally:
            segunda_terminou.set()

    resultados, erros = _em_duas_conexoes(primeira, segunda)

    assert erros == [None, None]
    assert segunda_nao_terminou == [True]
    assert [(r.proposed, r.existing) for r in resultados] == [(1, 0), (0, 1)]
    assert ParliamentarianPersonLink.objects.count() == 1


def test_par_ja_ligado_com_pessoa_apagada_na_espera_da_trava_nao_falha(banco):
    """A retirada do TSE termina enquanto a proposta espera a trava: nada a inserir."""
    from django.db import transaction

    from apps.legislature import person_link_proposal
    from apps.legislature.models import Deputy, ParliamentarianPersonLink

    _, run = banco
    deputado = _deputado(run, civil_name="Nome Civil da Ana", birth_date=date(1980, 3, 4))
    pessoa = _pessoa()
    _ligar(pessoa, deputado)
    linha_travada = threading.Event()
    proposta_pediu_a_trava = threading.Event()

    def na_proposta(execute, sql, params, many, context):
        if 'FROM "legislature_deputy"' in sql and "FOR UPDATE" in sql:
            proposta_pediu_a_trava.set()
        return execute(sql, params, many, context)

    def segurar_e_apagar():
        with transaction.atomic():
            list(Deputy.objects.select_for_update())
            linha_travada.set()
            assert proposta_pediu_a_trava.wait(PRAZO * 2), "a proposta não chegou à trava"
            pessoa.delete()
        return True

    def propor():
        assert linha_travada.wait(PRAZO * 2), "a linha não foi travada"
        with connection.execute_wrapper(na_proposta):
            return person_link_proposal.propose_links()

    resultados, erros = _em_duas_conexoes(propor, segurar_e_apagar)

    assert erros == [None, None]
    proposta = resultados[0]
    assert (proposta.proposed, proposta.existing, proposta.unpaired) == (0, 0, 1)
    assert ParliamentarianPersonLink.objects.count() == 0


def test_par_ja_ligado_com_pessoa_apagada_entre_as_leituras_nao_falha(banco):
    """Os pares são lidos antes das pessoas: a retirada entre as duas leituras não vira insert."""
    from apps.legislature import person_link_proposal
    from apps.legislature.models import ParliamentarianPersonLink

    _, run = banco
    deputado = _deputado(run, civil_name="Nome Civil da Ana", birth_date=date(1980, 3, 4))
    pessoa = _pessoa()
    _ligar(pessoa, deputado)
    primeira_leitura = threading.Event()
    pessoa_apagada = threading.Event()

    def na_proposta(execute, sql, params, many, context):
        resultado = execute(sql, params, many, context)
        leu_pares_ou_pessoas = (
            'FROM "legislature_parliamentarianpersonlink"' in sql
            or 'FROM "elections_person"' in sql
        )
        if leu_pares_ou_pessoas and not primeira_leitura.is_set():
            primeira_leitura.set()
            assert pessoa_apagada.wait(PRAZO * 2), "a retirada do TSE não terminou"
        return resultado

    def propor():
        with connection.execute_wrapper(na_proposta):
            return person_link_proposal.propose_links()

    def apagar_pessoa():
        assert primeira_leitura.wait(PRAZO * 2), "a proposta não leu pares nem pessoas"
        pessoa.delete()
        pessoa_apagada.set()
        return True

    resultados, erros = _em_duas_conexoes(propor, apagar_pessoa)

    assert erros == [None, None]
    proposta = resultados[0]
    assert (proposta.proposed, proposta.existing, proposta.unpaired) == (0, 0, 1)
    assert ParliamentarianPersonLink.objects.count() == 0


def test_retirada_do_tse_durante_a_proposta_falha_na_fk_e_nao_deixa_ligacao(banco):
    from apps.elections.models import Person
    from apps.legislature import person_link_proposal
    from apps.legislature.models import ParliamentarianPersonLink

    _, run = banco
    _deputado(run, civil_name="Nome Civil da Ana", birth_date=date(1980, 3, 4), birth_state="SP")
    pessoa = _pessoa()
    vai_inserir = threading.Event()
    pessoa_apagada = threading.Event()

    def wrapper(execute, sql, params, many, context):
        if sql.lstrip().startswith('INSERT INTO "legislature_parliamentarianpersonlink"'):
            vai_inserir.set()
            assert pessoa_apagada.wait(PRAZO * 2), "a retirada do TSE não terminou"
        return execute(sql, params, many, context)

    def propor():
        with connection.execute_wrapper(wrapper):
            return person_link_proposal.propose_links()

    def apagar_pessoa():
        assert vai_inserir.wait(PRAZO * 2), "a proposta não chegou ao INSERT da ligação"
        pessoa.delete()
        pessoa_apagada.set()
        return True

    resultados, erros = _em_duas_conexoes(propor, apagar_pessoa)

    assert resultados[1] is True
    assert isinstance(erros[0], IntegrityError)
    causa = erros[0].__cause__
    assert getattr(causa, "sqlstate", None) == "23503"  # foreign_key_violation (FK de person)
    assert not Person.objects.filter(pk=pessoa.pk).exists()
    assert ParliamentarianPersonLink.objects.count() == 0
