"""Revisão humana das ligações parlamentar × pessoa no admin (ADR 0047, fatia 2).

O admin é a única superfície da ligação (OTP, ADR 0019): a lista mostra o parlamentar, a pessoa
e a evidência (nome civil normalizado, data de nascimento e UF dos dois lados), permite filtrar
por estado e traz as três ações de decisão. Adicionar, apagar e editar campo pela página de
detalhe são negados/ignorados; todas as transições gravam `decided_by` e `decided_at`, e uma
transição inválida (ex.: confirmar uma recusada) não muda nada e aparece como ignorada na
mensagem. Dados sintéticos.
"""

import re
from datetime import date, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import formats, timezone

pytestmark = pytest.mark.django_db

LISTA = "/admin/legislature/parliamentarianpersonlink/"
ADICIONAR = f"{LISTA}add/"
HASH = "a" * 64


@pytest.fixture
def run():
    from apps.sources.models import Dataset, IngestionRun, Source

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
        "civil_name": "Nome Civil da Ana",
        "birth_date": date(1980, 3, 4),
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
        "civil_name": "Nome Civil da Ana",
        "birth_date": date(1980, 3, 4),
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
        "civil_name": "Nome Civil da Ana",
        "birth_date": date(1980, 3, 4),
        "birth_state": "SP",
        **mudancas,
    }
    return Person.objects.create(**campos)


def ligar(pessoa, **campos):
    from apps.legislature.models import ParliamentarianPersonLink

    base = {
        "person": pessoa,
        "matched_name": "NOME CIVIL DA ANA",
        "matched_birth_date": date(1980, 3, 4),
        "parliamentarian_birth_state": "SP",
        "person_birth_state": "SP",
    }
    return ParliamentarianPersonLink.objects.create(**{**base, **campos})


def _html(admin_client, caminho=LISTA, **consulta):
    resposta = admin_client.get(caminho, consulta)
    assert resposta.status_code == 200, f"controle: {caminho} precisa abrir"
    return resposta.content.decode()


def _acao(admin_client, acao, pks):
    return admin_client.post(
        LISTA,
        {
            "action": acao,
            "_selected_action": [str(pk) for pk in pks],
            "index": "0",
            "select_across": "0",
        },
        follow=True,
    )


def _usuario_admin():
    return get_user_model().objects.get(username="admin-de-teste")


def _celulas(html, campo):
    """Texto de cada célula da coluna `campo` da tabela da lista (o link da 1ª coluna incluído)."""
    return re.findall(rf'<t[dh] class="field-{campo}(?: [^"]*)?">(?:<a [^>]*>)?([^<]*)<', html)


def test_lista_mostra_os_dois_lados_e_a_evidencia(admin_client, run):
    ana = deputado(run, name="Ana da Câmara")
    candidato = pessoa(public_name="Ana da Urna")
    ligar(
        candidato,
        deputy=ana,
        matched_name="NOME CIVIL DA ANA",
        matched_birth_date=date(1980, 3, 4),
        parliamentarian_birth_state="MG",
        person_birth_state="RJ",
    )

    html = _html(admin_client)

    assert _celulas(html, "parliamentarian_display") == [
        "Deputado: Ana da Câmara (legislatura 57, id 1)"
    ]
    assert _celulas(html, "person_display") == ["Ana da Urna (ciclo 2026, SQ 1000000001)"]
    assert _celulas(html, "matched_name") == ["NOME CIVIL DA ANA"]
    assert _celulas(html, "matched_birth_date") == [formats.localize(date(1980, 3, 4))]
    assert _celulas(html, "parliamentarian_birth_state") == ["MG"]
    assert _celulas(html, "person_birth_state") == ["RJ"]
    assert _celulas(html, "uf_check_display") == ["diferente"]
    assert _celulas(html, "state") == ["Proposta"]
    assert "Nome Civil da Ana" not in html


def test_detalhe_abre_e_mostra_a_evidencia(admin_client, run):
    ana = deputado(run)
    candidato = pessoa()
    link = ligar(candidato, deputy=ana, matched_name="NOME CIVIL DA ANA")

    html = _html(admin_client, f"{LISTA}{link.pk}/change/")

    for texto in (
        "Ana da Câmara",
        "Ana da Urna",
        "NOME CIVIL DA ANA",
        formats.localize(date(1980, 3, 4)),
        "SP",
    ):
        assert texto in html, texto
    assert "Nome Civil da Ana" not in html


@pytest.mark.parametrize(
    ("uf_parlamentar", "uf_pessoa", "esperado"),
    [("SP", "SP", "igual"), ("SP", "RJ", "diferente"), ("", "SP", "ausente")],
    ids=["igual", "diferente", "ausente"],
)
def test_lista_mostra_a_conferencia_da_uf(admin_client, run, uf_parlamentar, uf_pessoa, esperado):
    ligar(
        pessoa(),
        deputy=deputado(run, birth_state=uf_parlamentar),
        parliamentarian_birth_state=uf_parlamentar,
        person_birth_state=uf_pessoa,
    )

    html = _html(admin_client)

    assert _celulas(html, "uf_check_display") == [esperado]


def test_adicionar_e_negado(admin_client, run):
    from apps.legislature.models import ParliamentarianPersonLink

    assert admin_client.get(ADICIONAR).status_code == 403
    resposta = admin_client.post(ADICIONAR, {"state": "confirmed"})

    assert resposta.status_code == 403
    assert ParliamentarianPersonLink.objects.count() == 0


def test_apagar_e_negado_pela_pagina_e_pela_acao(admin_client, run):
    from apps.legislature.models import ParliamentarianPersonLink

    link = ligar(pessoa(), deputy=deputado(run))

    assert admin_client.get(f"{LISTA}{link.pk}/delete/").status_code == 403
    assert admin_client.post(f"{LISTA}{link.pk}/delete/", {"post": "yes"}).status_code == 403
    assert "delete_selected" not in _html(admin_client)
    admin_client.post(
        LISTA,
        {"action": "delete_selected", "_selected_action": [str(link.pk)], "post": "yes"},
    )
    assert ParliamentarianPersonLink.objects.filter(pk=link.pk).exists()


def test_post_de_alteracao_nao_muda_campos(admin_client, run):
    link = ligar(pessoa(), deputy=deputado(run))
    antes = (
        link.state,
        link.matched_name,
        link.matched_birth_date,
        link.parliamentarian_birth_state,
        link.person_birth_state,
        link.decided_by_id,
        link.decided_at,
    )

    resposta = admin_client.post(
        f"{LISTA}{link.pk}/change/",
        {
            "state": "confirmed",
            "matched_name": "OUTRO NOME",
            "matched_birth_date": "2000-01-01",
            "parliamentarian_birth_state": "RJ",
            "person_birth_state": "MG",
            "_save": "Salvar",
        },
    )

    assert resposta.status_code in (200, 302)
    link.refresh_from_db()
    assert (
        link.state,
        link.matched_name,
        link.matched_birth_date,
        link.parliamentarian_birth_state,
        link.person_birth_state,
        link.decided_by_id,
        link.decided_at,
    ) == antes


def test_confirmar_grava_estado_decidido_por_e_decidido_em(admin_client, run):
    from django.contrib.admin.models import CHANGE, LogEntry

    link = ligar(pessoa(), deputy=deputado(run))
    usuario = _usuario_admin()
    antes = timezone.now()

    resposta = _acao(admin_client, "confirm_selected", [link.pk])

    assert resposta.status_code == 200
    link.refresh_from_db()
    assert link.state == "confirmed"
    assert link.decided_by == usuario
    assert antes <= link.decided_at <= timezone.now()
    assert "1 confirmadas, 0 ignoradas pelo estado." in resposta.content.decode()
    [registro] = LogEntry.objects.filter(
        user=usuario,
        content_type__model="parliamentarianpersonlink",
        object_id=str(link.pk),
        action_flag=CHANGE,
    )
    assert registro.change_message == "Revisão: estado alterado para Confirmada."


def test_recusar_grava_estado_decidido_por_e_decidido_em(admin_client, run):
    from django.contrib.admin.models import CHANGE, LogEntry

    link = ligar(pessoa(), deputy=deputado(run))
    usuario = _usuario_admin()
    antes = timezone.now()

    resposta = _acao(admin_client, "refuse_selected", [link.pk])

    assert resposta.status_code == 200
    link.refresh_from_db()
    assert link.state == "refused"
    assert link.decided_by == usuario
    assert antes <= link.decided_at <= timezone.now()
    assert "1 recusadas, 0 ignoradas pelo estado." in resposta.content.decode()
    [registro] = LogEntry.objects.filter(
        user=usuario,
        content_type__model="parliamentarianpersonlink",
        object_id=str(link.pk),
        action_flag=CHANGE,
    )
    assert registro.change_message == "Revisão: estado alterado para Recusada."


def test_desfazer_confirmada_grava_estado_e_nova_decisao(admin_client, run):
    from django.contrib.admin.models import CHANGE, LogEntry

    anterior = get_user_model().objects.create_user("operador-anterior")
    usuario = _usuario_admin()
    decido_antes = timezone.now() - timedelta(days=1)
    link = ligar(
        pessoa(),
        deputy=deputado(run),
        state="confirmed",
        decided_by=anterior,
        decided_at=decido_antes,
    )
    antes = timezone.now()

    resposta = _acao(admin_client, "revoke_selected", [link.pk])

    assert resposta.status_code == 200
    link.refresh_from_db()
    assert link.state == "revoked"
    assert link.decided_by == usuario
    assert antes <= link.decided_at <= timezone.now()
    assert "1 desfeitas, 0 ignoradas pelo estado." in resposta.content.decode()
    [registro] = LogEntry.objects.filter(
        user=usuario,
        content_type__model="parliamentarianpersonlink",
        object_id=str(link.pk),
        action_flag=CHANGE,
    )
    assert registro.change_message == "Revisão: estado alterado para Desfeita."


@pytest.mark.parametrize(
    ("estado_inicial", "acao", "mensagem"),
    [
        ("refused", "confirm_selected", "0 confirmadas, 1 ignoradas pelo estado."),
        ("confirmed", "confirm_selected", "0 confirmadas, 1 ignoradas pelo estado."),
        ("confirmed", "refuse_selected", "0 recusadas, 1 ignoradas pelo estado."),
        ("proposed", "revoke_selected", "0 desfeitas, 1 ignoradas pelo estado."),
        ("refused", "revoke_selected", "0 desfeitas, 1 ignoradas pelo estado."),
        ("refused", "refuse_selected", "0 recusadas, 1 ignoradas pelo estado."),
        ("revoked", "confirm_selected", "0 confirmadas, 1 ignoradas pelo estado."),
        ("revoked", "refuse_selected", "0 recusadas, 1 ignoradas pelo estado."),
        ("revoked", "revoke_selected", "0 desfeitas, 1 ignoradas pelo estado."),
    ],
    ids=[
        "confirmar_recusada",
        "confirmar_confirmada",
        "recusar_confirmada",
        "desfazer_proposta",
        "desfazer_recusada",
        "recusar_recusada",
        "confirmar_desfeita",
        "recusar_desfeita",
        "desfazer_desfeita",
    ],
)
def test_transicao_invalida_nao_muda_estado(admin_client, run, estado_inicial, acao, mensagem):
    usuario = _usuario_admin()
    campos = {}
    if estado_inicial != "proposed":
        campos = {
            "state": estado_inicial,
            "decided_by": usuario,
            "decided_at": timezone.now() - timedelta(days=1),
        }
    link = ligar(pessoa(), deputy=deputado(run), **campos)
    antes = (link.state, link.decided_by_id, link.decided_at)

    resposta = _acao(admin_client, acao, [link.pk])

    assert resposta.status_code == 200
    link.refresh_from_db()
    assert (link.state, link.decided_by_id, link.decided_at) == antes
    assert mensagem in resposta.content.decode()


def test_selecao_mista_aplica_so_as_elegiveis(admin_client, run):
    usuario = _usuario_admin()
    proposta = ligar(pessoa(), deputy=deputado(run))
    ja_confirmada = ligar(
        pessoa(tse_candidate_id=2, public_name="Beto da Urna"),
        senator=senador(run),
        state="confirmed",
        decided_by=usuario,
        decided_at=timezone.now() - timedelta(days=1),
    )
    decidido_em = ja_confirmada.decided_at

    resposta = _acao(admin_client, "confirm_selected", [proposta.pk, ja_confirmada.pk])

    assert resposta.status_code == 200
    proposta.refresh_from_db()
    ja_confirmada.refresh_from_db()
    assert (proposta.state, proposta.decided_by) == ("confirmed", usuario)
    assert (ja_confirmada.state, ja_confirmada.decided_at) == ("confirmed", decidido_em)
    assert "1 confirmadas, 1 ignoradas pelo estado." in resposta.content.decode()
    from django.contrib.admin.models import LogEntry

    assert LogEntry.objects.filter(object_id=str(proposta.pk)).count() == 1
    assert not LogEntry.objects.filter(object_id=str(ja_confirmada.pk)).exists()


def test_confirmar_em_lote_grava_um_log_por_ligacao(admin_client, run):
    from django.contrib.admin.models import CHANGE, LogEntry

    primeira = ligar(pessoa(tse_candidate_id=1), deputy=deputado(run, camara_id=1))
    segunda = ligar(
        pessoa(tse_candidate_id=2, public_name="Beto da Urna"),
        senator=senador(run),
    )

    resposta = _acao(admin_client, "confirm_selected", [primeira.pk, segunda.pk])

    assert resposta.status_code == 200
    registros = LogEntry.objects.filter(
        content_type__model="parliamentarianpersonlink", action_flag=CHANGE
    )
    assert set(registros.values_list("object_id", flat=True)) == {
        str(primeira.pk),
        str(segunda.pk),
    }
    assert registros.count() == 2


@pytest.mark.django_db(transaction=True)
def test_falha_no_log_entry_desfaz_a_decisao(admin_client, run, monkeypatch):
    from django.contrib.admin.models import LogEntry

    link = ligar(pessoa(), deputy=deputado(run))

    def falha(*args, **kwargs):
        raise RuntimeError("falha no histórico")

    monkeypatch.setattr(type(LogEntry.objects), "log_actions", falha)
    monkeypatch.setattr(admin_client, "raise_request_exception", False)

    resposta = admin_client.post(
        LISTA,
        {
            "action": "confirm_selected",
            "_selected_action": [str(link.pk)],
            "index": "0",
            "select_across": "0",
        },
    )

    assert resposta.status_code == 500
    link.refresh_from_db()
    assert (link.state, link.decided_by_id, link.decided_at) == ("proposed", None, None)


def test_lista_filtra_por_estado(admin_client, run):
    usuario = _usuario_admin()
    ligar(pessoa(tse_candidate_id=1), deputy=deputado(run, name="Ana Proposta"))
    ligar(
        pessoa(tse_candidate_id=2, public_name="Beto da Urna"),
        senator=senador(run, name="Beto Confirmado"),
        state="confirmed",
        decided_by=usuario,
        decided_at=timezone.now(),
    )

    resposta = admin_client.get(LISTA, {"state": "confirmed"})

    assert resposta.status_code == 200
    assert [spec.field_path for spec in resposta.context["cl"].filter_specs] == ["state"]
    html = resposta.content.decode()
    assert _celulas(html, "parliamentarian_display") == ["Senador: Beto Confirmado (código 5895)"]
    assert "Ana Proposta" not in html


def test_lista_busca_so_pelos_nomes_publicos(admin_client, run):
    ana = deputado(run, name="Ana Câmara Única")
    beto = senador(run, name="Beto Senado Único", civil_name="Outro Nome Civil")
    ligar(
        pessoa(tse_candidate_id=1, public_name="Ana Urna Única", civil_name="Nome Civil Sigiloso"),
        deputy=ana,
        matched_name="NOME CIVIL SIGILOSO",
    )
    ligar(
        pessoa(tse_candidate_id=2, public_name="Beto Urna Único", civil_name="Outro Nome Civil"),
        senator=beto,
        matched_name="OUTRO NOME CIVIL",
    )

    for termo in ("Ana Câmara Única", "Ana Urna Única"):
        assert "Ana Câmara Única" in _html(admin_client, q=termo)
    for termo in ("Beto Senado Único", "Beto Urna Único"):
        assert "Beto Senado Único" in _html(admin_client, q=termo)
    for termo in (
        "Nome Civil Sigiloso",
        "NOME CIVIL SIGILOSO",
        "Outro Nome Civil",
        "OUTRO NOME CIVIL",
        "Nome Civil da Ana",
    ):
        html = _html(admin_client, q=termo)
        assert "Ana Câmara Única" not in html, termo
        assert "Beto Senado Único" not in html, termo


def test_lista_do_admin_abre_com_busca_vazia(admin_client, run):
    """Controle de abertura da lista com `q` vazio (a rota existe e responde 200)."""
    resposta = admin_client.get(LISTA, {"q": ""})
    assert resposta.status_code == 200
    assert re.search(r"<table", resposta.content.decode())


def test_anonimo_nao_acessa_a_lista(client):
    resposta = client.get(LISTA)
    assert resposta.status_code == 302
    assert "/admin/login/" in resposta["Location"]
