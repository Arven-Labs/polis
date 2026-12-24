"""Normalização de `camara/deputados-identidade` nos campos internos de `Deputy` (ADR 0047).

Dados sintéticos com os formatos medidos em 2026-12-24 (`project/fontes/camara.md`): 7.891 linhas,
`uri` com id no fim, `nomeCivil` em todas, `dataNascimento` em `aaaa-mm-dd` (884 vazias) e
`ufNascimento` em `[A-Z]{2}` (965 vazias; 1 código fora das 27 UFs em 6 linhas).

Regras: lê a execução mais recente que gravou linhas, sem rede; linha inválida ou conflito não
grava nada; só toca em `civil_name`, `birth_date` e `birth_state` de `Deputy`; id sem deputado é
ignorado e contado; reaplica a carga a cada chamada (idempotente) para alcançar deputado que
chegou depois.
"""

import socket
from datetime import date, timedelta
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db.models import QuerySet
from django.utils import timezone

from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

pytestmark = pytest.mark.django_db

HASH = "a" * 64
PREFIXO = "https://dadosabertos.camara.leg.br/api/v2/deputados/"
SEGREDO = "SEGREDO-DE-TESTE-NAO-PODE-APARECER"
PERMITIDAS = ["uri", "nomeCivil", "dataNascimento", "ufNascimento"]


def identidade(id=1, nome="Nome Civil da Ana", nascimento="1980-03-04", uf="SP"):
    return {
        "uri": f"{PREFIXO}{id}",
        "nomeCivil": nome,
        "dataNascimento": nascimento,
        "ufNascimento": uf,
    }


def Deputy():
    from apps.legislature.models import Deputy as modelo

    return modelo


def _fonte():
    source, _ = Source.objects.get_or_create(
        slug="camara",
        defaults={
            "name": "Câmara dos Deputados: Dados Abertos",
            "institution": "Câmara dos Deputados",
            "official_url": "https://example.org",
            "access_type": Source.AccessType.API,
        },
    )
    return source


@pytest.fixture
def run():
    dataset, _ = Dataset.objects.get_or_create(
        source=_fonte(),
        slug="deputados",
        defaults={
            "name": "Deputados em exercício (legislatura atual)",
            "url": "https://example.org/deputados",
            "format": Dataset.Format.JSON,
            "license_basis": Dataset.LicenseBasis.OWNER_DECISION,
        },
    )
    return IngestionRun.objects.create(
        dataset=dataset,
        source_url=dataset.url,
        state=IngestionRun.State.SUCCEEDED,
        finished_at=timezone.now(),
        sha256_original=HASH,
        rows_read=500,
        rows_loaded=500,
    )


@pytest.fixture
def dataset():
    return Dataset.objects.create(
        source=_fonte(),
        slug="deputados-identidade",
        name="Identidade dos deputados (arquivo em massa)",
        url="https://example.org/deputados.csv",
        format=Dataset.Format.CSV,
        allowed_columns=PERMITIDAS,
    )


def deputado(run, camara_id=1, legislatura=57, **extra):
    return Deputy().objects.create(
        legislature_id=legislatura,
        camara_id=camara_id,
        name="Ana da Câmara",
        party_acronym="XYZ",
        state="SP",
        ingestion_run=run,
        **extra,
    )


def carga(dataset, linhas, **extra):
    campos = {
        "state": IngestionRun.State.SUCCEEDED,
        "finished_at": timezone.now(),
        "sha256_original": HASH,
        "rows_read": len(linhas),
        "rows_loaded": len(linhas),
        **extra,
    }
    run = IngestionRun.objects.create(dataset=dataset, source_url=dataset.url, **campos)
    RawRecord.objects.bulk_create(
        [RawRecord(run=run, item_name="deputados.csv", values=v) for v in linhas]
    )
    return run


def normalizar():
    saida, erro = StringIO(), StringIO()
    call_command("normalize_camara_identidade", stdout=saida, stderr=erro)
    return saida.getvalue() + erro.getvalue()


def normalize_latest(dataset):
    from apps.legislature import deputy_identity_normalization

    return deputy_identity_normalization.normalize_latest(dataset)


# --- O que a carga produz ---


def test_preenche_os_tres_campos_internos_sem_tocar_no_resto(dataset, run):
    ana = deputado(run, camara_id=1, left_list_at=timezone.now())
    antes = (
        ana.name,
        ana.party_acronym,
        ana.state,
        ana.legislature_id,
        ana.in_office,
        ana.left_list_at,
        ana.ingestion_run_id,
    )
    carga(dataset, [identidade(1)])

    normalizar()

    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == (
        "Nome Civil da Ana",
        date(1980, 3, 4),
        "SP",
    )
    assert (
        ana.name,
        ana.party_acronym,
        ana.state,
        ana.legislature_id,
        ana.in_office,
        ana.left_list_at,
        ana.ingestion_run_id,
    ) == antes


def test_data_e_uf_vazias_gravam_none_e_vazio(dataset, run):
    ana = deputado(run)
    carga(dataset, [identidade(1, nascimento="", uf="")])

    normalizar()

    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("Nome Civil da Ana", None, "")


def test_mesmo_id_em_duas_legislaturas_recebe_a_identidade_nas_duas(dataset, run):
    antigo = deputado(run, camara_id=204554, legislatura=56)
    atual = deputado(run, camara_id=204554, legislatura=57)
    carga(dataset, [identidade(204554, nascimento="1970-05-06", uf="RJ")])

    resultado = normalize_latest(dataset)

    for linha in (antigo, atual):
        linha.refresh_from_db()
        assert (linha.civil_name, linha.birth_date, linha.birth_state) == (
            "Nome Civil da Ana",
            date(1970, 5, 6),
            "RJ",
        )
    assert (resultado.unique, resultado.existing, resultado.updated, resultado.unmatched) == (
        1,
        1,
        2,
        0,
    )


def test_id_sem_deputado_e_ignorado_e_contado(dataset, run):
    ana = deputado(run, camara_id=1)
    carga(dataset, [identidade(1), identidade(2, nome="Outro Nome Civil")])

    resultado = normalize_latest(dataset)

    assert Deputy().objects.count() == 1
    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"
    assert (
        resultado.rows_read,
        resultado.unique,
        resultado.created,
        resultado.existing,
        resultado.updated,
        resultado.unmatched,
    ) == (2, 2, 0, 1, 1, 1)


def test_corrige_campos_e_rodar_de_novo_a_mesma_carga_nao_muda_nada(dataset, run):
    ana = deputado(run)
    carga(dataset, [identidade(1)], started_at=timezone.now() - timedelta(days=1))
    assert normalize_latest(dataset).updated == 1
    carga(dataset, [identidade(1, nascimento="1990-12-31", uf="MG")])

    resultado = normalize_latest(dataset)
    ana.refresh_from_db()
    assert (ana.birth_date, ana.birth_state) == (date(1990, 12, 31), "MG")
    assert (resultado.updated, resultado.unmatched) == (1, 0)

    de_novo = normalize_latest(dataset)
    assert (de_novo.updated, de_novo.created, de_novo.existing, de_novo.unmatched) == (0, 0, 1, 0)


def test_linha_identica_repetida_vira_uma(dataset, run):
    ana = deputado(run)
    carga(dataset, [identidade(1), identidade(1)])

    resultado = normalize_latest(dataset)

    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"
    assert (resultado.unique, resultado.updated, resultado.unmatched) == (1, 1, 0)


def test_conflito_no_mesmo_id_recusa_sem_gravar_nada(dataset, run):
    ana = deputado(run)
    carga(dataset, [identidade(1), identidade(1, nome="Segundo"), identidade(2)])

    with pytest.raises(CommandError, match="conflitantes") as erro:
        normalizar()

    for nome in ("Nome Civil da Ana", "Segundo", SEGREDO):
        assert nome not in str(erro.value)
    assert "Nada foi gravado" in str(erro.value)
    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")


@pytest.mark.parametrize(
    ("coluna", "valor"),
    [
        ("dataNascimento", "1990-12-31"),
        ("dataNascimento", ""),
        ("ufNascimento", "MG"),
    ],
    ids=["data_diferente", "data_vazia", "uf_diferente"],
)
def test_conflito_em_data_ou_uf_tambem_recusa_sem_gravar_nada(dataset, run, coluna, valor):
    ana = deputado(run)
    carga(dataset, [identidade(1), {**identidade(1), coluna: valor}])

    with pytest.raises(CommandError, match="conflitantes") as erro:
        normalizar()

    assert "Nada foi gravado" in str(erro.value)
    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")


@pytest.mark.parametrize(
    ("coluna", "valor"),
    [
        ("uri", "https://dadosabertos.camara.leg.br/api/v2/deputados/"),
        ("nomeCivil", "VALOR-SECRETO-" * 20),
        ("dataNascimento", "04/03/1980"),
        ("ufNascimento", "sp"),
    ],
)
def test_linha_invalida_entre_validas_recusa_tudo_e_cita_so_a_coluna(dataset, run, coluna, valor):
    ana = deputado(run)
    ruim = {**identidade(2), coluna: valor}
    carga(dataset, [identidade(1), ruim])

    with pytest.raises(CommandError, match="linhas inválidas") as erro:
        normalizar()

    assert coluna in str(erro.value)
    assert "VALOR-SECRETO" not in str(erro.value)
    assert "Nada foi gravado" in str(erro.value)
    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")


# --- Falha inesperada, saída e rede ---


@pytest.mark.django_db(
    transaction=True
)  # sem a transação do pytest-django: o rollback é de verdade
def test_falha_inesperada_na_gravacao_desfaz_tudo_e_nao_vaza_o_detalhe(dataset, run, monkeypatch):
    ana = deputado(run)
    carga(dataset, [identidade(1)])
    original = QuerySet.bulk_update

    def falha(self, objs, fields, *args, **kwargs):
        if self.model is Deputy():
            # Grava primeiro: o teste prova que a transação desfaz a linha já escrita.
            original(self, objs, fields, *args, **kwargs)
            raise RuntimeError(f"DETAIL: {SEGREDO}")
        return original(self, objs, fields, *args, **kwargs)

    monkeypatch.setattr(QuerySet, "bulk_update", falha)
    with pytest.raises(CommandError, match="inesperada") as erro:
        normalizar()

    assert SEGREDO not in str(erro.value)
    assert erro.value.__cause__ is None and erro.value.__context__ is None
    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")


def test_a_saida_traz_so_contagens_e_nenhum_nome(dataset, run):
    deputado(run)
    carga(dataset, [identidade(1, nome=f"Nome {SEGREDO}")])

    saida = normalizar()

    assert SEGREDO not in saida
    assert "linhas lidas 1" in saida
    assert "atualizados 1" in saida


def test_nao_faz_nenhuma_requisicao_de_rede(dataset, run, monkeypatch):
    def proibido(*args, **kwargs):
        raise AssertionError("o comando tentou usar a rede")

    deputado(run)
    carga(dataset, [identidade(1)])
    monkeypatch.setattr(socket.socket, "connect", proibido)
    monkeypatch.setattr(socket, "create_connection", proibido)

    normalizar()

    ana = Deputy().objects.get()
    assert ana.civil_name == "Nome Civil da Ana"


# --- Comando manual e `normalize_latest` ---


def test_sem_conjunto_o_comando_diz_que_nao_encontrou():
    with pytest.raises(CommandError, match="não encontrado"):
        normalizar()


def test_sem_carga_com_linhas_o_comando_manda_rodar_a_coleta(dataset):
    carga(dataset, [], rows_read=0, rows_loaded=0)

    with pytest.raises(CommandError, match="rode ingest_dataset"):
        normalizar()


def test_normalize_latest_sem_carga_com_linhas_devolve_none(dataset):
    carga(dataset, [], rows_read=0, rows_loaded=0)

    assert normalize_latest(dataset) is None
    assert Deputy().objects.count() == 0


def test_normalize_latest_reaplica_para_deputado_que_chegou_depois(dataset, run):
    carga(dataset, [identidade(1)])

    sem_deputado = normalize_latest(dataset)
    assert (sem_deputado.updated, sem_deputado.existing, sem_deputado.unmatched) == (0, 0, 1)
    assert Deputy().objects.count() == 0

    ana = deputado(run, camara_id=1)
    resultado = normalize_latest(dataset)
    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"
    assert (resultado.updated, resultado.existing, resultado.unmatched) == (1, 1, 0)

    de_novo = normalize_latest(dataset)
    assert de_novo is not None
    assert (de_novo.updated, de_novo.existing) == (0, 1)


def test_normalize_latest_ignora_execucao_mais_nova_de_arquivo_igual(dataset, run):
    deputado(run, camara_id=1, legislatura=57)
    carga(dataset, [identidade(1)], started_at=timezone.now() - timedelta(days=1))
    assert normalize_latest(dataset).updated == 1
    antigo = deputado(run, camara_id=1, legislatura=56)
    carga(dataset, [], rows_read=0, rows_loaded=0)  # arquivo igual: 0 linhas, mais nova

    resultado = normalize_latest(dataset)

    antigo.refresh_from_db()
    assert antigo.civil_name == "Nome Civil da Ana"
    assert (resultado.updated, resultado.existing, resultado.unmatched) == (1, 1, 0)


def test_normalize_latest_com_bruto_invalido_levanta_a_excecao_base_sem_valores(dataset, run):
    from apps.sources.normalization import NormalizationRefused

    ana = deputado(run)
    carga(dataset, [identidade(1, nome=f"Nome {SEGREDO}" + "X" * 100)])

    with pytest.raises(NormalizationRefused) as erro:
        normalize_latest(dataset)

    assert SEGREDO not in str(erro.value)
    ana.refresh_from_db()
    assert ana.civil_name == ""


def test_normalize_latest_retenta_a_carga_que_recusou_quando_vem_uma_valida(dataset, run):
    from apps.sources.normalization import NormalizationRefused

    ana = deputado(run)
    carga(dataset, [identidade(1, uf="sp")], started_at=timezone.now() - timedelta(days=1))
    with pytest.raises(NormalizationRefused):
        normalize_latest(dataset)

    carga(dataset, [identidade(1)])

    assert normalize_latest(dataset).updated == 1
    ana.refresh_from_db()
    assert ana.birth_state == "SP"
