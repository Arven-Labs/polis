"""Modelo `Deputy`, constraints, admin só de leitura e migração em dia (Sessão 54)."""

from datetime import date

import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from apps.sources.models import Dataset, IngestionRun, Source

pytestmark = pytest.mark.django_db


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
        name="Deputados em exercício",
        url="https://example.org/deputados",
        format=Dataset.Format.JSON,
    )
    return IngestionRun.objects.create(
        dataset=dataset,
        source_url=dataset.url,
        state=IngestionRun.State.SUCCEEDED,
        finished_at=timezone.now(),
        sha256_original="a" * 64,
    )


def deputado(run, **mudancas):
    from apps.legislature.models import Deputy

    campos = {
        "legislature_id": 57,
        "camara_id": 1,
        "name": "Ana da Câmara",
        "party_acronym": "XYZ",
        "state": "SP",
        "ingestion_run": run,
        **mudancas,
    }
    return Deputy.objects.create(**campos)


def test_str_mostra_so_o_nome_parlamentar(run):
    assert str(deputado(run)) == "Ana da Câmara"


def test_mesma_legislatura_e_id_da_camara_nao_se_repetem(run):
    deputado(run)
    with pytest.raises(IntegrityError), transaction.atomic():
        deputado(run, name="Outro")


def test_mesmo_id_em_outra_legislatura_e_permitido(run):
    deputado(run)
    deputado(run, legislature_id=58)


def test_nome_vazio_e_barrado_pelo_banco(run):
    with pytest.raises(IntegrityError), transaction.atomic():
        deputado(run, name="")


def test_execucao_de_origem_com_deputado_nao_pode_ser_apagada(run):
    from django.db.models import ProtectedError

    deputado(run)
    with pytest.raises(ProtectedError):
        run.delete()


def test_deputado_sem_identidade_tem_campos_internos_vazios(run):
    ana = deputado(run)
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")


def test_admin_lista_deputados_e_so_deixa_ler(admin_client, run):
    ana = deputado(run)
    resposta = admin_client.get("/admin/legislature/deputy/")
    assert resposta.status_code == 200
    assert "Ana da Câmara" in resposta.content.decode()
    assert admin_client.get("/admin/legislature/deputy/add/").status_code == 403
    assert admin_client.get(f"/admin/legislature/deputy/{ana.pk}/delete/").status_code == 403
    assert admin_client.post(f"/admin/legislature/deputy/{ana.pk}/change/", {}).status_code == 403


def test_admin_nao_mostra_os_campos_internos_de_identidade_do_deputado(admin_client, run):
    import re
    from datetime import date

    ana = deputado(
        run,
        civil_name="Nome Civil Secreto",
        birth_date=date(1975, 3, 4),
        birth_state="MG",
    )

    def sem_csrf(html):
        # O `csrfmiddlewaretoken` é aleatório a cada GET e poderia sortear "MG" em 2 letras.
        return re.sub(r'<input[^>]*name="csrfmiddlewaretoken"[^>]*>', "", html)

    detalhe = admin_client.get(f"/admin/legislature/deputy/{ana.pk}/change/")
    assert detalhe.status_code == 200
    texto = sem_csrf(detalhe.content.decode())
    assert "Ana da Câmara" in texto
    assert "nome parlamentar" in texto.lower()
    for caminho in ("/admin/legislature/deputy/", f"/admin/legislature/deputy/{ana.pk}/change/"):
        texto = sem_csrf(admin_client.get(caminho).content.decode())
        for valor in ("Nome Civil Secreto", "1975-03-04", "04/03/1975", "MG"):
            assert valor not in texto, caminho
        for rotulo in (
            "nome civil (interno)",
            "data de nascimento (interno)",
            "UF de nascimento (interno)",
        ):
            assert rotulo.lower() not in texto.lower(), caminho


def test_nao_ha_migracao_pendente():
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)


def senador(run, **mudancas):
    from apps.legislature.models import Senator

    campos = {
        "senate_id": 5895,
        "name": "Ana do Senado",
        "party_acronym": "XYZ",
        "state": "SP",
        "ingestion_run": run,
        **mudancas,
    }
    return Senator.objects.create(**campos)


def test_senador_sem_identidade_tem_campos_internos_vazios(run):
    ana = senador(run)
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")


def test_admin_nao_mostra_os_campos_internos_de_identidade_do_senador(admin_client, run):
    import re
    from datetime import date

    ana = senador(
        run,
        civil_name="Nome Civil Secreto",
        birth_date=date(1975, 3, 4),
        birth_state="MG",
    )

    def sem_csrf(html):
        # O `csrfmiddlewaretoken` é aleatório a cada GET e poderia sortear "MG" em 2 letras.
        return re.sub(r'<input[^>]*name="csrfmiddlewaretoken"[^>]*>', "", html)

    detalhe = admin_client.get(f"/admin/legislature/senator/{ana.pk}/change/")
    assert detalhe.status_code == 200
    texto = sem_csrf(detalhe.content.decode())
    assert "Ana do Senado" in texto
    assert "nome parlamentar" in texto.lower()
    for caminho in ("/admin/legislature/senator/", f"/admin/legislature/senator/{ana.pk}/change/"):
        texto = sem_csrf(admin_client.get(caminho).content.decode())
        for valor in ("Nome Civil Secreto", "1975-03-04", "04/03/1975", "MG"):
            assert valor not in texto, caminho
        for rotulo in (
            "nome civil (interno)",
            "data de nascimento (interno)",
            "UF de nascimento (interno)",
        ):
            assert rotulo.lower() not in texto.lower(), caminho
    assert admin_client.get("/admin/legislature/senator/add/").status_code == 403
    assert admin_client.get(f"/admin/legislature/senator/{ana.pk}/delete/").status_code == 403
    assert admin_client.post(f"/admin/legislature/senator/{ana.pk}/change/", {}).status_code == 403


def _pessoa(**mudancas):
    from apps.elections.models import Person

    campos = {
        "cycle_year": 2026,
        "tse_candidate_id": 1000000001,
        "public_name": "Ana da Urna",
        "civil_name": "Nome Civil da Ana",
        "birth_date": date(1980, 3, 4),
        "birth_state": "SP",
        **mudancas,
    }
    return Person.objects.create(**campos)


def _usuario():
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_user("operador")


def _ligacao(pessoa, **campos):
    from apps.legislature.models import ParliamentarianPersonLink

    base = {
        "person": pessoa,
        "matched_name": "NOME CIVIL DA ANA",
        "matched_birth_date": date(1980, 3, 4),
        "parliamentarian_birth_state": "SP",
        "person_birth_state": "SP",
    }
    return ParliamentarianPersonLink.objects.create(**{**base, **campos})


def test_ligacao_exige_exatamente_um_parlamentar(run):
    ana = deputado(run)
    jose = senador(run)
    pessoa = _pessoa()

    with pytest.raises(IntegrityError), transaction.atomic():
        _ligacao(pessoa, deputy=ana, senator=jose)
    with pytest.raises(IntegrityError), transaction.atomic():
        _ligacao(pessoa)
    assert _ligacao(pessoa, deputy=ana).deputy == ana
    assert _ligacao(pessoa, senator=jose).senator == jose


def test_ligacao_e_unica_por_par_e_aceita_varias_por_parlamentar(run):
    ana = deputado(run)
    jose = senador(run)
    outra = deputado(run, camara_id=2)
    p1 = _pessoa(tse_candidate_id=1)
    p2 = _pessoa(tse_candidate_id=2, cycle_year=2022)

    _ligacao(p1, deputy=ana)
    with pytest.raises(IntegrityError), transaction.atomic():
        _ligacao(p1, deputy=ana)
    _ligacao(p1, senator=jose)
    with pytest.raises(IntegrityError), transaction.atomic():
        _ligacao(p1, senator=jose)

    assert _ligacao(p2, deputy=ana).person == p2
    assert _ligacao(p1, deputy=outra).person == p1


@pytest.mark.parametrize("estado", ["confirmed", "refused", "revoked"])
def test_ligacao_decidida_exige_decidido_por_e_decidido_em(run, estado):
    ana = deputado(run)
    pessoa = _pessoa()
    usuario = _usuario()

    for extra in (
        {},
        {"decided_by": usuario},
        {"decided_at": timezone.now()},
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            _ligacao(pessoa, deputy=ana, state=estado, **extra)

    link = _ligacao(
        _pessoa(tse_candidate_id=2),
        deputy=ana,
        state=estado,
        decided_by=usuario,
        decided_at=timezone.now(),
    )
    assert (link.state, link.decided_by, link.decided_at) == (estado, usuario, link.decided_at)


def test_ligacao_proposta_nao_pode_ter_decisao(run):
    ana = deputado(run)
    pessoa = _pessoa()
    usuario = _usuario()

    for extra in (
        {"decided_by": usuario},
        {"decided_at": timezone.now()},
        {"decided_by": usuario, "decided_at": timezone.now()},
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            _ligacao(pessoa, deputy=ana, **extra)

    assert _ligacao(pessoa, deputy=ana).decided_by_id is None


def test_apagar_pessoa_apaga_as_ligacoes_e_preserva_as_origens(run):
    from apps.legislature.models import Deputy, ParliamentarianPersonLink

    ana = deputado(run)
    pessoa = _pessoa()
    link = _ligacao(pessoa, deputy=ana)

    pessoa.delete()

    assert not ParliamentarianPersonLink.objects.filter(pk=link.pk).exists()
    assert Deputy.objects.filter(pk=ana.pk).exists()


def test_apagar_deputado_ou_senador_com_ligacao_e_protegido(run):
    from apps.legislature.models import ParliamentarianPersonLink

    ana = deputado(run)
    jose = senador(run)
    pessoa = _pessoa()
    deputado_link = _ligacao(pessoa, deputy=ana)
    senador_link = _ligacao(pessoa, senator=jose)

    with pytest.raises(ProtectedError):
        ana.delete()
    with pytest.raises(ProtectedError):
        jose.delete()

    assert set(ParliamentarianPersonLink.objects.values_list("pk", flat=True)) == {
        deputado_link.pk,
        senador_link.pk,
    }
    assert deputado_link.state == "proposed"
    assert senador_link.state == "proposed"
