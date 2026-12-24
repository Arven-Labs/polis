"""Normalização de `senado/senadores-identidade` nos campos internos de `Senator` (ADR 0047).

Dados sintéticos com os formatos medidos em 2026-12-24 (`project/fontes/senado.md`): código
ASCII até 4 dígitos; nome civil em todas as 81 linhas; data `aaaa-mm-dd` em todas; UF `[A-Z]{2}`
em 73 (8 ausentes).

Regras: lê a carga íntegra mais recente (bem-sucedida; arquivo igual não gera linhas e reaproveita
a última com linhas), sem rede; linha inválida ou conflito não grava nada; só toca em `civil_name`,
`birth_date` e `birth_state` de `Senator`; id sem senador é ignorado e contado; reaplica a mesma
carga (idempotente) para alcançar senador que chegou depois. Não há retirada/lápide no Senado
(decisão da Sessão 293): o detalhe só cobre a lista atual, e sumir dela é sair do exercício, não
retirada pela fonte (ADR 0022/0026/0027). Senador ausente de uma carga seguinte mantém os campos.
"""

import socket
from datetime import date, timedelta
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db.models import QuerySet
from django.utils import timezone

from apps.sources.models import Dataset, IngestionRun, RawRecord, Source, Tombstone

pytestmark = pytest.mark.django_db

HASH = "a" * 64
SEGREDO = "SEGREDO-DE-TESTE-NAO-PODE-APARECER"
PERMITIDAS = [
    "CodigoParlamentar",
    "NomeCompletoParlamentar",
    "DataNascimento",
    "UfNaturalidade",
]


def identidade(id=1, nome="Nome Civil da Ana", nascimento="1970-05-06", uf="SP"):
    return {
        "CodigoParlamentar": str(id),
        "NomeCompletoParlamentar": nome,
        "DataNascimento": nascimento,
        "UfNaturalidade": uf,
    }


def Senator():
    from apps.legislature.models import Senator as modelo

    return modelo


def _fonte():
    source, _ = Source.objects.get_or_create(
        slug="senado",
        defaults={
            "name": "Senado Federal: Dados Abertos",
            "institution": "Senado Federal",
            "official_url": "https://example.org",
            "access_type": Source.AccessType.API,
        },
    )
    return source


@pytest.fixture
def run():
    dataset, _ = Dataset.objects.get_or_create(
        source=_fonte(),
        slug="senadores",
        defaults={
            "name": "Senadores em exercício",
            "url": "https://example.org/senadores",
            "format": Dataset.Format.JSON_SENADO,
            "license_basis": Dataset.LicenseBasis.OWNER_DECISION,
        },
    )
    return IngestionRun.objects.create(
        dataset=dataset,
        source_url=dataset.url,
        state=IngestionRun.State.SUCCEEDED,
        finished_at=timezone.now(),
        sha256_original=HASH,
        rows_read=81,
        rows_loaded=81,
    )


@pytest.fixture
def dataset():
    return Dataset.objects.create(
        source=_fonte(),
        slug="senadores-identidade",
        name="Identidade dos senadores (detalhe por código)",
        url="https://example.org/senador",
        format=Dataset.Format.JSON_SENADO_SENADOR,
        allowed_columns=PERMITIDAS,
    )


def senador(run, senate_id=1, **extra):
    campos = {
        "senate_id": senate_id,
        "name": "Ana do Senado",
        "party_acronym": "XYZ",
        "state": "SP",
        "ingestion_run": run,
        **extra,
    }
    return Senator().objects.create(**campos)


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
    RawRecord.objects.bulk_create([RawRecord(run=run, item_name="dados", values=v) for v in linhas])
    return run


def normalizar(*argumentos):
    saida, erro = StringIO(), StringIO()
    call_command("normalize_senado_identidade", *argumentos, stdout=saida, stderr=erro)
    return saida.getvalue() + erro.getvalue()


def normalize_latest(dataset):
    from apps.legislature import senator_identity_normalization

    return senator_identity_normalization.normalize_latest(dataset)


# --- O que a carga produz ---


def test_preenche_os_tres_campos_internos_sem_tocar_no_resto(dataset, run):
    ana = senador(run, senate_id=1, left_list_at=timezone.now())
    antes = (
        ana.name,
        ana.party_acronym,
        ana.state,
        ana.in_office,
        ana.left_list_at,
        ana.ingestion_run_id,
    )
    carga(dataset, [identidade(1)])

    normalizar()

    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == (
        "Nome Civil da Ana",
        date(1970, 5, 6),
        "SP",
    )
    assert (
        ana.name,
        ana.party_acronym,
        ana.state,
        ana.in_office,
        ana.left_list_at,
        ana.ingestion_run_id,
    ) == antes


def test_uf_vazia_grava_vazio(dataset, run):
    ana = senador(run)
    carga(dataset, [identidade(1, uf="")])

    normalizar()

    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == (
        "Nome Civil da Ana",
        date(1970, 5, 6),
        "",
    )


def test_id_sem_senador_e_ignorado_e_contado(dataset, run):
    ana = senador(run, senate_id=1)
    carga(dataset, [identidade(1), identidade(2, nome="Outro Nome Civil")])

    resultado = normalize_latest(dataset)

    assert Senator().objects.count() == 1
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
    ana = senador(run)
    carga(dataset, [identidade(1)], started_at=timezone.now() - timedelta(days=1))
    assert normalize_latest(dataset).updated == 1
    carga(
        dataset,
        [identidade(1, nome="Outro Nome Civil", nascimento="1980-12-31", uf="MG")],
    )

    resultado = normalize_latest(dataset)
    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == (
        "Outro Nome Civil",
        date(1980, 12, 31),
        "MG",
    )
    assert (resultado.updated, resultado.unmatched) == (1, 0)

    de_novo = normalize_latest(dataset)
    assert (de_novo.updated, de_novo.created, de_novo.existing, de_novo.unmatched) == (0, 0, 1, 0)


def test_uf_ausente_na_carga_seguinte_limpa_o_valor(dataset, run):
    ana = senador(
        run,
        civil_name="Nome Antigo",
        birth_date=date(1970, 5, 6),
        birth_state="SP",
    )
    carga(dataset, [identidade(1, uf="")])

    normalize_latest(dataset)

    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == (
        "Nome Civil da Ana",
        date(1970, 5, 6),
        "",
    )


def test_linha_identica_repetida_vira_uma(dataset, run):
    ana = senador(run)
    carga(dataset, [identidade(1), identidade(1)])

    resultado = normalize_latest(dataset)

    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"
    assert (resultado.unique, resultado.updated, resultado.unmatched) == (1, 1, 0)


def test_conflito_no_mesmo_id_recusa_sem_gravar_nada(dataset, run):
    ana = senador(run)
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
        ("NomeCompletoParlamentar", "Outro Nome"),
        ("DataNascimento", "1980-12-31"),
        ("UfNaturalidade", "MG"),
    ],
    ids=["nome_diferente", "data_diferente", "uf_diferente"],
)
def test_conflito_em_qualquer_campo_tambem_recusa_sem_gravar_nada(dataset, run, coluna, valor):
    ana = senador(run)
    carga(dataset, [identidade(1), {**identidade(1), coluna: valor}])

    with pytest.raises(CommandError, match="conflitantes") as erro:
        normalizar()

    assert "Nada foi gravado" in str(erro.value)
    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")


@pytest.mark.parametrize(
    ("coluna", "valor"),
    [
        ("CodigoParlamentar", "58a5"),
        ("NomeCompletoParlamentar", "VALOR-SECRETO-" * 20),
        ("DataNascimento", "04/03/1980"),
        ("UfNaturalidade", "sp"),
    ],
    ids=["codigo", "nome", "data", "uf"],
)
def test_linha_invalida_entre_validas_recusa_tudo_e_cita_so_a_coluna(dataset, run, coluna, valor):
    ana = senador(run)
    ruim = {**identidade(2), coluna: valor}
    carga(dataset, [identidade(1), ruim])

    with pytest.raises(CommandError, match="linhas inválidas") as erro:
        normalizar()

    assert coluna in str(erro.value)
    assert "VALOR-SECRETO" not in str(erro.value)
    assert "Nada foi gravado" in str(erro.value)
    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")


def test_senador_que_some_da_carga_seguinte_mantem_os_campos_e_nao_gera_lapide(dataset, run):
    ana = senador(run, senate_id=1)
    beto = senador(run, senate_id=2, name="Beto do Senado")
    carga(dataset, [identidade(1), identidade(2, nome="Nome Civil do Beto")])
    normalizar()
    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"  # controle

    # Nova carga só com o Beto, já corrigido: o limite documentado é manter o ausente.
    carga(
        dataset,
        [identidade(2, nome="Nome Civil do Beto", nascimento="1971-02-03", uf="RJ")],
    )
    resultado = normalize_latest(dataset)

    ana.refresh_from_db()
    beto.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == (
        "Nome Civil da Ana",
        date(1970, 5, 6),
        "SP",
    )
    assert (beto.civil_name, beto.birth_date, beto.birth_state) == (
        "Nome Civil do Beto",
        date(1971, 2, 3),
        "RJ",
    )
    assert not Tombstone.objects.exists()
    assert (resultado.unique, resultado.updated, resultado.unmatched) == (1, 1, 0)
    assert resultado is not None


def test_normalizar_carga_antiga_depois_de_uma_nova_e_recusada(dataset, run):
    from apps.legislature import senator_identity_normalization as normalization

    antiga = carga(
        dataset, [identidade(1, nome="Nome Antigo")], started_at=timezone.now() - timedelta(days=1)
    )
    senador(run, senate_id=1)
    carga(dataset, [identidade(1, nome="Nome Novo")], started_at=timezone.now())

    with pytest.raises(normalization.NormalizationRefused, match="mais recente"):
        normalization.normalize(antiga)

    assert Senator().objects.get().civil_name == ""


def test_arquivo_igual_escolhe_a_ultima_carga_com_linhas(dataset, run):
    from apps.legislature import senator_identity_normalization as normalization

    carga(
        dataset,
        [identidade(1, nome="Nome A")],
        started_at=timezone.now() - timedelta(hours=2),
        sha256_original="a" * 64,
    )
    segundo = carga(
        dataset,
        [identidade(1, nome="Nome B")],
        started_at=timezone.now() - timedelta(hours=1),
        sha256_original="b" * 64,
    )
    carga(
        dataset,
        [],
        rows_read=0,
        rows_loaded=0,
        started_at=timezone.now(),
        sha256_original="b" * 64,
    )
    senador(run, senate_id=1)

    assert normalization.latest_run(dataset).pk == segundo.pk
    resultado = normalization.normalize_latest(dataset)

    assert Senator().objects.get().civil_name == "Nome B"
    assert resultado.updated == 1


@pytest.mark.django_db(
    transaction=True
)  # sem a transação do pytest-django: o rollback é de verdade
def test_falha_inesperada_na_gravacao_desfaz_tudo_e_nao_vaza_o_detalhe(dataset, run, monkeypatch):
    ana = senador(run)
    carga(dataset, [identidade(1)])
    original = QuerySet.bulk_update

    def falha(self, objs, fields, *args, **kwargs):
        if self.model is Senator():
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
    senador(run)
    carga(dataset, [identidade(1, nome=f"Nome {SEGREDO}")])

    saida = normalizar()

    assert SEGREDO not in saida
    assert "linhas lidas 1" in saida
    assert "atualizados 1" in saida


def test_nao_faz_nenhuma_requisicao_de_rede(dataset, run, monkeypatch):
    def proibido(*args, **kwargs):
        raise AssertionError("o comando tentou usar a rede")

    senador(run)
    carga(dataset, [identidade(1)])
    monkeypatch.setattr(socket.socket, "connect", proibido)
    monkeypatch.setattr(socket, "create_connection", proibido)

    normalizar()

    assert Senator().objects.get().civil_name == "Nome Civil da Ana"


# --- Comando manual e `normalize_latest` ---


def test_sem_conjunto_o_comando_diz_que_nao_encontrou():
    with pytest.raises(CommandError, match="não encontrado"):
        normalizar()


def test_sem_carga_bem_sucedida_o_comando_manda_rodar_a_coleta(dataset):
    with pytest.raises(CommandError, match="rode ingest_dataset"):
        normalizar()


def test_normalize_latest_sem_carga_bem_sucedida_devolve_none(dataset):
    assert normalize_latest(dataset) is None
    IngestionRun.objects.create(
        dataset=dataset,
        source_url=dataset.url,
        state=IngestionRun.State.FAILED,
        error_code=IngestionRun.ErrorCode.DOWNLOAD,
        finished_at=timezone.now(),
    )

    assert normalize_latest(dataset) is None
    assert Senator().objects.count() == 0


def test_normalize_latest_reaplica_para_senador_que_chegou_depois(dataset, run):
    carga(dataset, [identidade(1)])

    sem_senador = normalize_latest(dataset)
    assert (sem_senador.updated, sem_senador.existing, sem_senador.unmatched) == (0, 0, 1)
    assert Senator().objects.count() == 0

    ana = senador(run, senate_id=1)
    resultado = normalize_latest(dataset)
    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"
    assert (resultado.updated, resultado.existing, resultado.unmatched) == (1, 1, 0)

    de_novo = normalize_latest(dataset)
    assert de_novo is not None
    assert (de_novo.updated, de_novo.existing) == (0, 1)


def test_normalize_latest_com_bruto_invalido_levanta_a_excecao_base_sem_valores(dataset):
    from apps.sources.normalization import NormalizationRefused

    carga(dataset, [identidade(1, nome="VALOR-SECRETO-" * 20)])

    with pytest.raises(NormalizationRefused) as erro:
        normalize_latest(dataset)

    assert "NomeCompletoParlamentar" in str(erro.value)
    assert "VALOR-SECRETO" not in str(erro.value)
