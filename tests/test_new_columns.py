"""Aviso de coluna nova na fonte (ADR 0048). Dados sintéticos, sem rede.

A coleta ignora o que não está na allowlist. A linha de base são as colunas ignoradas da última
carga anterior com linhas (sem nenhuma, as da primeira lida); depois, cada coluna ignorada nunca
vista fica pendente até o webhook entregar o aviso, o dono dar ciência no admin ou ela entrar na
allowlist.
"""

import hashlib
import io
import time
import zipfile
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import connection
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.sources import alerts, webhook
from apps.sources.http_client import DownloadResult
from apps.sources.ingestion import ingest
from apps.sources.management.commands.collect_due import Command
from apps.sources.models import Dataset, IngestionRun, Source
from apps.sources.webhook import WebhookError

pytestmark = pytest.mark.django_db

NOW = datetime(2026, 11, 14, 12, 0, tzinfo=UTC)
BASE = ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]
ACAO = "mark_new_columns_seen"


def _zip(extras, linhas=("1;ANA",)):
    cabecalho = ";".join([*BASE, *extras])
    corpo = "".join(f"{linha}{';x' * len(extras)}\n" for linha in linhas)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        # `ZipInfo` tem data fixa (1980); o nome em texto gravaria a hora atual e mudaria o hash.
        zf.writestr(zipfile.ZipInfo("cand_AC.csv"), f"{cabecalho}\n{corpo}")
    return buffer.getvalue()


class Cliente:
    def __init__(self, dados):
        self.dados = dados

    def download(self, url, destination, *, max_bytes=None):
        Path(destination).write_bytes(self.dados)
        return DownloadResult(
            path=Path(destination),
            sha256=hashlib.sha256(self.dados).hexdigest(),
            size_bytes=len(self.dados),
            etag="",
            last_modified="",
        )


class Sender:
    def __init__(self, falha=False, durante=None):
        self.textos = []
        self.falha = falha
        self.durante = durante

    def __call__(self, texto):
        self.textos.append(texto)
        if self.durante:
            self.durante()
        if self.falha:
            raise WebhookError("Falha de rede.")


@pytest.fixture
def fonte():
    return Source.objects.create(
        slug="fonte",
        name="Fonte de teste",
        institution="Instituição",
        official_url="https://example.org",
        access_type=Source.AccessType.DOWNLOAD,
        status=Source.Status.INTEGRATING,
    )


def _conjunto(fonte, slug="cand", **extra):
    campos = {
        "source": fonte,
        "slug": slug,
        "name": f"Conjunto {slug}",
        "url": f"https://example.org/{slug}.zip",
        "format": Dataset.Format.ZIP_CSV,
        "enabled": True,
        "allowed_columns": BASE,
        "license_basis": Dataset.LicenseBasis.OWNER_DECISION,
        "license_justification": "Decisão do dono de teste.",
        "schedule_interval_hours": 24,
        **extra,
    }
    return Dataset.objects.create(**campos)


def _sucesso(conjunto, ha_horas=1):
    fim = NOW - timedelta(hours=ha_horas)
    IngestionRun.objects.create(
        dataset=conjunto,
        source_url=conjunto.url,
        state=IngestionRun.State.SUCCEEDED,
        sha256_original="a" * 64,
        started_at=fim - timedelta(minutes=1),
        finished_at=fim,
    )
    return conjunto


def _carregar(conjunto, extras, **zip_extra):
    run = ingest(conjunto, Cliente(_zip(extras, **zip_extra)))
    conjunto.refresh_from_db()
    return run


def _campos(conjunto):
    conjunto.refresh_from_db()
    return conjunto.seen_dropped_columns, conjunto.new_dropped_columns


# --- Registro na carga ----------------------------------------------------------------------------


def test_a_primeira_carga_e_a_linha_de_base_e_nao_deixa_pendencia(fonte):
    conjunto = _conjunto(fonte)

    run = _carregar(conjunto, ["extra"])

    assert run.state == IngestionRun.State.SUCCEEDED
    assert _campos(conjunto) == (["extra"], [])


def test_coluna_que_aparece_depois_fica_pendente(fonte):
    conjunto = _conjunto(fonte)
    _carregar(conjunto, ["extra"])

    _carregar(conjunto, ["extra", "apelido"])

    assert _campos(conjunto) == (["extra"], ["apelido"])


def test_pendencia_nao_repete_e_coluna_vista_que_some_e_volta_nao_e_nova(fonte):
    conjunto = _conjunto(fonte)
    _carregar(conjunto, ["extra"])
    _carregar(conjunto, ["apelido"])
    assert _campos(conjunto) == (["extra"], ["apelido"])

    _carregar(conjunto, ["extra", "apelido", "corRaca"])

    assert _campos(conjunto) == (["extra"], ["apelido", "corRaca"])


def test_carga_pulada_por_arquivo_igual_nao_mexe_nos_campos(fonte, monkeypatch):
    conjunto = _conjunto(fonte)
    _carregar(conjunto, ["extra"])
    assert _campos(conjunto) == (["extra"], [])
    # Como um conjunto que já tinha carga antes da migração: nada registrado.
    Dataset.objects.filter(pk=conjunto.pk).update(seen_dropped_columns=None)
    # Relógio adiantado de propósito: se `_zip` voltar a gravar a hora, o hash muda e nada é pulado.
    relogio = time.time
    monkeypatch.setattr(time, "time", lambda: relogio() + 10)

    pulada = _carregar(conjunto, ["extra"])

    assert (pulada.state, pulada.rows_read) == (IngestionRun.State.SUCCEEDED, 0)
    assert _campos(conjunto) == (None, [])
    # A base vem da última carga que leu linhas (a primeira), não da pulada: `apelido` é nova.
    _carregar(conjunto, ["extra", "apelido"])
    assert _campos(conjunto) == (["extra"], ["apelido"])


def test_arquivo_so_com_cabecalho_falha_e_nao_vira_linha_de_base(fonte):
    conjunto = _conjunto(fonte)

    vazia = _carregar(conjunto, [], linhas=())

    assert (vazia.state, vazia.error_code, vazia.error_detail) == (
        IngestionRun.State.FAILED,
        IngestionRun.ErrorCode.SCHEMA,
        "a carga não tem linhas de dados.",
    )
    assert (vazia.rows_read, vazia.rows_loaded) == (0, 0)
    assert _campos(conjunto) == (None, [])
    _carregar(conjunto, ["extra"])
    assert _campos(conjunto) == (["extra"], [])


def test_pendente_que_some_da_carga_seguinte_continua_pendente(fonte):
    conjunto = _conjunto(fonte)
    _carregar(conjunto, ["extra"])
    _carregar(conjunto, ["extra", "apelido"])

    _carregar(conjunto, ["extra"], linhas=("2;BIA",))

    assert _campos(conjunto) == (["extra"], ["apelido"])


def test_pendente_que_entrou_na_allowlist_deixa_de_ser_pendente(fonte):
    conjunto = _conjunto(fonte)
    _carregar(conjunto, ["extra"])
    _carregar(conjunto, ["extra", "apelido"])
    assert _campos(conjunto) == (["extra"], ["apelido"])
    conjunto.allowed_columns = [*BASE, "apelido"]
    conjunto.save(update_fields=["allowed_columns"])

    run = _carregar(conjunto, ["extra", "apelido"])

    assert run.rows_loaded == 1
    assert _campos(conjunto) == (["extra"], [])


def test_nome_acima_de_100_caracteres_nao_volta_a_ser_novo(fonte):
    longo = "z" * 101
    conjunto = _conjunto(fonte)
    _carregar(conjunto, ["extra"])
    _carregar(conjunto, ["extra", longo])
    assert _campos(conjunto) == (["extra"], ["z" * 100])
    conjunto.mark_columns_seen(["z" * 100])

    _carregar(conjunto, ["extra", longo], linhas=("2;BIA",))

    assert _campos(conjunto) == (["extra", "z" * 100], [])


def test_acao_antes_da_primeira_carga_nao_cria_linha_de_base(admin_client, fonte):
    conjunto = _conjunto(fonte)

    resposta = admin_client.post(
        reverse("admin:sources_dataset_changelist"),
        {"action": ACAO, "_selected_action": [conjunto.pk]},
    )

    assert resposta.status_code == 302
    assert _campos(conjunto) == (None, [])
    _carregar(conjunto, ["extra"])
    assert _campos(conjunto) == (["extra"], [])


def test_carga_que_falha_nao_mexe_nos_campos(fonte):
    conjunto = _conjunto(fonte)
    _carregar(conjunto, ["extra"])
    assert _campos(conjunto) == (["extra"], [])

    falhou = _carregar(conjunto, ["extra", "apelido"], linhas=("1;ANA", "2;BIA;sobra;sobra"))

    assert falhou.error_code == IngestionRun.ErrorCode.MALFORMED_ROW
    assert _campos(conjunto) == (["extra"], [])


# --- Aviso ----------------------------------------------------------------------------------------


def _pendente(fonte, nomes, slug="cand", ha_horas=1):
    conjunto = _sucesso(_conjunto(fonte, slug), ha_horas)
    Dataset.objects.filter(pk=conjunto.pk).update(
        seen_dropped_columns=["velha"], new_dropped_columns=nomes
    )
    return conjunto


def test_aviso_leva_o_texto_exato_move_para_vistas_e_nao_repete(fonte):
    conjunto = _pendente(fonte, ["corRaca", "apelido"])
    sender = Sender()

    resultado = alerts.send_pending(NOW, sender)

    assert sender.textos == [
        "NOTA fonte/cand: a fonte trouxe colunas que a coleta ignora: apelido, corRaca"
    ]
    assert (resultado.sent, resultado.failed) == (1, False)
    conjunto.refresh_from_db()
    assert sorted(conjunto.seen_dropped_columns) == ["apelido", "corRaca", "velha"]
    assert conjunto.new_dropped_columns == []
    assert (conjunto.last_alert_situation, conjunto.last_alert_at) == ("", None)
    alerts.send_pending(NOW + timedelta(minutes=1), sender)
    assert len(sender.textos) == 1


def test_envio_recusado_mantem_a_pendencia(fonte):
    conjunto = _pendente(fonte, ["apelido"])
    sender = Sender(falha=True)

    resultado = alerts.send_pending(NOW, sender)

    assert len(sender.textos) == 1
    assert (resultado.sent, resultado.failed, resultado.notes_failed) == (0, False, True)
    assert _campos(conjunto) == (["velha"], ["apelido"])


def test_coluna_que_entra_durante_o_envio_continua_pendente(fonte):
    conjunto = _pendente(fonte, ["apelido"])

    def chega_outra():
        Dataset.objects.filter(pk=conjunto.pk).update(new_dropped_columns=["apelido", "tardia"])

    alerts.send_pending(NOW, Sender(durante=chega_outra))

    seen, new = _campos(conjunto)
    assert (sorted(seen), new) == (["apelido", "velha"], ["tardia"])


@pytest.mark.parametrize(("total", "sufixo"), [(10, ""), (11, " e mais 1"), (25, " e mais 15")])
def test_a_mensagem_lista_no_maximo_dez_nomes(fonte, total, sufixo):
    nomes = [f"c{i:02}" for i in range(1, total + 1)]
    conjunto = _pendente(fonte, list(reversed(nomes)))
    sender = Sender()

    alerts.send_pending(NOW, sender)

    listados = ", ".join(nomes[:10])
    assert sender.textos == [
        f"NOTA fonte/cand: a fonte trouxe colunas que a coleta ignora: {listados}{sufixo}"
    ]
    seen, new = _campos(conjunto)
    assert (sorted(seen), new) == ([*nomes[:10], "velha"], nomes[10:])


def test_os_nomes_cortados_saem_nas_voltas_seguintes(fonte):
    nomes = [f"c{i:02}" for i in range(1, 26)]
    conjunto = _pendente(fonte, nomes)
    sender = Sender()

    for minuto in range(4):
        alerts.send_pending(NOW + timedelta(minutes=minuto), sender)

    prefixo = "NOTA fonte/cand: a fonte trouxe colunas que a coleta ignora: "
    assert sender.textos == [
        prefixo + ", ".join(nomes[:10]) + " e mais 15",
        prefixo + ", ".join(nomes[10:20]) + " e mais 5",
        prefixo + ", ".join(nomes[20:]),
    ]
    assert _campos(conjunto)[1] == []


def test_nome_vindo_da_fonte_sai_filtrado_e_vazio_vira_interrogacao(fonte):
    conjunto = _pendente(fonte, ["a@b\n/x", ""])
    sender = Sender()

    alerts.send_pending(NOW, sender)

    assert sender.textos == [
        "NOTA fonte/cand: a fonte trouxe colunas que a coleta ignora: ?, a?b??x"
    ]
    assert sorted(_campos(conjunto)[0]) == ["", "a@b\n/x", "velha"]


def test_nota_vai_em_mensagem_separada_depois_do_alerta(fonte):
    conjunto = _pendente(fonte, ["apelido"], ha_horas=100)
    sender = Sender()

    resultado = alerts.send_pending(NOW, sender)

    assert len(sender.textos) == 2
    assert sender.textos[0].startswith("ALERTA fonte/cand: ")
    assert "NOTA" not in sender.textos[0]
    assert sender.textos[1] == (
        "NOTA fonte/cand: a fonte trouxe colunas que a coleta ignora: apelido"
    )
    assert (resultado.sent, resultado.failed) == (2, False)
    conjunto.refresh_from_db()
    assert (conjunto.last_alert_situation, conjunto.new_dropped_columns) == ("late", [])


def test_nota_recusada_nao_segura_o_alerta(fonte):
    conjunto = _pendente(fonte, ["apelido"], ha_horas=100)

    class RecusaNota(Sender):
        def __call__(self, texto):
            self.textos.append(texto)
            if "NOTA" in texto:
                raise WebhookError("Mensagem grande demais.")

    sender = RecusaNota()

    resultado = alerts.send_pending(NOW, sender)

    assert (resultado.sent, resultado.failed, resultado.notes_failed) == (1, False, True)
    conjunto.refresh_from_db()
    assert (conjunto.last_alert_situation, conjunto.last_alert_at) == ("late", NOW)
    assert conjunto.new_dropped_columns == ["apelido"]


def test_alerta_recusado_nao_segura_a_nota(fonte):
    conjunto = _pendente(fonte, ["apelido"], ha_horas=100)

    class RecusaAlerta(Sender):
        def __call__(self, texto):
            self.textos.append(texto)
            if texto.startswith("ALERTA"):
                raise WebhookError("Falha de rede.")

    resultado = alerts.send_pending(NOW, RecusaAlerta())

    assert (resultado.sent, resultado.failed, resultado.notes_failed) == (1, True, False)
    conjunto.refresh_from_db()
    assert (conjunto.last_alert_situation, conjunto.new_dropped_columns) == ("", [])


@pytest.mark.parametrize(
    ("recusado", "linhas"),
    [
        (
            "NOTA",
            [
                "alerta: o webhook não aceitou a nota de coluna nova; tenta na próxima volta",
                "alerta: 1 aviso(s) enviado(s)",
            ],
        ),
        (
            "ALERTA",
            [
                "alerta: o webhook não aceitou o aviso; tenta na próxima volta",
                "alerta: 1 aviso(s) enviado(s)",
            ],
        ),
    ],
)
def test_o_log_do_agendador_diz_qual_envio_falhou(fonte, settings, monkeypatch, recusado, linhas):
    # Atrasado em relação ao relógio de verdade, que é o que o comando usa.
    _pendente(fonte, ["apelido"], ha_horas=100)
    settings.ALERT_WEBHOOK_URL = "https://example.org/aviso"
    settings.BACKUP_HEARTBEAT_PATH = ""

    def post_text(url, texto):
        if texto.startswith(recusado):
            raise WebhookError("Falha de rede.")

    monkeypatch.setattr(webhook, "post_text", post_text)
    saida = StringIO()

    Command(stdout=saida)._send_alerts()

    assert saida.getvalue().splitlines() == linhas


def test_a_base_do_historico_e_a_ultima_carga_boa_deste_conjunto(fonte):
    conjunto = _conjunto(fonte)

    def execucao(dono, colunas, ha_horas, estado=IngestionRun.State.SUCCEEDED):
        falha = estado == IngestionRun.State.FAILED
        IngestionRun.objects.create(
            dataset=dono,
            source_url=dono.url,
            state=estado,
            error_code=IngestionRun.ErrorCode.MALFORMED_ROW if falha else "",
            sha256_original="b" * 64,
            rows_read=1,
            dropped_columns=colunas,
            started_at=NOW - timedelta(hours=ha_horas),
            finished_at=NOW - timedelta(hours=ha_horas),
        )

    execucao(conjunto, ["antiga"], 30)
    execucao(conjunto, ["extra"], 20)
    execucao(conjunto, ["extra", "apelido"], 10, IngestionRun.State.FAILED)
    execucao(_conjunto(fonte, "outro"), ["alheia"], 5)

    _carregar(conjunto, ["extra", "apelido"])

    assert _campos(conjunto) == (["extra"], ["apelido"])


def test_a_carga_trava_o_conjunto_antes_de_apagar_o_bruto(fonte):
    # A normalização de identidade trava o conjunto e depois apaga o bruto: ordem inversa na
    # carga daria deadlock.
    conjunto = _conjunto(fonte)
    _carregar(conjunto, ["extra"])

    with CaptureQueriesContext(connection) as consultas:
        ingest(conjunto, Cliente(_zip(["extra"], linhas=("2;BIA",))), keep_loads=1)

    sqls = [consulta["sql"] for consulta in consultas.captured_queries]
    trava = [i for i, s in enumerate(sqls) if "sources_dataset" in s and "FOR NO KEY UPDATE" in s]
    apaga = [i for i, s in enumerate(sqls) if s.startswith('DELETE FROM "sources_rawrecord"')]
    assert trava and apaga
    assert trava[0] < apaga[0]


def test_dois_conjuntos_com_coluna_nova_saem_juntos_e_os_dois_sao_marcados(fonte):
    um = _pendente(fonte, ["apelido"], slug="um")
    dois = _pendente(fonte, ["corRaca"], slug="dois")
    sender = Sender()

    resultado = alerts.send_pending(NOW, sender)

    assert len(sender.textos) == 1
    assert sorted(sender.textos[0].splitlines()) == [
        "NOTA fonte/dois: a fonte trouxe colunas que a coleta ignora: corRaca",
        "NOTA fonte/um: a fonte trouxe colunas que a coleta ignora: apelido",
    ]
    assert resultado.sent == 2
    assert (_campos(um)[1], _campos(dois)[1]) == ([], [])


# --- Admin ----------------------------------------------------------------------------------------


def test_admin_mostra_as_colunas_novas_e_a_acao_as_marca_como_vistas(admin_client, fonte):
    conjunto = _pendente(fonte, ["apelido", "corRaca"])
    lista = reverse("admin:sources_dataset_changelist")

    antes = admin_client.get(lista).content.decode()

    assert "Colunas novas na fonte" in antes or "colunas novas na fonte" in antes
    assert "apelido, corRaca" in antes
    assert "Marcar colunas novas como vistas" in antes

    resposta = admin_client.post(lista, {"action": ACAO, "_selected_action": [conjunto.pk]})

    assert resposta.status_code == 302
    seen, new = _campos(conjunto)
    assert (sorted(seen), new) == (["apelido", "corRaca", "velha"], [])
    assert "apelido, corRaca" not in admin_client.get(lista).content.decode()


def test_a_acao_marca_so_os_conjuntos_selecionados(admin_client, fonte):
    escolhido = _pendente(fonte, ["apelido"], slug="um")
    outro = _pendente(fonte, ["corRaca"], slug="dois")

    admin_client.post(
        reverse("admin:sources_dataset_changelist"),
        {"action": ACAO, "_selected_action": [escolhido.pk]},
    )

    assert _campos(escolhido)[1] == []
    assert _campos(outro) == (["velha"], ["corRaca"])


def test_admin_mostra_interrogacao_para_coluna_de_nome_vazio(fonte):
    conjunto = _pendente(fonte, [""])

    conjunto.refresh_from_db()
    assert conjunto.new_dropped_columns == [""]
    assert admin.site._registry[Dataset].new_columns(conjunto) == "?"


def test_quem_so_pode_ver_nao_tem_a_acao(fonte):
    def acoes(usuario):
        request = RequestFactory().get("/")
        request.user = usuario
        return admin.site._registry[Dataset].get_actions(request)

    dono = get_user_model().objects.create_superuser("dono")
    leitor = get_user_model().objects.create_user("leitor", is_staff=True)
    leitor.user_permissions.add(
        Permission.objects.get(content_type__app_label="sources", codename="view_dataset")
    )

    assert ACAO in acoes(dono)
    assert ACAO not in acoes(get_user_model().objects.get(pk=leitor.pk))


def test_os_campos_de_coluna_nova_sao_so_leitura_no_admin():
    somente_leitura = admin.site._registry[Dataset].readonly_fields

    assert "seen_dropped_columns" in somente_leitura
    assert "new_dropped_columns" in somente_leitura
