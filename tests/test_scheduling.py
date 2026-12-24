"""Agendador da coleta (`collect_due`; ADR 0008 decisão 6, plano da Sessão 57).

O `ingest` é falso: nenhum teste faz rede. O que se prova é a decisão (quem está vencido, quando
é a próxima, o que acontece nas falhas) e não a coleta em si, que já tem os seus testes.
Relógio e sorteio entram por parâmetro (`now`, `rng`).
"""

import socket
from dataclasses import fields
from datetime import UTC, datetime, timedelta
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.utils.module_loading import import_string

from apps.sources.ingestion import IngestionError
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

pytestmark = pytest.mark.django_db

NOW = datetime(2026, 11, 11, 9, 17, 42, tzinfo=UTC)
HASH = "a" * 64


@pytest.fixture
def agendador():
    from apps.sources import scheduling

    return scheduling


class SorteioEmRodizio:
    """Sorteio determinístico: devolve as opções em rodízio, então 500 sorteios cobrem todas."""

    def __init__(self, inicio=0):
        self.posicao = inicio

    def choice(self, opcoes):
        escolhida = opcoes[self.posicao % len(opcoes)]
        self.posicao += 1
        return escolhida


class FakeIngest:
    """Imita `ingest()`: recusa fonte pausada como o portão real e cria a execução combinada."""

    def __init__(self):
        self.calls = []
        self.modos = {}
        self.ao_chamar = None
        self.linhas = None  # bruto que uma execução `ok` grava; None: arquivo igual, 0 linhas

    def __call__(self, dataset, client):
        self.calls.append((dataset.slug, client))
        dataset.source.refresh_from_db(fields=["status"])
        if dataset.source.status == Source.Status.PAUSED:
            raise ValueError("A fonte está pausada.")
        modo = self.modos.get(dataset.slug, "ok")
        if modo == "gate":
            raise ValueError("O conjunto não está habilitado.")
        if modo == "unexpected":
            raise IngestionError("falha inesperada")
        if self.ao_chamar is not None:
            gancho, self.ao_chamar = self.ao_chamar, None  # uso único: sem recursão
            gancho()
        if modo == "ok":
            linhas = self.linhas or []
            run = IngestionRun.objects.create(
                dataset=dataset,
                source_url=dataset.url,
                state=IngestionRun.State.SUCCEEDED,
                finished_at=NOW,
                sha256_original=HASH,
                rows_read=len(linhas),
                rows_loaded=len(linhas),
            )
            RawRecord.objects.bulk_create(
                [RawRecord(run=run, item_name="deputados.json", values=v) for v in linhas]
            )
            return run
        code = IngestionRun.ErrorCode.BLOCKED if modo == "blocked" else "download"
        if modo == "blocked":
            dataset.source.status = Source.Status.PAUSED
            dataset.source.save(update_fields=["status"])
        return IngestionRun.objects.create(
            dataset=dataset,
            source_url=dataset.url,
            state=IngestionRun.State.FAILED,
            error_code=code,
            finished_at=NOW,
        )


@pytest.fixture
def ingest(agendador, monkeypatch):
    falso = FakeIngest()
    monkeypatch.setattr(agendador, "ingest", falso)
    return falso


def make_source(slug="camara", status=Source.Status.ACTIVE):
    return Source.objects.create(
        slug=slug,
        name=slug.upper(),
        institution="Instituição",
        official_url="https://example.org",
        access_type=Source.AccessType.API,
        status=status,
    )


def make_dataset(
    fonte=None,
    slug="deputados",
    interval=24,
    earliest=0,
    next_at="vencido",
    enabled=True,
    formato=Dataset.Format.JSON,
):
    fonte = fonte or make_source()
    proximo = NOW - timedelta(minutes=1) if next_at == "vencido" else next_at
    return Dataset.objects.create(
        source=fonte,
        slug=slug,
        name=slug,
        url=f"https://example.org/{slug}",
        format=formato,
        allowed_columns=["id"],
        license_basis=Dataset.LicenseBasis.DECLARED,
        license_id="cc-by",
        enabled=enabled,
        schedule_interval_hours=interval,
        earliest_hour_utc=earliest,
        next_collection_at=proximo,
    )


def coletar(agendador, now=NOW, client=None):
    return agendador.collect_due(client or object(), now=now, rng=SorteioEmRodizio(7))


def minuto_permitido(momento):
    return 1 <= momento.minute <= 59 and momento.minute % 5 != 0


# --- Quem coleta e quando ---


def test_conjunto_vencido_e_dentro_da_janela_coleta_uma_vez_e_agenda_a_proxima(agendador, ingest):
    dataset = make_dataset()

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["deputados"]
    dataset.refresh_from_db()
    proxima = dataset.next_collection_at
    assert proxima.date() == (NOW + timedelta(hours=24)).date()
    assert proxima.hour == NOW.hour
    assert minuto_permitido(proxima)


def test_proxima_no_futuro_nao_coleta_e_nao_muda(agendador, ingest):
    futuro = NOW + timedelta(hours=1)
    dataset = make_dataset(next_at=futuro)

    coletar(agendador)

    assert ingest.calls == []
    dataset.refresh_from_db()
    assert dataset.next_collection_at == futuro


@pytest.mark.parametrize(
    "preparar",
    [
        lambda: make_dataset(interval=None),
        lambda: make_dataset(enabled=False),
        lambda: make_dataset(fonte=make_source(status=Source.Status.PAUSED)),
        lambda: make_dataset(fonte=make_source(status=Source.Status.MEASURED)),
    ],
    ids=["sem_intervalo", "desabilitado", "fonte_pausada", "fonte_sem_integracao"],
)
def test_conjunto_fora_do_agendamento_nao_coleta_nem_arma(agendador, ingest, preparar):
    dataset = preparar()
    dataset.next_collection_at = None
    dataset.save(update_fields=["next_collection_at"])

    coletar(agendador)

    assert ingest.calls == []
    dataset.refresh_from_db()
    assert dataset.next_collection_at is None


def test_conjunto_nunca_armado_e_armado_sem_coletar(agendador, ingest):
    dataset = make_dataset(next_at=None)

    coletar(agendador)

    assert ingest.calls == []
    dataset.refresh_from_db()
    assert NOW < dataset.next_collection_at <= NOW + timedelta(hours=2)
    assert minuto_permitido(dataset.next_collection_at)


def test_antes_da_janela_nao_coleta_mesmo_vencido(agendador, ingest):
    cedo = datetime(2026, 11, 11, 7, 30, tzinfo=UTC)
    vencido = cedo - timedelta(minutes=5)
    dataset = make_dataset(earliest=8, next_at=vencido)

    coletar(agendador, now=cedo)

    assert ingest.calls == []
    dataset.refresh_from_db()
    assert dataset.next_collection_at == vencido


def test_dentro_da_janela_coleta_no_mesmo_dia(agendador, ingest):
    na_janela = datetime(2026, 11, 11, 8, 41, tzinfo=UTC)
    make_dataset(earliest=8, next_at=na_janela - timedelta(minutes=5))

    coletar(agendador, now=na_janela)

    assert len(ingest.calls) == 1


# --- Processos do Senado esperam as votações (ADR 0036, decisão 2) ---


def senado_com_processos():
    """`senado/votacoes` (não vencido) e `senado/processos` (vencido, formato dos processos)."""
    fonte = make_source("senado")
    votacoes = make_dataset(
        fonte, slug="votacoes", earliest=8, next_at=NOW + timedelta(days=1), interval=24
    )
    processos = make_dataset(fonte, slug="processos", earliest=0)
    Dataset.objects.filter(pk=processos.pk).update(format=Dataset.Format.JSON_SENADO_PROCESS)
    processos.refresh_from_db()
    return votacoes, processos


def execucao(dataset, inicio, fim, falhou=False):
    campos = {"state": IngestionRun.State.SUCCEEDED, "sha256_original": HASH}
    if falhou:
        campos = {"state": IngestionRun.State.FAILED, "error_code": "download"}
    return IngestionRun.objects.create(
        dataset=dataset, source_url=dataset.url, started_at=inicio, finished_at=fim, **campos
    )


def horas(n):
    return NOW - timedelta(hours=n)


def test_processos_sem_nenhuma_carga_de_votacoes_esperam_sem_criar_execucao(agendador, ingest):
    _, processos = senado_com_processos()
    vencido = processos.next_collection_at

    coletar(agendador)

    assert ingest.calls == []
    assert IngestionRun.objects.count() == 0
    processos.refresh_from_db()
    assert processos.next_collection_at == vencido


def test_votacoes_que_so_falharam_nao_liberam_os_processos(agendador, ingest):
    votacoes, _ = senado_com_processos()
    execucao(votacoes, horas(2), horas(2), falhou=True)

    coletar(agendador)

    assert ingest.calls == []


def test_votacoes_bem_sucedidas_liberam_os_processos_que_nunca_coletaram(agendador, ingest):
    votacoes, _ = senado_com_processos()
    execucao(votacoes, horas(2), horas(1))

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["processos"]


def test_votacoes_mais_velhas_que_a_ultima_coleta_de_processos_nao_liberam_de_novo(
    agendador, ingest
):
    votacoes, processos = senado_com_processos()
    execucao(votacoes, horas(6), horas(5))
    execucao(processos, horas(4), horas(4))

    coletar(agendador)

    assert ingest.calls == []


def test_votacoes_mais_novas_que_a_ultima_coleta_de_processos_liberam(agendador, ingest):
    votacoes, processos = senado_com_processos()
    execucao(processos, horas(30), horas(30))
    execucao(votacoes, horas(3), horas(2))

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["processos"]


def test_execucao_de_processos_que_falhou_nao_trava_a_nova_tentativa(agendador, ingest):
    votacoes, processos = senado_com_processos()
    execucao(processos, horas(30), horas(30))
    execucao(votacoes, horas(3), horas(3))
    execucao(processos, horas(2), horas(2), falhou=True)

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["processos"]


def test_a_propria_carga_de_processos_nao_conta_como_votacao_nova(agendador, ingest):
    # Uma carga termina depois de começar: se `senado/processos` contasse, ficaria sempre liberado.
    _, processos = senado_com_processos()
    execucao(processos, horas(3), horas(2))

    coletar(agendador)

    assert ingest.calls == []


def test_votacoes_da_outra_casa_nao_liberam_os_processos_do_senado(agendador, ingest):
    _, _ = senado_com_processos()
    camara = make_dataset(make_source("camara"), slug="votacoes", next_at=NOW + timedelta(days=1))
    execucao(camara, horas(2), horas(1))

    coletar(agendador)

    assert ingest.calls == []


def test_na_mesma_passada_os_processos_esperam_e_coletam_na_seguinte(agendador, ingest):
    votacoes, processos = senado_com_processos()
    Dataset.objects.filter(pk=votacoes.pk).update(next_collection_at=NOW - timedelta(minutes=1))

    coletar(agendador)
    assert [slug for slug, _ in ingest.calls] == ["votacoes"]
    assert not IngestionRun.objects.filter(dataset=processos).exists()

    coletar(agendador, now=NOW + timedelta(minutes=1))
    assert [slug for slug, _ in ingest.calls] == ["votacoes", "processos"]
    assert not IngestionRun.objects.filter(
        dataset=processos, state=IngestionRun.State.FAILED
    ).exists()


# --- Informes do Senado esperam as votações (ADR 0037, decisão 10) ---


def senado_com_informes():
    """`senado/votacoes` (não vencido) e `senado/informes` (vencido, formato dos informes)."""
    fonte = make_source("senado")
    votacoes = make_dataset(
        fonte, slug="votacoes", earliest=8, next_at=NOW + timedelta(days=1), interval=24
    )
    informes = make_dataset(
        fonte, slug="informes", earliest=0, formato=Dataset.Format.JSON_SENADO_STEP
    )
    return votacoes, informes


def test_informes_sem_nenhuma_carga_de_votacoes_esperam_sem_criar_execucao(agendador, ingest):
    _, informes = senado_com_informes()
    vencido = informes.next_collection_at

    coletar(agendador)

    assert ingest.calls == []
    assert IngestionRun.objects.count() == 0
    informes.refresh_from_db()
    assert informes.next_collection_at == vencido


def test_votacoes_que_so_falharam_nao_liberam_os_informes(agendador, ingest):
    votacoes, _ = senado_com_informes()
    execucao(votacoes, horas(2), horas(2), falhou=True)

    coletar(agendador)

    assert ingest.calls == []


def test_votacoes_bem_sucedidas_liberam_os_informes_que_nunca_coletaram(agendador, ingest):
    votacoes, _ = senado_com_informes()
    execucao(votacoes, horas(2), horas(1))

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["informes"]


def test_votacoes_mais_velhas_que_a_ultima_coleta_de_informes_nao_liberam_de_novo(
    agendador, ingest
):
    votacoes, informes = senado_com_informes()
    execucao(votacoes, horas(6), horas(5))
    execucao(informes, horas(4), horas(4))

    coletar(agendador)

    assert ingest.calls == []


def test_votacoes_mais_novas_que_a_ultima_coleta_de_informes_liberam(agendador, ingest):
    votacoes, informes = senado_com_informes()
    execucao(informes, horas(30), horas(30))
    execucao(votacoes, horas(3), horas(2))

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["informes"]


def test_votacao_que_termina_entre_o_inicio_e_o_fim_da_ultima_carga_de_informes_libera(
    agendador, ingest
):
    # Mede-se a partir do INÍCIO da última carga de informes: ela leu as votações que existiam
    # quando começou, e esta votação (terminou 3 h atrás, durante a carga) ela não pode ter lido.
    votacoes, informes = senado_com_informes()
    execucao(votacoes, horas(5), horas(3))
    execucao(informes, horas(4), horas(2))

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["informes"]


def test_a_propria_carga_de_informes_nao_conta_como_votacao_nova(agendador, ingest):
    _, informes = senado_com_informes()
    execucao(informes, horas(3), horas(2))

    coletar(agendador)

    assert ingest.calls == []


def test_carga_de_processos_nao_libera_os_informes(agendador, ingest):
    # Só `senado/votacoes` libera: os processos do Senado têm o mesmo prefixo e outro conjunto.
    _, _ = senado_com_informes()
    processos = make_dataset(
        Source.objects.get(slug="senado"), slug="processos", next_at=NOW + timedelta(days=1)
    )
    execucao(processos, horas(2), horas(1))

    coletar(agendador)

    assert ingest.calls == []


def test_na_mesma_passada_os_informes_esperam_e_coletam_na_seguinte(agendador, ingest):
    votacoes, informes = senado_com_informes()
    Dataset.objects.filter(pk=votacoes.pk).update(next_collection_at=NOW - timedelta(minutes=1))

    coletar(agendador)
    assert [slug for slug, _ in ingest.calls] == ["votacoes"]
    assert not IngestionRun.objects.filter(dataset=informes).exists()

    coletar(agendador, now=NOW + timedelta(minutes=1))
    assert [slug for slug, _ in ingest.calls] == ["votacoes", "informes"]


# --- Identidade dos senadores espera a lista (ADR 0047, fatia 1c) ---


def senado_com_identidade():
    """`senado/senadores` (não vencido) e `senado/senadores-identidade` (vencido)."""
    fonte = make_source("senado")
    senadores = make_dataset(
        fonte, slug="senadores", earliest=8, next_at=NOW + timedelta(days=1), interval=24
    )
    identidade = make_dataset(
        fonte, slug="senadores-identidade", earliest=0, formato=Dataset.Format.JSON_SENADO_SENADOR
    )
    return senadores, identidade


def test_identidade_sem_nenhuma_carga_da_lista_espera_sem_criar_execucao(agendador, ingest):
    _, identidade = senado_com_identidade()
    vencido = identidade.next_collection_at

    coletar(agendador)

    assert ingest.calls == []
    assert IngestionRun.objects.count() == 0
    identidade.refresh_from_db()
    assert identidade.next_collection_at == vencido


def test_lista_que_so_falhou_nao_libera_a_identidade(agendador, ingest):
    senadores, _ = senado_com_identidade()
    execucao(senadores, horas(2), horas(2), falhou=True)

    coletar(agendador)

    assert ingest.calls == []


def test_lista_bem_sucedida_libera_a_identidade_que_nunca_coletou(agendador, ingest):
    senadores, _ = senado_com_identidade()
    execucao(senadores, horas(2), horas(1))

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["senadores-identidade"]


def test_lista_mais_velha_que_a_ultima_coleta_da_identidade_nao_libera_de_novo(agendador, ingest):
    senadores, identidade = senado_com_identidade()
    execucao(senadores, horas(6), horas(5))
    execucao(identidade, horas(4), horas(4))

    coletar(agendador)

    assert ingest.calls == []


def test_lista_mais_nova_que_a_ultima_coleta_da_identidade_libera(agendador, ingest):
    senadores, identidade = senado_com_identidade()
    execucao(identidade, horas(30), horas(30))
    execucao(senadores, horas(3), horas(2))

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["senadores-identidade"]


def test_execucao_da_identidade_que_falhou_nao_trava_a_nova_tentativa(agendador, ingest):
    senadores, identidade = senado_com_identidade()
    execucao(identidade, horas(30), horas(30))
    execucao(senadores, horas(3), horas(3))
    execucao(identidade, horas(2), horas(2), falhou=True)

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["senadores-identidade"]


def test_votacoes_nao_liberam_a_identidade_dos_senadores(agendador, ingest):
    _, _ = senado_com_identidade()
    votacoes = make_dataset(
        Source.objects.get(slug="senado"),
        slug="votacoes",
        next_at=NOW + timedelta(days=1),
    )
    execucao(votacoes, horas(2), horas(1))

    coletar(agendador)

    assert ingest.calls == []


def test_senadores_de_outra_casa_nao_liberam_a_identidade(agendador, ingest):
    _, _ = senado_com_identidade()
    camara = make_dataset(make_source("camara"), slug="senadores", next_at=NOW + timedelta(days=1))
    execucao(camara, horas(2), horas(1))

    coletar(agendador)

    assert ingest.calls == []


def test_lista_antiga_bem_sucedida_libera_mesmo_com_a_mais_nova_falhando(agendador, ingest):
    senadores, _ = senado_com_identidade()
    execucao(senadores, horas(6), horas(5))
    execucao(senadores, horas(2), horas(2), falhou=True)

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["senadores-identidade"]


def test_na_mesma_passada_com_a_lista_vencida_a_identidade_coleta_depois(agendador, ingest):
    senadores, _ = senado_com_identidade()
    Dataset.objects.filter(pk=senadores.pk).update(next_collection_at=NOW - timedelta(minutes=1))

    coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["senadores", "senadores-identidade"]


@pytest.mark.parametrize("hora_local", [3, 7, 23])
def test_ao_armar_a_proxima_nunca_cai_antes_da_janela(agendador, ingest, hora_local):
    agora = datetime(2026, 11, 11, hora_local, 10, tzinfo=UTC)
    dataset = make_dataset(earliest=8, next_at=None)

    coletar(agendador, now=agora)

    dataset.refresh_from_db()
    assert dataset.next_collection_at > agora
    assert dataset.next_collection_at.hour >= 8
    assert minuto_permitido(dataset.next_collection_at)


# --- O sorteio ---


def test_500_sorteios_nunca_caem_em_minuto_redondo_e_mantem_a_hora(agendador):
    rng = SorteioEmRodizio()
    for _ in range(500):
        proxima = agendador.draw_next(NOW, 24, 0, rng)
        assert minuto_permitido(proxima)
        assert proxima.hour == NOW.hour
        assert proxima.date() == (NOW + timedelta(hours=24)).date()


def test_sorteio_com_hora_antes_da_janela_sobe_para_a_hora_da_janela(agendador):
    proxima = agendador.draw_next(NOW, 1, 12, SorteioEmRodizio(3))  # agora + 1 h = 10h, janela 12h

    assert proxima.hour == 12
    assert proxima.date() == NOW.date()
    assert minuto_permitido(proxima)


# --- Depois da coleta ---


def test_execucao_que_falhou_tenta_de_novo_em_6_horas_e_nao_em_24(agendador, ingest):
    ingest.modos["deputados"] = "failed"
    dataset = make_dataset()

    coletar(agendador)

    dataset.refresh_from_db()
    assert NOW + timedelta(hours=5) < dataset.next_collection_at < NOW + timedelta(hours=7)
    assert minuto_permitido(dataset.next_collection_at)


def test_bloqueio_pausa_a_fonte_e_o_outro_conjunto_dela_nao_derruba_o_comando(agendador, ingest):
    fonte = make_source()
    primeiro = make_dataset(fonte=fonte, slug="a-primeiro")
    segundo = make_dataset(fonte=fonte, slug="b-segundo")
    ingest.modos["a-primeiro"] = "blocked"

    resultado = coletar(agendador)

    assert resultado.unexpected == 0
    assert [slug for slug, _ in ingest.calls] == ["a-primeiro", "b-segundo"]
    fonte.refresh_from_db()
    assert fonte.status == Source.Status.PAUSED
    assert IngestionRun.objects.get(dataset=primeiro).error_code == "blocked"
    segundo.refresh_from_db()
    assert NOW + timedelta(hours=5) < segundo.next_collection_at < NOW + timedelta(hours=7)


def test_portao_que_recusa_nao_derruba_e_tenta_de_novo_em_6_horas(agendador, ingest):
    ingest.modos["deputados"] = "gate"
    dataset = make_dataset()

    resultado = coletar(agendador)

    assert resultado.unexpected == 0
    dataset.refresh_from_db()
    assert NOW + timedelta(hours=5) < dataset.next_collection_at < NOW + timedelta(hours=7)


def test_erro_inesperado_num_conjunto_nao_impede_o_proximo(agendador, ingest):
    fonte = make_source()
    ruim = make_dataset(fonte=fonte, slug="a-ruim")
    bom = make_dataset(fonte=fonte, slug="b-bom")
    ingest.modos["a-ruim"] = "unexpected"

    resultado = coletar(agendador)

    assert resultado.unexpected == 1
    assert [slug for slug, _ in ingest.calls] == ["a-ruim", "b-bom"]
    ruim.refresh_from_db()
    assert NOW + timedelta(hours=5) < ruim.next_collection_at < NOW + timedelta(hours=7)
    bom.refresh_from_db()
    assert bom.next_collection_at.date() == (NOW + timedelta(hours=24)).date()


# --- Concorrência e cliente ---


def test_segunda_invocacao_durante_a_coleta_nao_coleta_de_novo(agendador, ingest):
    make_dataset()
    ingest.ao_chamar = lambda: coletar(agendador)  # outro cron do minuto seguinte entra aqui

    coletar(agendador)

    assert len(ingest.calls) == 1


def test_a_reserva_so_vale_para_quem_leu_o_valor_atual(agendador):
    dataset = make_dataset()
    lido = dataset.next_collection_at
    depois = NOW + timedelta(hours=6)

    primeiro = agendador._claim(dataset.pk, lido, depois)
    segundo = agendador._claim(dataset.pk, lido, depois)

    assert (primeiro, segundo) == (True, False)


def test_um_unico_cliente_http_serve_todos_os_conjuntos(agendador, ingest):
    make_dataset(fonte=make_source("camara"), slug="a")
    make_dataset(fonte=make_source("tse"), slug="b")
    cliente = object()

    coletar(agendador, client=cliente)

    assert len(ingest.calls) == 2
    assert all(usado is cliente for _, usado in ingest.calls)


# --- O comando ---


@pytest.fixture
def comando(agendador, ingest, monkeypatch):
    from apps.sources.management.commands import collect_due

    monkeypatch.setattr(collect_due, "PoliteClient", lambda: object())
    return collect_due


def rodar_comando():
    saida = StringIO()
    call_command("collect_due", stdout=saida)
    return saida.getvalue()


def test_sem_nada_vencido_o_comando_diz_e_nao_coleta(comando, ingest):
    assert "nada vencido" in rodar_comando()
    assert ingest.calls == []


def test_a_saida_traz_o_conjunto_e_o_estado_mas_nenhum_endereco(comando, ingest):
    make_dataset()

    saida = rodar_comando()

    assert "camara/deputados" in saida
    assert "succeeded" in saida
    assert "http" not in saida


def test_erro_inesperado_faz_o_comando_terminar_com_erro_depois_de_seguir(comando, ingest):
    fonte = make_source()
    make_dataset(fonte=fonte, slug="a-ruim")
    make_dataset(fonte=fonte, slug="b-bom")
    ingest.modos["a-ruim"] = "unexpected"

    with pytest.raises(CommandError, match="inesperad"):
        rodar_comando()

    assert [slug for slug, _ in ingest.calls] == ["a-ruim", "b-bom"]


def test_o_comando_nao_abre_conexao_de_rede_por_conta_propria(comando, ingest, monkeypatch):
    def proibido(*args, **kwargs):
        raise AssertionError("o comando tentou usar a rede")

    monkeypatch.setattr(socket.socket, "connect", proibido)
    monkeypatch.setattr(socket, "create_connection", proibido)
    make_dataset()

    rodar_comando()

    assert len(ingest.calls) == 1


# --- Normalização depois da coleta ---

RESUMO = SimpleNamespace(rows_read=3, created=3, existing=0)


class FakeNormalizador:
    def __init__(self, resultado=RESUMO, erro=None):
        self.resultado = resultado
        self.erro = erro
        self.chamadas = []

    def __call__(self, dataset):
        self.chamadas.append(str(dataset))
        if self.erro is not None:
            raise self.erro
        return self.resultado


@pytest.fixture
def registrar_normalizador(agendador, settings, monkeypatch):
    """Registra um normalizador falso para "fonte/conjunto", sem tocar nos reais."""
    registro = {}
    settings.NORMALIZERS = {}
    monkeypatch.setattr(agendador, "import_string", lambda caminho: registro[caminho])

    def registrar(conjunto, funcao):
        registro[conjunto] = funcao
        settings.NORMALIZERS = {**settings.NORMALIZERS, conjunto: conjunto}

    return registrar


def deputado_bruto(id=1, **extra):
    return {
        "id": id,
        "uri": f"https://example.org/deputados/{id}",
        "nome": f"Deputado {id}",
        "siglaPartido": "XYZ",
        "siglaUf": "SP",
        "idLegislatura": 57,
        **extra,
    }


def test_coleta_bem_sucedida_chama_o_normalizador_e_conta_o_que_entrou(
    agendador, ingest, registrar_normalizador
):
    normalizador = FakeNormalizador()
    registrar_normalizador("camara/deputados", normalizador)
    make_dataset()

    resultado = coletar(agendador)

    assert normalizador.chamadas == ["camara/deputados"]
    assert (
        "camara/deputados: normalizado, linhas lidas 3, criadas 3, já existentes 0"
        in resultado.lines
    )
    assert resultado.normalization_failed == 0


def coletar_informes(agendador, registrar_normalizador, resumo):
    """Coleta `senado/informes` com um normalizador falso que devolve `resumo`.

    O formato fica o padrão de `make_dataset` (JSON), de propósito: a espera pelas votações
    (ADR 0037, decisão 10) só vale para o formato dos informes, e aqui só importa a linha do log.
    """
    registrar_normalizador("senado/informes", FakeNormalizador(resultado=resumo))
    make_dataset(fonte=make_source("senado"), slug="informes")
    return coletar(agendador)


def test_resumo_com_atualizados_e_sumidos_poe_os_dois_no_fim_da_linha_do_log(
    agendador, ingest, registrar_normalizador
):
    """O resumo dos informes do Senado (ADR 0037) conta também `updated` e `missing`."""
    resumo = SimpleNamespace(rows_read=9, unique=9, created=4, existing=5, updated=2, missing=1)

    resultado = coletar_informes(agendador, registrar_normalizador, resumo)

    assert (
        "senado/informes: normalizado, linhas lidas 9, criadas 4, já existentes 5, "
        "atualizados 2, sumidos 1"
    ) in resultado.lines
    assert resultado.normalization_failed == 0


def test_atualizados_e_sumidos_zerados_tambem_aparecem_na_linha_do_log(
    agendador, ingest, registrar_normalizador
):
    resumo = SimpleNamespace(rows_read=3, unique=3, created=0, existing=3, updated=0, missing=0)

    resultado = coletar_informes(agendador, registrar_normalizador, resumo)

    assert (
        "senado/informes: normalizado, linhas lidas 3, criadas 0, já existentes 3, "
        "atualizados 0, sumidos 0"
    ) in resultado.lines


def test_resumo_so_com_os_tres_contadores_do_contrato_mantem_a_linha_de_antes(
    agendador, ingest, registrar_normalizador
):
    """Regressão: os outros normalizadores não têm `updated` nem `missing` (ADR 0023)."""
    resumo = SimpleNamespace(rows_read=7, created=4, existing=3)
    registrar_normalizador("camara/deputados", FakeNormalizador(resultado=resumo))
    make_dataset()

    resultado = coletar(agendador)

    assert (
        "camara/deputados: normalizado, linhas lidas 7, criadas 4, já existentes 3"
        in resultado.lines
    )
    assert not any("atualizados" in linha or "sumidos" in linha for linha in resultado.lines)


def test_cada_contador_extra_aparece_sozinho_quando_so_ele_existe(
    agendador, ingest, registrar_normalizador
):
    resumo = SimpleNamespace(rows_read=6, created=1, existing=5, updated=3)

    resultado = coletar_informes(agendador, registrar_normalizador, resumo)

    assert (
        "senado/informes: normalizado, linhas lidas 6, criadas 1, já existentes 5, atualizados 3"
        in resultado.lines
    )
    assert not any("sumidos" in linha for linha in resultado.lines)


def test_sumidos_aparece_sozinho_quando_o_resumo_nao_tem_atualizados(
    agendador, ingest, registrar_normalizador
):
    resumo = SimpleNamespace(rows_read=4, created=1, existing=3, missing=2)

    resultado = coletar_informes(agendador, registrar_normalizador, resumo)

    assert (
        "senado/informes: normalizado, linhas lidas 4, criadas 1, já existentes 3, sumidos 2"
        in resultado.lines
    )
    assert not any("atualizados" in linha for linha in resultado.lines)


def test_o_resumo_real_dos_informes_tem_os_campos_que_o_log_do_agendador_le():
    """Ligação: o agendador lê `updated` e `missing` por `getattr`, que cala um campo renomeado.

    Os testes acima usam um resumo falso; este prende os nomes ao `Result` real (ADR 0037).
    """
    from apps.legislature.senate_step_normalization import Result

    nomes = {campo.name for campo in fields(Result)}

    assert {"rows_read", "created", "existing", "updated", "missing"} <= nomes


def test_orfaos_aparecem_no_fim_da_linha_do_log_inclusive_zerados(
    agendador, ingest, registrar_normalizador
):
    """Os votos do TSE (ADR 0039) contam `orphans`: voto sem candidatura é pulado, mas visível."""
    resumo = SimpleNamespace(rows_read=5, created=3, existing=1, orphans=1)

    resultado = coletar_informes(agendador, registrar_normalizador, resumo)

    assert (
        "senado/informes: normalizado, linhas lidas 5, criadas 3, já existentes 1, "
        "sem candidatura 1"
    ) in resultado.lines


def test_orfaos_zerados_tambem_aparecem_na_linha_do_log(agendador, ingest, registrar_normalizador):
    resumo = SimpleNamespace(rows_read=2, created=2, existing=0, orphans=0)

    resultado = coletar_informes(agendador, registrar_normalizador, resumo)

    assert (
        "senado/informes: normalizado, linhas lidas 2, criadas 2, já existentes 0, "
        "sem candidatura 0"
    ) in resultado.lines


def test_resumo_sem_orfaos_nao_ganha_o_trecho_sem_candidatura(
    agendador, ingest, registrar_normalizador
):
    resumo = SimpleNamespace(rows_read=2, created=2, existing=0)

    resultado = coletar_informes(agendador, registrar_normalizador, resumo)

    assert not any("sem candidatura" in linha for linha in resultado.lines)


def test_o_resumo_real_dos_votos_tem_o_campo_que_o_log_do_agendador_le():
    """Ligação: o agendador lê `orphans` por `getattr`, que cala um campo renomeado."""
    from apps.elections.votes_normalization import Result

    nomes = {campo.name for campo in fields(Result)}

    assert {"rows_read", "created", "existing", "orphans"} <= nomes


def test_retirados_aparecem_no_fim_da_linha_do_log_inclusive_zerados(
    agendador, ingest, registrar_normalizador
):
    """A retirada pela fonte da identidade dos deputados (ADR 0047) aparece no log do agendador."""
    resumo = SimpleNamespace(rows_read=3, created=0, existing=3, updated=1, retired=0)

    resultado = coletar_informes(agendador, registrar_normalizador, resumo)

    assert (
        "senado/informes: normalizado, linhas lidas 3, criadas 0, já existentes 3, "
        "atualizados 1, retirados 0"
    ) in resultado.lines
    assert resultado.normalization_failed == 0


def test_o_resumo_real_da_identidade_tem_o_campo_que_o_log_do_agendador_le():
    from apps.legislature.deputy_identity_normalization import Result

    nomes = {campo.name for campo in fields(Result)}

    assert {"rows_read", "created", "existing", "retired"} <= nomes


def test_coleta_que_falhou_nao_normaliza(agendador, ingest, registrar_normalizador):
    normalizador = FakeNormalizador()
    registrar_normalizador("camara/deputados", normalizador)
    ingest.modos["deputados"] = "failed"
    make_dataset()

    coletar(agendador)

    assert normalizador.chamadas == []


def test_conjunto_sem_normalizador_so_coleta(agendador, ingest, registrar_normalizador):
    make_dataset()

    resultado = coletar(agendador)

    assert len(ingest.calls) == 1
    assert resultado.normalization_failed == 0


def test_carga_ja_normalizada_nao_gera_linha_nem_erro(agendador, ingest, registrar_normalizador):
    registrar_normalizador("camara/deputados", FakeNormalizador(resultado=None))
    make_dataset()

    resultado = coletar(agendador)

    assert not any("normaliza" in linha for linha in resultado.lines)
    assert resultado.normalization_failed == 0


def test_normalizacao_recusada_mantem_a_coleta_avisa_e_nao_pausa(
    agendador, ingest, registrar_normalizador
):
    from apps.sources.normalization import NormalizationRefused

    mensagem = "Normalização recusada: linhas inválidas: 2; colunas: id (2). Nada foi gravado."
    recusa = FakeNormalizador(erro=NormalizationRefused(mensagem))
    registrar_normalizador("camara/deputados", recusa)
    dataset = make_dataset()

    resultado = coletar(agendador)

    assert resultado.normalization_failed == 1
    assert any("recusada" in linha and "colunas: id (2)" in linha for linha in resultado.lines)
    run = IngestionRun.objects.get(dataset=dataset)
    assert run.state == IngestionRun.State.SUCCEEDED
    dataset.refresh_from_db()
    assert dataset.next_collection_at.date() == (NOW + timedelta(hours=24)).date()


def sorteios_do_agendador(agendador, dataset):
    """`retry` e `seguinte`: os sorteios de `collect_due`, na ordem, com o rodízio de `coletar`.

    A ordem importa: `_handle` sorteia `retry` antes do `ingest` e `seguinte` depois.
    """
    rng = SorteioEmRodizio(7)
    retry = agendador.draw_next(NOW, agendador.RETRY_HOURS, dataset.earliest_hour_utc, rng)
    seguinte = agendador.draw_next(
        NOW, dataset.schedule_interval_hours, dataset.earliest_hour_utc, rng
    )
    return retry, seguinte


def test_morte_durante_a_normalizacao_deixa_a_proxima_coleta_em_retry_hours(
    agendador, ingest, registrar_normalizador
):
    # `SystemExit` não é `Exception`: atravessa o `except` do `_normalize`, como um processo
    # morto pelo `stop`; o que importa é o estado que fica no banco.
    normalizador = FakeNormalizador(erro=SystemExit(143))
    registrar_normalizador("camara/deputados", normalizador)
    dataset = make_dataset()

    with pytest.raises(SystemExit):
        coletar(agendador)

    assert normalizador.chamadas == ["camara/deputados"]
    assert IngestionRun.objects.get(dataset=dataset).state == IngestionRun.State.SUCCEEDED
    dataset.refresh_from_db()
    retry, _ = sorteios_do_agendador(agendador, dataset)
    assert dataset.next_collection_at == retry


@pytest.mark.parametrize("tipo", ["recusa", "inesperado", "espera", "sem_normalizador"])
def test_normalizacao_que_retorna_ainda_agenda_a_proxima_no_intervalo(
    agendador, ingest, registrar_normalizador, tipo
):
    from apps.sources.normalization import NormalizationRefused, NormalizationWaiting

    erros = {
        "recusa": NormalizationRefused("recusada"),
        "inesperado": RuntimeError("falhou"),
        "espera": NormalizationWaiting(),
    }
    normalizador = FakeNormalizador(erro=erros.get(tipo))
    if tipo != "sem_normalizador":
        registrar_normalizador("camara/deputados", normalizador)
    dataset = make_dataset()

    resultado = coletar(agendador)

    assert normalizador.chamadas == ([] if tipo == "sem_normalizador" else ["camara/deputados"])
    assert resultado.normalization_failed == (1 if tipo in ("recusa", "inesperado") else 0)
    dataset.refresh_from_db()
    _, seguinte = sorteios_do_agendador(agendador, dataset)
    assert dataset.next_collection_at == seguinte


@pytest.mark.parametrize(
    "editada",
    [NOW - timedelta(days=1), NOW + timedelta(days=3)],
    ids=["forcar_uma_coleta_no_passado", "adiar_no_futuro"],
)
def test_data_mexida_no_admin_durante_a_normalizacao_nao_e_desfeita(
    agendador, ingest, registrar_normalizador, editada
):
    dataset = make_dataset()
    retry, _ = sorteios_do_agendador(agendador, dataset)
    vista_pelo_normalizador = []

    def normalizador_com_edicao_no_admin(conjunto):
        # Premissa: durante a normalização a data ainda é `retry`; só então o admin a muda.
        vista_pelo_normalizador.append(
            Dataset.objects.values_list("next_collection_at", flat=True).get(pk=dataset.pk)
        )
        Dataset.objects.filter(pk=dataset.pk).update(next_collection_at=editada)

    registrar_normalizador("camara/deputados", normalizador_com_edicao_no_admin)

    coletar(agendador)

    assert vista_pelo_normalizador == [retry]
    dataset.refresh_from_db()
    assert dataset.next_collection_at == editada


def test_erro_inesperado_na_normalizacao_nao_vaza_a_mensagem(
    agendador, ingest, registrar_normalizador
):
    segredo = "SEGREDO-DE-TESTE-NAO-PODE-APARECER"
    erro = RuntimeError(f"DETAIL: Failing row contains ({segredo})")
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=erro))
    make_dataset()

    resultado = coletar(agendador)

    assert resultado.normalization_failed == 1
    assert segredo not in "\n".join(resultado.lines)
    assert any("inesperad" in linha for linha in resultado.lines)


class ErroDeTerceiros(Exception):
    """Classe que não é a da fixture nem do Django: o nome no log tem de ser o dela."""


@pytest.mark.parametrize(
    ("erro", "nome"),
    [
        (IntegrityError("duplicate key"), "IntegrityError"),
        (RuntimeError("falhou"), "RuntimeError"),
        (KeyError("coluna"), "KeyError"),
        (ErroDeTerceiros("falhou"), "ErroDeTerceiros"),
    ],
    ids=["integrity", "runtime", "key", "terceiros"],
)
def test_erro_inesperado_na_normalizacao_poe_o_nome_da_classe_na_linha_do_log(
    agendador, ingest, registrar_normalizador, erro, nome
):
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=erro))
    make_dataset()

    resultado = coletar(agendador)

    linhas = [linha for linha in resultado.lines if "falhou de forma inesperada" in linha]
    assert len(linhas) == 1  # a premissa: foi o ramo do erro inesperado que escreveu
    assert linhas[0] == f"camara/deputados: normalização falhou de forma inesperada ({nome})"


def _erro_do_banco_com_contexto(mensagem, contexto, causa):
    """Um `IntegrityError` com a mensagem, o `__context__` e a `__cause__` citando valores."""
    try:
        try:
            raise ValueError(contexto)
        except ValueError:
            raise IntegrityError(mensagem) from RuntimeError(causa)
    except IntegrityError as erro:
        return erro


def test_erro_inesperado_nao_vaza_mensagem_contexto_nem_causa_no_log_nem_no_banco(
    agendador, ingest, registrar_normalizador
):
    cpf = "123.456.789-09"
    nome = "MARIA APARECIDA DA SILVA"
    erro = _erro_do_banco_com_contexto(
        f"DETAIL: Key (cpf)=({cpf}) already exists.",
        f"linha com nome ({nome})",
        f"causa com cpf ({cpf})",
    )
    assert erro.__context__ is not None
    assert erro.__cause__ is not None
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=erro))
    dataset = make_dataset()

    resultado = coletar(agendador)

    assert resultado.normalization_failed == 1
    assert any("falhou de forma inesperada" in linha for linha in resultado.lines)  # a premissa
    log = "\n".join(resultado.lines)
    dataset.refresh_from_db()
    for valor in (cpf, nome, "DETAIL", "already exists", "causa com"):
        assert valor not in log
        assert valor not in dataset.last_normalization_error


@pytest.mark.parametrize("erro", [IntegrityError("duplicate key"), ErroDeTerceiros("falhou")])
def test_o_nome_da_classe_vai_so_para_o_log_e_o_texto_gravado_continua_fixo(
    agendador, ingest, registrar_normalizador, erro
):
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=erro))
    dataset = make_dataset()

    resultado = coletar(agendador)

    assert any(type(erro).__name__ in linha for linha in resultado.lines)
    dataset.refresh_from_db()
    assert dataset.last_normalization_error == agendador.UNEXPECTED_ERROR_TEXT


def test_nome_de_classe_enorme_e_cortado_no_log(agendador, ingest, registrar_normalizador):
    classe = type("X" * 500, (Exception,), {})
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=classe("falhou")))
    make_dataset()

    resultado = coletar(agendador)

    linha = next(linha for linha in resultado.lines if "falhou de forma inesperada" in linha)
    assert "X" * 80 in linha
    assert "X" * 81 not in linha


@pytest.mark.parametrize("nome", ["linha\nfalsa", "com espaço"], ids=["quebra-de-linha", "espaco"])
def test_nome_de_classe_que_nao_e_identificador_vira_interrogacao_e_nao_forja_linha(
    agendador, ingest, registrar_normalizador, nome
):
    classe = type(nome, (Exception,), {})
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=classe("falhou")))
    make_dataset()

    resultado = coletar(agendador)

    linhas = [linha for linha in resultado.lines if "falhou de forma inesperada" in linha]
    assert len(linhas) == 1
    assert linhas[0] == "camara/deputados: normalização falhou de forma inesperada (?)"
    assert "\n" not in "".join(resultado.lines)


def test_comando_mostra_o_nome_da_classe_e_nao_o_valor_da_linha_nem_traceback(
    comando, ingest, registrar_normalizador
):
    cpf = "123.456.789-09"
    erro = IntegrityError(f"DETAIL: Key (cpf)=({cpf}) already exists.")
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=erro))
    make_dataset()
    saida = StringIO()

    with pytest.raises(CommandError) as falha:
        call_command("collect_due", stdout=saida)

    texto = saida.getvalue()
    assert "camara/deputados: normalização falhou de forma inesperada (IntegrityError)" in texto
    assert cpf not in texto
    assert "already exists" not in texto
    assert "Traceback" not in texto
    assert str(falha.value) == "1 normalização(ões) não concluída(s); veja a saída."


def test_um_conjunto_que_recusa_nao_impede_o_outro(agendador, ingest, registrar_normalizador):
    from apps.sources.normalization import NormalizationRefused

    fonte = make_source()
    make_dataset(fonte=fonte, slug="a-ruim")
    make_dataset(fonte=fonte, slug="b-bom")
    bom = FakeNormalizador()
    registrar_normalizador("camara/a-ruim", FakeNormalizador(erro=NormalizationRefused("recusada")))
    registrar_normalizador("camara/b-bom", bom)

    resultado = coletar(agendador)

    assert [slug for slug, _ in ingest.calls] == ["a-ruim", "b-bom"]
    assert bom.chamadas == ["camara/b-bom"]
    assert resultado.normalization_failed == 1


def test_o_comando_termina_com_erro_quando_a_normalizacao_recusa(
    comando, ingest, registrar_normalizador
):
    from apps.sources.normalization import NormalizationRefused

    registrar_normalizador(
        "camara/deputados", FakeNormalizador(erro=NormalizationRefused("Normalização recusada."))
    )
    make_dataset()

    with pytest.raises(CommandError, match="normaliza"):
        rodar_comando()


# --- Alerta ativo ligado ao comando (Sessão 76) ---

URL_DO_ALERTA = "https://alerta.example.org/segredo-do-topico"


@pytest.fixture
def alerta(settings, monkeypatch):
    """Liga o alerta e troca o envio real por um espião; devolve os textos enviados."""
    from apps.sources import webhook

    settings.ALERT_WEBHOOK_URL = URL_DO_ALERTA
    enviados = []

    def falso(url, texto, **kwargs):
        enviados.append((url, texto))

    monkeypatch.setattr(webhook, "post_text", falso)
    return enviados


def _conjunto_atrasado_para_o_alerta():
    dataset = make_dataset(next_at=NOW + timedelta(days=30))
    IngestionRun.objects.create(
        dataset=dataset,
        source_url=dataset.url,
        state=IngestionRun.State.SUCCEEDED,
        sha256_original="a" * 64,
        started_at=NOW - timedelta(days=10, minutes=1),
        finished_at=NOW - timedelta(days=10),
    )
    return dataset


def test_comando_sem_url_de_alerta_nao_envia_nada(comando, ingest, settings, monkeypatch):
    from apps.sources import alerts

    settings.ALERT_WEBHOOK_URL = ""
    chamadas = []
    monkeypatch.setattr(alerts, "send_pending", lambda *args, **kwargs: chamadas.append(args))
    make_dataset()

    rodar_comando()

    assert chamadas == []


def test_comando_com_url_de_alerta_avisa_o_conjunto_atrasado(comando, ingest, alerta):
    _conjunto_atrasado_para_o_alerta()

    rodar_comando()

    assert len(alerta) == 1
    url, texto = alerta[0]
    assert url == URL_DO_ALERTA
    assert "camara/deputados" in texto
    assert "Atrasado" in texto


def test_a_saida_do_comando_nunca_mostra_a_url_do_alerta(comando, ingest, alerta):
    _conjunto_atrasado_para_o_alerta()

    saida = rodar_comando()

    assert "segredo-do-topico" not in saida
    assert "alerta.example.org" not in saida


def test_alerta_sai_mesmo_quando_a_normalizacao_recusa_e_o_comando_termina_com_erro(
    comando, ingest, alerta, registrar_normalizador
):
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=_recusa("recusada")))
    make_dataset()

    with pytest.raises(CommandError, match="normaliza"):
        rodar_comando()

    assert len(alerta) == 1
    assert "Normalização falhou" in alerta[0][1]


def test_falha_no_envio_do_alerta_nao_derruba_a_coleta_nem_vaza_a_excecao(
    comando, ingest, settings, monkeypatch
):
    from apps.sources import webhook

    settings.ALERT_WEBHOOK_URL = URL_DO_ALERTA

    def quebra(url, texto, **kwargs):
        raise RuntimeError(f"explodiu com {url}")

    monkeypatch.setattr(webhook, "post_text", quebra)
    _conjunto_atrasado_para_o_alerta()

    saida = rodar_comando()  # não levanta

    assert "segredo-do-topico" not in saida
    assert "explodiu" not in saida
    assert "alerta" in saida.lower()


def test_erro_inesperado_dentro_do_alerta_tambem_nao_derruba_o_comando(
    comando, ingest, settings, monkeypatch
):
    from apps.sources import alerts

    settings.ALERT_WEBHOOK_URL = URL_DO_ALERTA

    def quebra(*args, **kwargs):
        raise RuntimeError("SEGREDO-DE-TESTE-NAO-PODE-APARECER")

    monkeypatch.setattr(alerts, "send_pending", quebra)
    make_dataset()

    saida = rodar_comando()  # não levanta

    assert "SEGREDO-DE-TESTE" not in saida
    assert "alerta" in saida.lower()


# --- Resultado da normalização gravado no conjunto (painel das fontes) ---


def _recusa(mensagem="Normalização recusada: linhas inválidas: 2; colunas: id (2). Nada gravado."):
    from apps.sources.normalization import NormalizationRefused

    return NormalizationRefused(mensagem)


def test_conjunto_novo_nao_tem_resultado_de_normalizacao():
    dataset = make_dataset()

    assert dataset.last_normalization_at is None
    assert dataset.last_normalization_error == ""


def test_recusa_grava_a_mensagem_e_a_hora_no_conjunto(agendador, ingest, registrar_normalizador):
    mensagem = "Normalização recusada: linhas inválidas: 2; colunas: id (2). Nada gravado."
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=_recusa(mensagem)))
    dataset = make_dataset()

    coletar(agendador)

    dataset.refresh_from_db()
    assert dataset.last_normalization_error == mensagem
    assert dataset.last_normalization_at == NOW


def test_erro_inesperado_grava_texto_fixo_e_nunca_a_mensagem_da_excecao(
    agendador, ingest, registrar_normalizador
):
    segredo = "SEGREDO-DE-TESTE-NAO-PODE-APARECER"
    erro = RuntimeError(f"DETAIL: Failing row contains ({segredo})")
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=erro))
    dataset = make_dataset()

    coletar(agendador)

    dataset.refresh_from_db()
    assert dataset.last_normalization_error != ""
    assert "inesperad" in dataset.last_normalization_error
    assert segredo not in dataset.last_normalization_error


def test_mensagem_de_recusa_muito_longa_e_truncada_em_300_caracteres(
    agendador, ingest, registrar_normalizador
):
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=_recusa("x" * 1000)))
    dataset = make_dataset()

    coletar(agendador)

    dataset.refresh_from_db()
    assert len(dataset.last_normalization_error) == 300
    assert dataset.last_normalization_error == "x" * 300


def test_normalizacao_bem_sucedida_limpa_o_erro_anterior_e_grava_a_hora(
    agendador, ingest, registrar_normalizador
):
    registrar_normalizador("camara/deputados", FakeNormalizador())
    dataset = make_dataset()
    Dataset.objects.filter(pk=dataset.pk).update(
        last_normalization_error="Normalização recusada antes.",
        last_normalization_at=NOW - timedelta(days=1),
    )

    coletar(agendador)

    dataset.refresh_from_db()
    assert dataset.last_normalization_error == ""
    assert dataset.last_normalization_at == NOW


def test_nada_a_normalizar_tambem_limpa_o_erro_anterior(agendador, ingest, registrar_normalizador):
    registrar_normalizador("camara/deputados", FakeNormalizador(resultado=None))
    dataset = make_dataset()
    Dataset.objects.filter(pk=dataset.pk).update(last_normalization_error="Recusada antes.")

    coletar(agendador)

    dataset.refresh_from_db()
    assert dataset.last_normalization_error == ""
    assert dataset.last_normalization_at == NOW


def test_coleta_que_falhou_nao_mexe_no_resultado_da_normalizacao(
    agendador, ingest, registrar_normalizador
):
    registrar_normalizador("camara/deputados", FakeNormalizador())
    ingest.modos["deputados"] = "failed"
    dataset = make_dataset()
    Dataset.objects.filter(pk=dataset.pk).update(last_normalization_error="Recusada antes.")

    coletar(agendador)

    dataset.refresh_from_db()
    assert dataset.last_normalization_error == "Recusada antes."
    assert dataset.last_normalization_at is None


def test_conjunto_sem_normalizador_nao_mexe_no_resultado_da_normalizacao(
    agendador, ingest, registrar_normalizador
):
    # A fixture esvazia `settings.NORMALIZERS`: `camara/deputados` tem normalizador de verdade.
    dataset = make_dataset()

    coletar(agendador)

    dataset.refresh_from_db()
    assert dataset.last_normalization_error == ""
    assert dataset.last_normalization_at is None


# --- Normalização que espera outra coleta (Câmara-votações; P-21, Sessão 88) ---
# `NormalizationWaiting` não é sucesso (não limpa a recusa de antes) nem recusa (não grava erro
# novo): o resultado gravado fica como está, e a linha do log diz que aguarda.

LINHA_DE_ESPERA = "camara/deputados: normalização aguardando outra coleta"


def test_normalizacao_que_espera_nao_mexe_na_recusa_nem_na_hora_gravadas(
    agendador, ingest, registrar_normalizador
):
    from apps.sources.normalization import NormalizationWaiting

    registrar_normalizador(
        "camara/deputados", FakeNormalizador(erro=NormalizationWaiting("espera"))
    )
    dataset = make_dataset()
    antes = NOW - timedelta(days=1)
    Dataset.objects.filter(pk=dataset.pk).update(
        last_normalization_error="Recusada antes.", last_normalization_at=antes
    )

    resultado = coletar(agendador)

    dataset.refresh_from_db()
    assert dataset.last_normalization_error == "Recusada antes."
    assert dataset.last_normalization_at == antes
    assert LINHA_DE_ESPERA in resultado.lines
    assert resultado.normalization_failed == 0
    assert resultado.unexpected == 0


def test_normalizacao_que_espera_num_conjunto_sem_resultado_nao_grava_concluida(
    agendador, ingest, registrar_normalizador
):
    from apps.sources.normalization import NormalizationWaiting

    registrar_normalizador(
        "camara/deputados", FakeNormalizador(erro=NormalizationWaiting("espera"))
    )
    dataset = make_dataset()

    resultado = coletar(agendador)

    dataset.refresh_from_db()
    assert LINHA_DE_ESPERA in resultado.lines  # o normalizador foi chamado e esperou
    assert dataset.last_normalization_error == ""
    assert dataset.last_normalization_at is None


def test_a_linha_de_espera_nao_cita_a_mensagem_da_excecao(
    agendador, ingest, registrar_normalizador
):
    from apps.sources.normalization import NormalizationWaiting

    segredo = "SEGREDO-DE-TESTE-NAO-PODE-APARECER"
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=NormalizationWaiting(segredo)))
    make_dataset()

    resultado = coletar(agendador)

    assert LINHA_DE_ESPERA in resultado.lines
    assert segredo not in " ".join(resultado.lines)


def test_a_linha_de_espera_cita_a_coleta_esperada(agendador, ingest, registrar_normalizador):
    from apps.sources.normalization import NormalizationWaiting

    registrar_normalizador("camara/votacoes-2026", FakeNormalizador())
    registrar_normalizador(
        "camara/deputados",
        FakeNormalizador(erro=NormalizationWaiting(waiting_for="camara/votacoes-2026")),
    )
    dataset = make_dataset()

    resultado = coletar(agendador)

    assert "camara/deputados: normalização aguardando camara/votacoes-2026" in resultado.lines
    assert LINHA_DE_ESPERA not in resultado.lines
    dataset.refresh_from_db()
    assert (dataset.last_normalization_error, dataset.last_normalization_at) == ("", None)


def test_a_linha_de_espera_com_coleta_esperada_ainda_nao_cita_a_mensagem(
    agendador, ingest, registrar_normalizador
):
    from apps.sources.normalization import NormalizationWaiting

    segredo = "SEGREDO-DE-TESTE-NAO-PODE-APARECER"
    registrar_normalizador("camara/votacoes-2026", FakeNormalizador())
    registrar_normalizador(
        "camara/deputados",
        FakeNormalizador(erro=NormalizationWaiting(segredo, waiting_for="camara/votacoes-2026")),
    )
    make_dataset()

    resultado = coletar(agendador)

    assert "camara/deputados: normalização aguardando camara/votacoes-2026" in resultado.lines
    assert segredo not in " ".join(resultado.lines)


class _TextoComQuebra:
    """Não é `str`, mas o `str()` dele traz uma quebra de linha (forjaria outra linha de log)."""

    def __str__(self):
        return "camara/votacoes-2026\nsenado/votacoes: normalização recusada: forjada"


@pytest.mark.parametrize(
    "invalido",
    [
        "camara/votacoes-2026\nsenado/votacoes: normalização recusada: forjada",
        "tse/conjunto-que-nao-existe",
        "",
        123,
        ["camara/votacoes-2026"],
        b"camara/votacoes-2026",
        _TextoComQuebra(),
    ],
    ids=["quebra-de-linha", "fora-do-registro", "vazio", "inteiro", "lista", "bytes", "objeto"],
)
def test_waiting_for_que_nao_e_chave_do_registro_cai_na_frase_generica(
    agendador, ingest, registrar_normalizador, invalido
):
    from apps.sources.normalization import NormalizationWaiting

    registrar_normalizador("camara/votacoes-2026", FakeNormalizador())
    registrar_normalizador(
        "camara/deputados", FakeNormalizador(erro=NormalizationWaiting(waiting_for=invalido))
    )
    make_dataset()

    resultado = coletar(agendador)

    # Só a linha de espera genérica; nenhuma linha forjada nem o valor cru no log.
    assert LINHA_DE_ESPERA in resultado.lines
    assert not [linha for linha in resultado.lines if "forjada" in linha or "b'" in linha]
    assert resultado.normalization_failed == 0


# --- Normalização que cobre mais de um conjunto (Câmara-votações; P-21 (a), Sessão 105) ---
# O sucesso vale para todos os conjuntos que o normalizador leu (`resumo.datasets`); a recusa, a
# falha inesperada e a espera continuam sem mexer no irmão.

ERRO_ANTIGO = "Recusada antes."
ANTES = NOW - timedelta(days=1)


def _com_irmao_com_erro_antigo():
    """O conjunto que a coleta dispara e o irmão (fora da janela), que guarda uma recusa antiga."""
    fonte = make_source()
    dataset = make_dataset(fonte=fonte, slug="deputados")
    irmao = make_dataset(fonte=fonte, slug="votos", next_at=NOW + timedelta(days=1))
    Dataset.objects.filter(pk=irmao.pk).update(
        last_normalization_error=ERRO_ANTIGO, last_normalization_at=ANTES
    )
    return dataset, irmao


def test_sucesso_limpa_o_erro_antigo_tambem_do_conjunto_irmao_que_a_normalizacao_cobriu(
    agendador, ingest, registrar_normalizador
):
    dataset, irmao = _com_irmao_com_erro_antigo()
    resumo = SimpleNamespace(rows_read=3, created=3, existing=0, datasets=(dataset, irmao))
    registrar_normalizador("camara/deputados", FakeNormalizador(resultado=resumo))

    coletar(agendador)

    for conjunto in (dataset, irmao):
        conjunto.refresh_from_db()
        assert (conjunto.last_normalization_error, conjunto.last_normalization_at) == ("", NOW)


def test_resumo_sem_conjuntos_grava_so_no_que_disparou_e_o_irmao_fica_como_estava(
    agendador, ingest, registrar_normalizador
):
    dataset, irmao = _com_irmao_com_erro_antigo()
    registrar_normalizador("camara/deputados", FakeNormalizador())  # RESUMO, sem `datasets`

    coletar(agendador)

    dataset.refresh_from_db()
    irmao.refresh_from_db()
    assert (dataset.last_normalization_error, dataset.last_normalization_at) == ("", NOW)
    assert (irmao.last_normalization_error, irmao.last_normalization_at) == (ERRO_ANTIGO, ANTES)


@pytest.mark.parametrize(
    ("erro", "gravado_no_que_disparou"),
    [
        (_recusa("Recusada agora."), "Recusada agora."),
        (RuntimeError("segredo"), "Falha inesperada na normalização (veja o log do agendador)."),
    ],
    ids=["recusa", "falha_inesperada"],
)
def test_recusa_e_falha_inesperada_gravam_so_no_que_disparou(
    agendador, ingest, registrar_normalizador, erro, gravado_no_que_disparou
):
    dataset, irmao = _com_irmao_com_erro_antigo()
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=erro))

    coletar(agendador)

    dataset.refresh_from_db()
    irmao.refresh_from_db()
    assert dataset.last_normalization_error == gravado_no_que_disparou
    assert (irmao.last_normalization_error, irmao.last_normalization_at) == (ERRO_ANTIGO, ANTES)


def test_a_espera_nao_grava_nem_no_irmao(agendador, ingest, registrar_normalizador):
    from apps.sources.normalization import NormalizationWaiting

    dataset, irmao = _com_irmao_com_erro_antigo()
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=NormalizationWaiting("x")))

    coletar(agendador)

    for conjunto in (dataset, irmao):
        conjunto.refresh_from_db()
    assert dataset.last_normalization_at is None
    assert (irmao.last_normalization_error, irmao.last_normalization_at) == (ERRO_ANTIGO, ANTES)


def test_so_o_conjunto_que_recusou_fica_marcado(agendador, ingest, registrar_normalizador):
    fonte = make_source()
    ruim = make_dataset(fonte=fonte, slug="a-ruim")
    bom = make_dataset(fonte=fonte, slug="b-bom")
    registrar_normalizador("camara/a-ruim", FakeNormalizador(erro=_recusa("recusada")))
    registrar_normalizador("camara/b-bom", FakeNormalizador())

    coletar(agendador)

    ruim.refresh_from_db()
    bom.refresh_from_db()
    assert ruim.last_normalization_error == "recusada"
    assert bom.last_normalization_error == ""
    assert bom.last_normalization_at == NOW


def test_gravar_o_resultado_nao_desfaz_uma_edicao_feita_no_admin_durante_a_coleta(
    agendador, ingest, registrar_normalizador
):
    def editar_durante_a_normalizacao(dataset):
        Dataset.objects.filter(pk=dataset.pk).update(name="Nome editado no admin")
        raise _recusa("recusada")

    registrar_normalizador("camara/deputados", editar_durante_a_normalizacao)
    dataset = make_dataset()

    coletar(agendador)

    dataset.refresh_from_db()
    assert dataset.name == "Nome editado no admin"
    assert dataset.last_normalization_error == "recusada"


def test_ponta_a_ponta_da_camara_o_bruto_coletado_vira_deputados(agendador, ingest):
    from apps.legislature.models import Deputy

    ingest.linhas = [deputado_bruto(1), deputado_bruto(2), deputado_bruto(3)]
    make_dataset()

    resultado = coletar(agendador)

    assert Deputy.objects.count() == 3
    assert resultado.normalization_failed == 0
    assert any("normalizado, linhas lidas 3, criadas 3" in linha for linha in resultado.lines)


def test_segunda_coleta_de_arquivo_igual_nao_renormaliza(agendador, ingest):
    from apps.legislature.models import Deputy

    ingest.linhas = [deputado_bruto(1)]
    dataset = make_dataset()
    coletar(agendador)
    primeira = Deputy.objects.get().ingestion_run
    ingest.linhas = None  # arquivo igual: execução `succeeded` com 0 linhas

    coletar(agendador, now=NOW + timedelta(hours=26))

    assert IngestionRun.objects.filter(dataset=dataset).count() == 2
    assert Deputy.objects.get().ingestion_run == primeira


def test_bruto_invalido_recusa_e_a_coleta_seguinte_valida_cura_sozinha(agendador, ingest):
    from apps.legislature.models import Deputy

    ingest.linhas = [deputado_bruto(1), deputado_bruto(2, siglaUf="sp")]
    make_dataset()
    primeiro = coletar(agendador)
    assert primeiro.normalization_failed == 1
    assert Deputy.objects.count() == 0

    ingest.linhas = [deputado_bruto(1), deputado_bruto(2)]
    segundo = coletar(agendador, now=NOW + timedelta(hours=26))

    assert segundo.normalization_failed == 0
    assert Deputy.objects.count() == 2


@pytest.mark.parametrize("conjunto", ["tse/consulta-cand-2026", "camara/deputados"])
def test_o_registro_real_aponta_para_funcoes_que_existem(conjunto):
    from django.conf import settings

    assert callable(import_string(settings.NORMALIZERS[conjunto]))


# --- Cadastro e modelo ---


def test_seed_cadastra_tse_e_camara_com_24_horas_e_a_janela_da_camara():
    call_command("seed_sources", stdout=StringIO())

    tse = Dataset.objects.get(source__slug="tse", slug="consulta-cand-2026")
    camara = Dataset.objects.get(source__slug="camara", slug="deputados")
    assert (tse.schedule_interval_hours, tse.earliest_hour_utc) == (24, 0)
    assert (camara.schedule_interval_hours, camara.earliest_hour_utc) == (24, 8)
    assert tse.next_collection_at is None
    assert camara.next_collection_at is None


def test_seed_nao_sobrescreve_o_agendamento_que_o_dono_mudou():
    call_command("seed_sources", stdout=StringIO())
    Dataset.objects.filter(source__slug="camara", slug="deputados").update(
        schedule_interval_hours=12, earliest_hour_utc=10, next_collection_at=NOW
    )

    call_command("seed_sources", stdout=StringIO())

    camara = Dataset.objects.get(source__slug="camara", slug="deputados")
    assert (camara.schedule_interval_hours, camara.earliest_hour_utc) == (12, 10)
    assert camara.next_collection_at == NOW


@pytest.mark.parametrize(
    ("campo", "valor"),
    [("schedule_interval_hours", 0), ("earliest_hour_utc", 24)],
    ids=["intervalo_zero", "hora_24"],
)
def test_o_banco_barra_intervalo_zero_e_hora_fora_de_0_a_23(campo, valor):
    with pytest.raises(IntegrityError), transaction.atomic():
        make_dataset(**{"interval" if campo == "schedule_interval_hours" else "earliest": valor})


# --- Aviso do backup parado ligado ao comando (Sessão 270) ---


def _batimento_do_backup(tmp_path, horas):
    """Um arquivo de batimento com `horas` de idade, para `settings.BACKUP_HEARTBEAT_PATH`."""
    import os
    import time

    caminho = tmp_path / "ultimo"
    caminho.touch()
    carimbo = time.time() - horas * 3600
    os.utime(caminho, (carimbo, carimbo))
    return caminho


def test_comando_com_batimento_do_backup_velho_avisa_pelo_webhook_das_fontes(
    comando, ingest, alerta, settings, tmp_path
):
    settings.BACKUP_HEARTBEAT_PATH = str(_batimento_do_backup(tmp_path, 27))

    saida = rodar_comando()

    assert [texto for _url, texto in alerta] == [
        "ALERTA backup: nenhum backup bem-sucedido há mais de 26 h. Veja `dc logs backup`."
    ]
    assert alerta[0][0] == URL_DO_ALERTA
    # Com a URL definida o comando NÃO diz que o alerta está desligado.
    assert "alerta: desligado" not in saida


def test_comando_com_batimento_do_backup_em_dia_nao_avisa(
    comando, ingest, alerta, settings, tmp_path
):
    settings.BACKUP_HEARTBEAT_PATH = str(_batimento_do_backup(tmp_path, 1))

    saida = rodar_comando()

    assert alerta == []
    # Nada a avisar: o comando também não escreve nenhuma linha do aviso do backup.
    assert "alerta do backup:" not in saida


def test_comando_sem_caminho_do_batimento_nao_olha_o_backup(comando, ingest, alerta, settings):
    settings.BACKUP_HEARTBEAT_PATH = ""

    rodar_comando()

    assert alerta == []


def test_comando_sem_url_de_alerta_nao_olha_o_backup(
    comando, ingest, settings, tmp_path, monkeypatch
):
    from apps.sources import backup_alert

    settings.ALERT_WEBHOOK_URL = ""
    settings.BACKUP_HEARTBEAT_PATH = str(_batimento_do_backup(tmp_path, 27))
    chamadas = []
    monkeypatch.setattr(backup_alert, "send_pending", lambda *a, **k: chamadas.append(a))

    rodar_comando()

    assert chamadas == []


def test_falha_inesperada_no_aviso_do_backup_nao_derruba_a_coleta_nem_mostra_a_url(
    comando, ingest, alerta, settings, tmp_path, monkeypatch
):
    from apps.sources import backup_alert

    settings.BACKUP_HEARTBEAT_PATH = str(_batimento_do_backup(tmp_path, 27))

    def explode(*args, **kwargs):
        raise RuntimeError(URL_DO_ALERTA)

    monkeypatch.setattr(backup_alert, "send_pending", explode)

    saida = rodar_comando()

    assert URL_DO_ALERTA not in saida
    assert "alerta do backup: falha inesperada ao avisar (RuntimeError)" in saida


def test_falha_inesperada_no_aviso_das_fontes_nao_impede_o_aviso_do_backup(
    comando, ingest, alerta, settings, tmp_path, monkeypatch
):
    from apps.sources import alerts

    settings.BACKUP_HEARTBEAT_PATH = str(_batimento_do_backup(tmp_path, 27))

    def explode(*args, **kwargs):
        raise RuntimeError(URL_DO_ALERTA)

    monkeypatch.setattr(alerts, "send_pending", explode)

    saida = rodar_comando()

    assert "alerta: falha inesperada ao avisar" in saida
    assert URL_DO_ALERTA not in saida
    assert [texto for _url, texto in alerta] == [
        "ALERTA backup: nenhum backup bem-sucedido há mais de 26 h. Veja `dc logs backup`."
    ]


def test_sem_url_de_alerta_o_comando_diz_que_o_alerta_esta_desligado(
    comando, ingest, settings, tmp_path
):
    settings.ALERT_WEBHOOK_URL = ""
    settings.BACKUP_HEARTBEAT_PATH = str(_batimento_do_backup(tmp_path, 27))

    saida = rodar_comando()

    assert "alerta: desligado (sem ALERT_WEBHOOK_URL)" in saida


def test_o_comando_diz_quando_o_aviso_do_backup_foi_enviado(
    comando, ingest, alerta, settings, tmp_path
):
    settings.BACKUP_HEARTBEAT_PATH = str(_batimento_do_backup(tmp_path, 27))

    saida = rodar_comando()

    assert "alerta do backup: aviso enviado" in saida


def test_o_comando_diz_quando_o_webhook_nao_aceitou_o_aviso_do_backup(
    comando, ingest, settings, tmp_path, monkeypatch
):
    from apps.sources import webhook

    settings.ALERT_WEBHOOK_URL = URL_DO_ALERTA
    settings.BACKUP_HEARTBEAT_PATH = str(_batimento_do_backup(tmp_path, 27))

    def recusa(url, texto, **kwargs):
        raise webhook.WebhookError("O webhook respondeu 500.")

    monkeypatch.setattr(webhook, "post_text", recusa)

    saida = rodar_comando()

    assert "alerta do backup: o webhook não aceitou o aviso; tenta na próxima volta" in saida


def test_falha_no_aviso_do_backup_nao_impede_o_aviso_das_fontes(
    comando, ingest, alerta, settings, tmp_path, monkeypatch
):
    from apps.sources import backup_alert

    settings.BACKUP_HEARTBEAT_PATH = str(_batimento_do_backup(tmp_path, 27))
    monkeypatch.setattr(
        backup_alert, "send_pending", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))
    )
    _conjunto_atrasado_para_o_alerta()

    rodar_comando()

    assert len(alerta) == 1
    assert "backup" not in alerta[0][1]


# --- Ping externo do agendador (P-29, ADR 0043, Sessão 271) ---
# O `ping` real não roda aqui (rede): um espião ocupa o lugar de `heartbeat.ping`. Quem prova o GET
# e as travas da URL é `tests/test_heartbeat.py`.

URL_DO_PING = "https://hc-ping.example.org/segredo-do-ping-000"
DESLIGADO = "ping externo: desligado (sem HEARTBEAT_PING_URL)"


class _Pingadas(list):
    """As URLs pingadas; `kwargs` guarda os argumentos nomeados de cada chamada."""

    def __init__(self):
        super().__init__()
        self.kwargs = []


@pytest.fixture
def ping(settings, monkeypatch):
    """Liga o ping e troca o envio real por um espião; devolve as URLs pingadas."""
    from apps.sources import heartbeat

    settings.HEARTBEAT_PING_URL = URL_DO_PING
    pingadas = _Pingadas()

    def falso(url, **kwargs):
        pingadas.append(url)
        pingadas.kwargs.append(kwargs)

    monkeypatch.setattr(heartbeat, "ping", falso)
    return pingadas


def test_sem_url_do_ping_o_comando_diz_que_o_ping_esta_desligado_e_nao_pinga(
    comando, ingest, ping, settings
):
    settings.HEARTBEAT_PING_URL = ""

    saida = rodar_comando()

    assert DESLIGADO in saida
    assert ping == []


def test_com_url_do_ping_o_comando_pinga_uma_vez_e_nao_mostra_a_url(comando, ingest, ping):
    saida = rodar_comando()

    assert ping == [URL_DO_PING]
    # Sem argumentos extras: vale o prazo e o esquema padrão de `heartbeat.ping` (https, 5 s).
    assert ping.kwargs == [{}]
    # Sucesso não escreve nada sobre o ping (o runbook diz isso).
    assert "ping externo" not in saida
    assert URL_DO_PING not in saida
    assert "segredo-do-ping" not in saida


def test_o_ping_sai_depois_dos_alertas(comando, ingest, settings, monkeypatch):
    from apps.sources import heartbeat, webhook

    settings.ALERT_WEBHOOK_URL = URL_DO_ALERTA
    settings.HEARTBEAT_PING_URL = URL_DO_PING
    ordem = []
    monkeypatch.setattr(webhook, "post_text", lambda url, texto, **kw: ordem.append("alerta"))
    monkeypatch.setattr(heartbeat, "ping", lambda url, **kw: ordem.append("ping"))
    _conjunto_atrasado_para_o_alerta()

    rodar_comando()

    assert ordem == ["alerta", "ping"]


def test_o_ping_sai_mesmo_com_coleta_recusada_e_o_erro_continua(comando, ingest, ping):
    fonte = make_source()
    make_dataset(fonte=fonte, slug="a-ruim")
    ingest.modos["a-ruim"] = "unexpected"

    with pytest.raises(CommandError, match="inesperad"):
        rodar_comando()

    assert [slug for slug, _ in ingest.calls] == ["a-ruim"]
    assert ping == [URL_DO_PING]


def test_o_ping_sai_mesmo_com_normalizacao_recusada_e_o_erro_continua(
    comando, ingest, ping, registrar_normalizador
):
    # O outro caminho do `CommandError` (`normalization_failed`), que a decisão 4 do ADR 0043 e o
    # runbook afirmam: a coleta vai bem, a normalização falha, o erro sai e o ping também.
    registrar_normalizador("camara/deputados", FakeNormalizador(erro=IntegrityError("x")))
    make_dataset()

    with pytest.raises(CommandError, match="normaliza"):
        rodar_comando()

    assert [slug for slug, _ in ingest.calls] == ["deputados"]
    assert ping == [URL_DO_PING]


def test_sem_ping_quando_a_coleta_levanta_antes_do_fim(comando, ingest, ping, monkeypatch):
    from apps.sources import scheduling

    def banco_fora(*args, **kwargs):
        raise RuntimeError("banco fora")

    monkeypatch.setattr(scheduling, "collect_due", banco_fora)

    with pytest.raises(RuntimeError, match="banco fora"):
        rodar_comando()

    assert ping == []


def test_o_ping_sai_mesmo_com_o_webhook_de_alerta_fora(
    comando, ingest, ping, settings, monkeypatch
):
    from apps.sources import webhook

    def recusa(url, texto, **kwargs):
        raise webhook.WebhookError("O webhook respondeu 500.")

    settings.ALERT_WEBHOOK_URL = URL_DO_ALERTA
    monkeypatch.setattr(webhook, "post_text", recusa)
    _conjunto_atrasado_para_o_alerta()

    saida = rodar_comando()

    assert "alerta: o webhook não aceitou o aviso" in saida
    assert ping == [URL_DO_PING]


def test_o_ping_recusado_pelo_servico_aparece_na_saida_sem_a_url_e_nao_derruba_o_comando(
    comando, ingest, settings, monkeypatch
):
    from apps.sources import heartbeat

    settings.HEARTBEAT_PING_URL = URL_DO_PING

    def recusa(url, **kwargs):
        raise heartbeat.HeartbeatError("o serviço respondeu 404")

    monkeypatch.setattr(heartbeat, "ping", recusa)

    saida = rodar_comando()

    assert "ping externo: o serviço respondeu 404" in saida
    assert "segredo-do-ping" not in saida


def test_falha_inesperada_do_ping_mostra_so_a_classe(comando, ingest, settings, monkeypatch):
    from apps.sources import heartbeat

    settings.HEARTBEAT_PING_URL = URL_DO_PING

    def estoura(url, **kwargs):
        raise RuntimeError(f"explodiu com {url}")

    monkeypatch.setattr(heartbeat, "ping", estoura)

    saida = rodar_comando()

    assert "ping externo: falha inesperada (RuntimeError)" in saida
    assert "segredo-do-ping" not in saida


@pytest.mark.parametrize(
    "url",
    [
        "http://hc-ping.example.org/segredo-do-ping-000",
        "https://hc-ping.example.org:segredo-do-ping-000/x",
        "https://hc-ping.example.org/segredo-do-ping-000 x",
    ],
)
def test_url_do_ping_invalida_so_desliga_o_ping_e_a_coleta_segue(comando, ingest, settings, url):
    settings.HEARTBEAT_PING_URL = url
    make_dataset()

    saida = rodar_comando()

    assert "ping externo: URL inválida" in saida
    assert "segredo-do-ping" not in saida
    assert [slug for slug, _ in ingest.calls] == ["deputados"]
