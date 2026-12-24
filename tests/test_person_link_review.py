"""Decisão humana sobre a ligação parlamentar × pessoa (ADR 0047, fatia 2).

Testes diretos de `person_link_review.decide`: transições, contagem de ignoradas (inclusive id
inexistente), exigência de operador com permissão de alterar a ligação, e que as origens não são
tocadas. A serialização real entre duas conexões (`select_for_update`) é exercitada em
`tests/test_person_link_concurrency.py`. Dados sintéticos.
"""

from datetime import date, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db

HASH = "a" * 64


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


@pytest.fixture
def base(run):
    from apps.elections.models import Person
    from apps.legislature.models import Deputy

    deputado = Deputy.objects.create(
        legislature_id=57,
        camara_id=1,
        name="Ana da Câmara",
        party_acronym="XYZ",
        state="SP",
        civil_name="Nome Civil da Ana",
        birth_date=date(1980, 3, 4),
        birth_state="SP",
        ingestion_run=run,
    )
    pessoa = Person.objects.create(
        cycle_year=2026,
        tse_candidate_id=1000000001,
        public_name="Ana da Urna",
        civil_name="Nome Civil da Ana",
        birth_date=date(1980, 3, 4),
        birth_state="SP",
    )
    return deputado, pessoa


@pytest.fixture
def operador():
    return get_user_model().objects.create_superuser("operador")


def _link(pessoa, deputado, **campos):
    from apps.legislature.models import ParliamentarianPersonLink

    base = {
        "person": pessoa,
        "deputy": deputado,
        "matched_name": "NOME CIVIL DA ANA",
        "matched_birth_date": date(1980, 3, 4),
        "parliamentarian_birth_state": "SP",
        "person_birth_state": "SP",
    }
    return ParliamentarianPersonLink.objects.create(**{**base, **campos})


def _decide(ids, estado, usuario):
    from apps.legislature.person_link_review import decide

    return decide(ids, estado, usuario)


def test_decide_confirma_conta_ignoradas_e_preserva_origem(base, operador):
    from apps.elections.models import Person
    from apps.legislature.models import Deputy

    deputado, pessoa = base
    proposta = _link(pessoa, deputado)
    ja_confirmada = get_user_model().objects.create_user("anterior")
    decidido_em = timezone.now() - timedelta(days=1)
    outra = _link(
        pessoa,
        Deputy.objects.create(
            legislature_id=57,
            camara_id=2,
            name="Beto da Câmara",
            state="SP",
            ingestion_run=deputado.ingestion_run,
        ),
        state="confirmed",
        decided_by=ja_confirmada,
        decided_at=decidido_em,
    )

    resultado = _decide([proposta.pk, outra.pk, 999999], "confirmed", operador)

    assert resultado.decided == 1
    assert resultado.skipped == 2
    assert resultado.decided_ids == (proposta.pk,)
    proposta.refresh_from_db()
    outra.refresh_from_db()
    assert (proposta.state, proposta.decided_by) == ("confirmed", operador)
    assert (outra.state, outra.decided_by, outra.decided_at) == (
        "confirmed",
        ja_confirmada,
        decidido_em,
    )
    assert Deputy.objects.filter(pk=deputado.pk).exists()
    assert Person.objects.filter(pk=pessoa.pk).exists()


def test_decide_desfaz_confirmed_e_grava_o_novo_operador(base, operador):
    deputado, pessoa = base
    anterior = get_user_model().objects.create_user("anterior")
    link = _link(
        pessoa,
        deputado,
        state="confirmed",
        decided_by=anterior,
        decided_at=timezone.now() - timedelta(days=1),
    )
    antes = timezone.now()

    resultado = _decide([link.pk], "revoked", operador)

    link.refresh_from_db()
    assert (resultado.decided, resultado.decided_ids) == (1, (link.pk,))
    assert link.state == "revoked"
    assert link.decided_by == operador
    assert antes <= link.decided_at <= timezone.now()


@pytest.mark.parametrize("estado", ["proposed", "bogus", None])
def test_decide_recusa_estado_invalido(base, operador, estado):
    with pytest.raises(ValueError, match="estado de decisão inválido"):
        _decide([], estado, operador)


def test_decide_exige_operador_autenticado(base):
    usuario = get_user_model()(username="sem-pk")

    for invalido in (None, usuario):
        with pytest.raises(ValueError, match="operador autenticado"):
            _decide([], "confirmed", invalido)


def test_decide_exige_permissao_e_nao_muda_nada(base):
    deputado, pessoa = base
    link = _link(pessoa, deputado)
    sem_permissao = get_user_model().objects.create_user("sem-permissao")

    with pytest.raises(PermissionDenied, match="permissão"):
        _decide([link.pk], "confirmed", sem_permissao)

    link.refresh_from_db()
    assert (link.state, link.decided_by_id, link.decided_at) == ("proposed", None, None)


def test_decide_aceita_staff_com_a_permissao_de_alterar_a_ligacao(base):
    from django.contrib.auth.models import Permission

    deputado, pessoa = base
    link = _link(pessoa, deputado)
    operador = get_user_model().objects.create_user("com-permissao", is_staff=True)
    operador.user_permissions.add(
        Permission.objects.get(
            content_type__app_label="legislature",
            content_type__model="parliamentarianpersonlink",
            codename="change_parliamentarianpersonlink",
        )
    )

    resultado = _decide([link.pk], "confirmed", operador)

    link.refresh_from_db()
    assert (resultado.decided, link.state, link.decided_by) == (1, "confirmed", operador)
