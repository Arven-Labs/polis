"""Normalização de `camara/deputados-identidade` nos campos internos de `Deputy` (ADR 0047).

Dados sintéticos com os formatos medidos em 2026-12-24 (`project/fontes/camara.md`): 7.891 linhas,
`uri` com id no fim, `nomeCivil` em todas, `dataNascimento` em `aaaa-mm-dd` (884 vazias) e
`ufNascimento` em `[A-Z]{2}` (965 vazias; 1 código fora das 27 UFs em 6 linhas).

Regras: lê a carga íntegra mais recente (bem-sucedida, inclusive vazia/só-cabeçalho; falha e
arquivo igual não retiram), sem rede; linha inválida ou conflito não grava nada; só toca em
`civil_name`, `birth_date` e `birth_state` de `Deputy`; id sem deputado é ignorado e contado;
reaplica a carga a cada chamada (idempotente) para alcançar deputado que chegou depois; chave que
some de carga íntegra é retirada (campos limpos, ligações parlamentar × pessoa apagadas, bruto
apagado e lápide), com disjuntor.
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


def normalizar(*argumentos):
    saida, erro = StringIO(), StringIO()
    call_command("normalize_camara_identidade", *argumentos, stdout=saida, stderr=erro)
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


# --- Retirada pela fonte e lápide (ADR 0005, decisão 9) ---


def test_chave_ausente_de_carga_integra_limpa_os_campos_deixa_deputado_e_lapide(dataset, run):
    ana = deputado(run, camara_id=1, legislatura=57)
    beto = deputado(run, camara_id=2, legislatura=57)
    carga(dataset, [identidade(1), identidade(2)])
    normalizar()
    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"  # controle

    segunda = carga(dataset, [identidade(2)])
    resultado = normalize_latest(dataset)

    ana.refresh_from_db()
    beto.refresh_from_db()
    assert Deputy().objects.count() == 2  # o Deputy não é apagado (ADR 0027)
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")
    assert beto.civil_name == "Nome Civil da Ana"
    assert (resultado.retired, resultado.updated) == (1, 0)
    lapide = Tombstone.objects.get()
    assert lapide.dataset_id == dataset.pk
    assert (lapide.source_key, lapide.retired_in_run_id, lapide.reinstated_at) == (
        "1",
        segunda.pk,
        None,
    )


def test_retirada_apaga_o_bruto_das_cargas_retidas_so_do_id(dataset, run):
    deputado(run, camara_id=1)
    deputado(run, camara_id=2)
    primeira = carga(dataset, [identidade(1), identidade(2)])
    normalizar()
    segunda = carga(dataset, [identidade(2)])

    normalizar()

    assert list(RawRecord.objects.filter(run=primeira).values_list("values__uri", flat=True)) == [
        f"{PREFIXO}2"
    ]
    assert list(RawRecord.objects.filter(run=segunda).values_list("values__uri", flat=True)) == [
        f"{PREFIXO}2"
    ]


def test_normalizar_de_novo_a_mesma_carga_nao_duplica_a_lapide(dataset, run):
    deputado(run, camara_id=1)
    deputado(run, camara_id=2)
    carga(dataset, [identidade(1), identidade(2)])
    normalizar()
    carga(dataset, [identidade(2)])
    normalizar()

    normalizar()

    assert Tombstone.objects.count() == 1


def test_chave_que_reaparece_reativa_a_lapide_e_volta_a_preencher(dataset, run):
    ana = deputado(run, camara_id=1)
    carga(dataset, [identidade(1)])
    normalizar()
    carga(dataset, [identidade(2)])
    normalizar()
    ana.refresh_from_db()
    assert ana.civil_name == ""
    assert Tombstone.objects.get(source_key="1").reinstated_at is None  # controle

    carga(dataset, [identidade(1, nascimento="1990-12-31", uf="MG")])
    normalizar()

    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == (
        "Nome Civil da Ana",
        date(1990, 12, 31),
        "MG",
    )
    assert Tombstone.objects.get(source_key="1").reinstated_at is not None


def test_retirar_de_novo_depois_de_reativar_torna_a_lapide_ativa(dataset, run):
    deputado(run, camara_id=1)
    carga(dataset, [identidade(1)])
    normalizar()
    carga(dataset, [identidade(2)])
    normalizar()
    carga(dataset, [identidade(1), identidade(2)])
    normalizar()
    quarta = carga(dataset, [identidade(2)])

    normalizar()

    lapide = Tombstone.objects.get(source_key="1")
    assert lapide.reinstated_at is None
    assert lapide.retired_in_run_id == quarta.pk


def test_retirada_de_chave_sem_deputado_apaga_o_bruto_e_deixa_lapide(dataset, run):
    ana = deputado(run, camara_id=1)
    primeira = carga(dataset, [identidade(1), identidade(2)])
    normalizar()
    assert RawRecord.objects.filter(run=primeira).count() == 2  # controle

    carga(dataset, [identidade(1)])
    resultado = normalize_latest(dataset)

    assert (resultado.retired, resultado.unmatched) == (1, 0)
    assert list(RawRecord.objects.filter(run=primeira).values_list("values__uri", flat=True)) == [
        f"{PREFIXO}1"
    ]
    assert Tombstone.objects.get(source_key="2").dataset_id == dataset.pk
    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"


@pytest.mark.parametrize("chave", ["01", " 1", "+1", "١", "9999999999"])
def test_lapide_com_chave_malformada_nao_limpa_deputado_nem_bruto(dataset, run, chave):
    from django.core.management import call_command

    ana = deputado(run, camara_id=1)
    primeira = carga(dataset, [identidade(1)])
    normalizar()
    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"  # controle
    Tombstone.objects.create(dataset=dataset, source_key=chave, retired_in_run=primeira)

    saida = StringIO()
    call_command("apply_tombstones", stdout=saida, stderr=saida)

    assert (
        "camara/deputados-identidade: lápides ativas 1, deputados limpos 0, "
        "linhas brutas apagadas 0, ligações apagadas 0." in saida.getvalue()
    )
    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"
    assert RawRecord.objects.filter(run__dataset=dataset).count() == 1

    Tombstone.objects.create(dataset=dataset, source_key="1", retired_in_run=primeira)
    saida = StringIO()
    call_command("apply_tombstones", stdout=saida, stderr=saida)
    assert "deputados limpos 1, linhas brutas apagadas 1, ligações apagadas 0." in saida.getvalue()
    ana.refresh_from_db()
    assert ana.civil_name == ""
    assert RawRecord.objects.filter(run__dataset=dataset).count() == 0


def test_arquivo_integro_so_cabecalho_retira_tudo(dataset, run):
    deputado(run, camara_id=1)
    deputado(run, camara_id=2)
    carga(dataset, [identidade(1), identidade(2)])
    normalizar()
    vazia = carga(dataset, [], rows_read=0, rows_loaded=0, sha256_original="b" * 64)

    resultado = normalize_latest(dataset)

    assert (resultado.rows_read, resultado.retired, resultado.updated) == (0, 2, 0)
    assert set(Tombstone.objects.values_list("source_key", flat=True)) == {"1", "2"}
    assert Tombstone.objects.filter(retired_in_run=vazia).count() == 2
    assert not Deputy().objects.exclude(civil_name="").exists()
    assert not RawRecord.objects.filter(run__dataset=dataset).exists()


def test_disjuntor_recusa_retiradas_acima_do_limite_e_aceitar_libera(dataset, run):
    from apps.sources.normalization import NormalizationRefused

    for camara_id in range(1, 23):
        deputado(run, camara_id=camara_id)
    carga(dataset, [identidade(camara_id) for camara_id in range(1, 23)])
    normalizar()
    carga(dataset, [identidade(1)])

    with pytest.raises(NormalizationRefused) as erro:
        normalize_latest(dataset)
    assert "21" in str(erro.value) and "--aceitar-retiradas" in str(erro.value)
    assert Tombstone.objects.count() == 0
    assert Deputy().objects.exclude(civil_name="").count() == 22

    with pytest.raises(CommandError, match="limite 20"):
        normalizar()
    assert Tombstone.objects.count() == 0

    saida = normalizar("--aceitar-retiradas")
    assert "retirados 21" in saida
    assert Tombstone.objects.count() == 21
    assert Deputy().objects.exclude(civil_name="").count() == 1


def test_linha_invalida_com_chave_sumida_nao_retira_nada(dataset, run):
    deputado(run, camara_id=1)
    carga(dataset, [identidade(1)])
    normalizar()
    carga(dataset, [{**identidade(2), "ufNascimento": "sp"}])

    with pytest.raises(CommandError, match="linhas inválidas"):
        normalizar()

    assert not Tombstone.objects.exists()
    assert Deputy().objects.get().civil_name == "Nome Civil da Ana"


def test_limite_exato_de_vinte_passa(dataset, run):
    for camara_id in range(1, 22):
        deputado(run, camara_id=camara_id)
    carga(dataset, [identidade(camara_id) for camara_id in range(1, 22)])
    normalizar()
    carga(dataset, [identidade(1)])

    resultado = normalize_latest(dataset)

    assert resultado.retired == 20
    assert Tombstone.objects.count() == 20
    assert Deputy().objects.exclude(civil_name="").count() == 1


@pytest.mark.parametrize(("retiradas", "passa"), [(25, True), (26, False)])
def test_limite_de_um_por_cento_acima_do_piso(dataset, monkeypatch, retiradas, passa):
    from apps.legislature import deputy_identity_retirement as retirement

    stored = {str(i) for i in range(1, 2501)}
    missing = {str(i) for i in range(1, retiradas + 1)}
    presente = stored - missing
    monkeypatch.setattr(retirement, "stored_keys", lambda _dataset: stored)

    if passa:
        assert retirement.plan(dataset, presente, False) == missing
        return
    with pytest.raises(retirement.RetirementsHeld, match="26 deputados sumiram") as erro:
        retirement.plan(dataset, presente, False)
    assert "limite 25" in str(erro.value)


def test_apply_tombstones_nao_limpa_chave_reativada(dataset, run):
    from django.core.management import call_command

    ana = deputado(run, camara_id=1)
    carga(dataset, [identidade(1)])
    normalizar()
    carga(dataset, [identidade(2)])
    normalizar()
    carga(dataset, [identidade(1, nome="Nome Reaparecido")])
    normalizar()

    saida = StringIO()
    call_command("apply_tombstones", stdout=saida, stderr=saida)

    ana.refresh_from_db()
    assert ana.civil_name == "Nome Reaparecido"
    assert RawRecord.objects.filter(run__dataset=dataset, values__uri=f"{PREFIXO}1").exists()
    assert (
        "camara/deputados-identidade: lápides ativas 1, deputados limpos 0, "
        "linhas brutas apagadas 0, ligações apagadas 0." in saida.getvalue()
    )


def test_arquivo_igual_escolhe_a_ultima_carga_com_linhas_e_nao_a_mais_antiga(dataset, run):
    from apps.legislature import deputy_identity_normalization as normalization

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
    ana = deputado(run, camara_id=1)

    assert normalization.latest_run(dataset).pk == segundo.pk
    resultado = normalization.normalize_latest(dataset)

    ana.refresh_from_db()
    assert ana.civil_name == "Nome B"
    assert (resultado.retired, resultado.updated) == (0, 1)
    assert not Tombstone.objects.exists()


def test_bruto_de_execucao_em_andamento_nao_entra_nas_chaves_entregues(dataset, run):
    from apps.legislature import deputy_identity_retirement as retirement

    deputado(run, camara_id=1)
    carga(dataset, [identidade(1)])
    normalizar()
    em_andamento = IngestionRun.objects.create(dataset=dataset, source_url=dataset.url)
    RawRecord.objects.create(run=em_andamento, item_name="deputados.csv", values=identidade(999))

    assert "999" not in retirement.stored_keys(dataset)
    normalize_latest(dataset)
    assert not Tombstone.objects.exists()


def test_normalizar_carga_antiga_depois_de_uma_nova_e_recusada(dataset, run):
    from apps.legislature import deputy_identity_normalization as normalization

    antiga = carga(
        dataset, [identidade(1, nome="Nome Antigo")], started_at=timezone.now() - timedelta(days=1)
    )
    deputado(run, camara_id=1)
    carga(dataset, [identidade(1, nome="Nome Novo")], started_at=timezone.now())

    with pytest.raises(normalization.NormalizationRefused, match="mais recente"):
        normalization.normalize(antiga)

    assert Deputy().objects.get().civil_name == ""
    assert not Tombstone.objects.exists()


def test_apply_tombstones_reaplica_a_retirada_depois_de_restore(dataset, run):
    from django.core.management import call_command

    ana = deputado(run, camara_id=1)
    primeira = carga(dataset, [identidade(1)])
    normalizar()
    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"  # controle
    carga(dataset, [identidade(2)])
    normalizar()
    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")
    # Simula um backup antigo restaurado: os campos e a linha bruta da chave voltam.
    Deputy().objects.filter(pk=ana.pk).update(
        civil_name="Nome Civil da Ana", birth_date=date(1980, 3, 4), birth_state="SP"
    )
    RawRecord.objects.create(run=primeira, item_name="deputados.csv", values=identidade(1))

    saida = StringIO()
    call_command("apply_tombstones", stdout=saida, stderr=saida)

    texto = saida.getvalue()
    assert (
        "camara/deputados-identidade: lápides ativas 1, deputados limpos 1, "
        "linhas brutas apagadas 1, ligações apagadas 0." in texto
    )
    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")
    assert not RawRecord.objects.filter(run=primeira).exists()

    de_novo = StringIO()
    call_command("apply_tombstones", stdout=de_novo, stderr=de_novo)
    assert (
        "camara/deputados-identidade: lápides ativas 1, deputados limpos 0, "
        "linhas brutas apagadas 0, ligações apagadas 0." in de_novo.getvalue()
    )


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
    assert resultado.retired == 0
    assert not Tombstone.objects.exists()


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


def _ligar_deputado(parlamentar, pessoa_id=1):
    from apps.elections.models import Person
    from apps.legislature.models import ParliamentarianPersonLink

    pessoa, _ = Person.objects.get_or_create(
        cycle_year=2026,
        tse_candidate_id=pessoa_id,
        defaults={
            "public_name": "Ana da Urna",
            "civil_name": "Nome Civil da Ana",
            "birth_date": date(1980, 3, 4),
            "birth_state": "SP",
        },
    )
    return ParliamentarianPersonLink.objects.create(
        person=pessoa,
        deputy=parlamentar,
        matched_name="NOME CIVIL DA ANA",
        matched_birth_date=date(1980, 3, 4),
        parliamentarian_birth_state="SP",
        person_birth_state="SP",
    )


def test_retirada_pela_camara_apaga_as_ligacoes_do_deputado_retirado(dataset, run):
    from apps.legislature.models import ParliamentarianPersonLink

    ana = deputado(run, camara_id=1)
    beto = deputado(run, camara_id=2)
    carga(dataset, [identidade(1), identidade(2, nome="Nome Civil do Beto")])
    normalizar()
    ana.refresh_from_db()
    assert ana.civil_name == "Nome Civil da Ana"  # controle
    link_ana = _ligar_deputado(ana, pessoa_id=1)
    link_beto = _ligar_deputado(beto, pessoa_id=2)

    carga(dataset, [identidade(2, nome="Nome Civil do Beto")])
    normalizar()

    ana.refresh_from_db()
    assert (ana.civil_name, ana.birth_date, ana.birth_state) == ("", None, "")
    assert not ParliamentarianPersonLink.objects.filter(pk=link_ana.pk).exists()
    assert ParliamentarianPersonLink.objects.filter(pk=link_beto.pk).exists()


def test_apply_tombstones_apaga_ligacao_restaurada_com_a_identidade(dataset, run):
    from apps.legislature.models import ParliamentarianPersonLink

    ana = deputado(run, camara_id=1)
    carga(dataset, [identidade(1)])
    normalizar()
    link = _ligar_deputado(ana)
    carga(dataset, [identidade(2)])
    normalizar()
    assert not ParliamentarianPersonLink.objects.filter(pk=link.pk).exists()

    Deputy().objects.filter(pk=ana.pk).update(
        civil_name="Nome Civil da Ana", birth_date=date(1980, 3, 4), birth_state="SP"
    )
    restaurada = _ligar_deputado(ana)
    saida = StringIO()
    call_command("apply_tombstones", stdout=saida, stderr=saida)

    texto = saida.getvalue()
    assert "deputados limpos 1, linhas brutas apagadas 0, ligações apagadas 1." in texto
    assert not ParliamentarianPersonLink.objects.filter(pk=restaurada.pk).exists()

    de_novo = StringIO()
    call_command("apply_tombstones", stdout=de_novo, stderr=de_novo)
    assert (
        "camara/deputados-identidade: lápides ativas 1, deputados limpos 0, "
        "linhas brutas apagadas 0, ligações apagadas 0." in de_novo.getvalue()
    )
