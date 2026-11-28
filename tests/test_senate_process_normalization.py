"""Normalização de `senado/processos` em `SenateProcess` (ADR 0036, molde do ADR 0029). Sintético.

Regras: lê a carga mais recente que gravou linhas, sem rede; linha inválida ou conflito não gravam
nada; upsert pelo `id` do processo, nunca apaga (processo que saiu das votações da janela
continua); linhas idênticas viram uma. As mensagens de erro citam só nomes de coluna e contagens.
"""

from datetime import date, datetime
from io import StringIO
from zoneinfo import ZoneInfo

import pytest
from django.conf import settings
from django.core.management import CommandError, call_command
from django.utils import timezone
from django.utils.module_loading import import_string

from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

pytestmark = pytest.mark.django_db

HASH = "a" * 64
SEGREDO = "valor-de-linha-que-nao-pode-vazar"
COLUNAS = [
    "id",
    "codigoMateria",
    "identificacao",
    "ementa",
    "tipoDocumento",
    "dataApresentacao",
    "situacaoAtual",
    "dataSituacaoAtual",
    "dataUltimaAtualizacao",
    "urlDocumento",
]


def linha(i, **extra):
    base = {
        "id": str(i),
        "codigoMateria": str(7000 + i),
        "identificacao": f"PL {i}/2026",
        "ementa": "Dispõe sobre algo.",
        "tipoDocumento": "Projeto de Lei Ordinária",
        "dataApresentacao": "2026-03-01",
        "situacaoAtual": "EM TRAMITAÇÃO",
        "dataSituacaoAtual": "2026-05-01",
        "dataUltimaAtualizacao": "2026-05-02T10:00:00.123",
        "urlDocumento": f"https://legis.example.org/documento/{i}",
    }
    return {**base, **extra}


def modelo():
    """O modelo, importado só ao usar: cada teste falha por si, não a coleta."""
    from apps.legislature.models import SenateProcess

    return SenateProcess


def gravado(i):
    return modelo().objects.get(process_id=i)


@pytest.fixture
def dataset():
    fonte = Source.objects.create(
        slug="senado",
        name="Senado Federal: Dados Abertos",
        institution="Senado Federal",
        official_url="https://example.org",
        access_type=Source.AccessType.API,
    )
    return Dataset.objects.create(
        source=fonte,
        slug="processos",
        name="Processos do Senado",
        url="https://example.org/processo.json",
        format=Dataset.Format.JSON_SENADO_PROCESS,
        allowed_columns=COLUNAS,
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
    RawRecord.objects.bulk_create([RawRecord(run=run, item_name="dados", values=v) for v in linhas])
    return run


def normalizar():
    saida = StringIO()
    call_command("normalize_senado_processos", stdout=saida, stderr=saida)
    return saida.getvalue()


def normalizar_run(run):
    from apps.legislature import senate_process_normalization as normalizacao

    return normalizacao.normalize(run)


def recusa(run):
    from apps.legislature import senate_process_normalization as normalizacao

    with pytest.raises(normalizacao.NormalizationRefused) as erro:
        normalizacao.normalize(run)
    return str(erro.value)


# --- caminho feliz -----------------------------------------------------------------------------


def test_dois_processos_criam_duas_linhas_com_os_campos_certos(dataset):
    resultado = normalizar_run(carga(dataset, [linha(1), linha(2)]))

    assert (resultado.rows_read, resultado.unique, resultado.created, resultado.existing) == (
        2,
        2,
        2,
        0,
    )
    processo = gravado(1)
    assert processo.matter_id == 7001
    assert processo.identification == "PL 1/2026"
    assert processo.summary == "Dispõe sobre algo."
    assert processo.document_type == "Projeto de Lei Ordinária"
    assert processo.presented_on == date(2026, 3, 1)
    assert processo.situation == "EM TRAMITAÇÃO"
    assert processo.situation_on == date(2026, 5, 1)
    assert processo.updated_at_source == datetime(
        2026, 5, 2, 10, 0, 0, 123000, tzinfo=ZoneInfo("America/Sao_Paulo")
    )
    assert processo.document_url == "https://legis.example.org/documento/1"


def test_colunas_opcionais_vazias_ficam_vazias_ou_nulas(dataset):
    vazias = {
        "situacaoAtual": "",
        "dataSituacaoAtual": "",
        "dataUltimaAtualizacao": "",
        "urlDocumento": "",
    }
    normalizar_run(carga(dataset, [linha(1, **vazias)]))

    processo = gravado(1)
    assert (processo.situation, processo.document_url) == ("", "")
    assert (processo.situation_on, processo.updated_at_source) == (None, None)


def test_linhas_identicas_viram_uma(dataset):
    resultado = normalizar_run(carga(dataset, [linha(1), linha(1), linha(2)]))

    assert (resultado.rows_read, resultado.unique, resultado.created) == (3, 2, 2)
    assert modelo().objects.count() == 2


def test_mais_de_mil_processos_sao_gravados_em_lotes_sem_perder_nenhum(dataset):
    resultado = normalizar_run(carga(dataset, [linha(i) for i in range(1, 1002)]))

    assert (resultado.unique, resultado.created) == (1001, 1001)
    assert modelo().objects.count() == 1001


def test_cada_linha_aponta_para_a_execucao_que_a_gravou(dataset):
    run = carga(dataset, [linha(1)])
    normalizar_run(run)
    assert gravado(1).ingestion_run_id == run.pk


# --- idempotência e "nunca apaga" ---------------------------------------------------------------


def test_segunda_carga_atualiza_o_que_mudou_sem_duplicar(dataset):
    normalizar_run(carga(dataset, [linha(1), linha(2)]))
    segunda = carga(dataset, [linha(1, situacaoAtual="APROVADA"), linha(2)])

    resultado = normalizar_run(segunda)

    assert (resultado.created, resultado.existing) == (0, 2)
    assert modelo().objects.count() == 2
    assert gravado(1).situation == "APROVADA"
    assert gravado(1).ingestion_run_id == segunda.pk


def test_segunda_carga_atualiza_todos_os_campos_que_a_fonte_pode_corrigir(dataset):
    normalizar_run(carga(dataset, [linha(1)]))
    corrigida = linha(
        1,
        codigoMateria="9999",
        identificacao="PL 1/2026 - corrigida",
        ementa="Ementa corrigida.",
        tipoDocumento="Requerimento",
        dataApresentacao="2026-04-02",
        situacaoAtual="ARQUIVADA",
        dataSituacaoAtual="2026-06-03",
        dataUltimaAtualizacao="2026-06-04T08:30:15.5",
        urlDocumento="https://legis.example.org/documento/outro",
    )

    normalizar_run(carga(dataset, [corrigida]))

    processo = gravado(1)
    assert processo.matter_id == 9999
    assert processo.identification == "PL 1/2026 - corrigida"
    assert processo.summary == "Ementa corrigida."
    assert processo.document_type == "Requerimento"
    assert processo.presented_on == date(2026, 4, 2)
    assert processo.situation == "ARQUIVADA"
    assert processo.situation_on == date(2026, 6, 3)
    assert processo.updated_at_source == datetime(
        2026, 6, 4, 8, 30, 15, 500000, tzinfo=ZoneInfo("America/Sao_Paulo")
    )
    assert processo.document_url == "https://legis.example.org/documento/outro"


def test_processo_que_saiu_da_carga_nao_e_apagado(dataset):
    normalizar_run(carga(dataset, [linha(1), linha(2)]))
    normalizar_run(carga(dataset, [linha(2)]))

    assert sorted(modelo().objects.values_list("process_id", flat=True)) == [1, 2]
    assert gravado(1).ingestion_run_id != gravado(2).ingestion_run_id


def test_a_mesma_carga_normalizada_duas_vezes_nao_cria_nada(dataset):
    run = carga(dataset, [linha(1), linha(2)])
    normalizar_run(run)
    resultado = normalizar_run(run)

    assert (resultado.created, resultado.existing) == (0, 2)


# --- falha fechada -----------------------------------------------------------------------------


def test_linha_invalida_nao_grava_nada_e_a_mensagem_cita_so_a_coluna(dataset):
    run = carga(dataset, [linha(1), linha(2, identificacao=SEGREDO * 5), linha(3, id="0")])

    mensagem = recusa(run)

    assert "linhas inválidas: 2" in mensagem
    assert "identificacao (1)" in mensagem and "id (1)" in mensagem
    assert SEGREDO not in mensagem
    assert modelo().objects.count() == 0


def test_mesma_chave_com_dados_diferentes_e_conflito_e_nao_grava_nada(dataset):
    run = carga(dataset, [linha(1), linha(1, situacaoAtual=SEGREDO), linha(2)])

    mensagem = recusa(run)

    assert "conflitantes" in mensagem and "processos: 1" in mensagem
    assert SEGREDO not in mensagem
    assert modelo().objects.count() == 0


def test_recusa_nao_desfaz_o_que_ja_estava_gravado(dataset):
    normalizar_run(carga(dataset, [linha(1)]))
    recusa(carga(dataset, [linha(1, situacaoAtual="NOVA"), linha(2, id="0")]))

    assert modelo().objects.count() == 1
    assert gravado(1).situation == "EM TRAMITAÇÃO"


# --- o passo do agendador ----------------------------------------------------------------------


def normalizar_ultima(dataset):
    from apps.legislature import senate_process_normalization as normalizacao

    return normalizacao.normalize_latest(dataset)


def test_sem_carga_com_linhas_nao_ha_o_que_normalizar(dataset):
    assert normalizar_ultima(dataset) is None
    carga(dataset, [], rows_loaded=0)
    assert normalizar_ultima(dataset) is None


def test_normaliza_a_carga_mais_recente_e_depois_diz_que_nao_ha_mais(dataset):
    carga(dataset, [linha(1)])
    carga(dataset, [linha(2)])

    resultado = normalizar_ultima(dataset)

    assert resultado.created == 1
    assert sorted(modelo().objects.values_list("process_id", flat=True)) == [2]
    assert normalizar_ultima(dataset) is None


def test_carga_falhada_nao_e_a_mais_recente(dataset):
    carga(dataset, [linha(1)])
    carga(
        dataset,
        [linha(9)],
        state=IngestionRun.State.FAILED,
        error_code=IngestionRun.ErrorCode.MALFORMED_ROW,
        sha256_original="",
    )

    normalizar_ultima(dataset)

    assert sorted(modelo().objects.values_list("process_id", flat=True)) == [1]


def test_carga_de_outro_conjunto_nao_e_lida(dataset):
    carga(dataset, [linha(1)])
    outro = Dataset.objects.create(
        source=dataset.source,
        slug="votacoes",
        name="Votações do Senado",
        url="https://example.org/votacao.json",
        format=Dataset.Format.JSON_SENADO_VOTACOES,
        allowed_columns=["idProcesso"],
    )
    carga(outro, [linha(5)])

    normalizar_ultima(dataset)

    assert sorted(modelo().objects.values_list("process_id", flat=True)) == [1]


def test_o_agendador_normaliza_os_processos_do_senado_depois_da_coleta():
    caminho = "apps.legislature.senate_process_normalization.normalize_latest"
    assert settings.NORMALIZERS["senado/processos"] == caminho
    assert callable(import_string(caminho))


# --- o comando ---------------------------------------------------------------------------------


def test_o_comando_normaliza_e_conta(dataset):
    carga(dataset, [linha(1), linha(2)])

    saida = normalizar()

    assert "linhas lidas 2" in saida and "criados 2" in saida
    assert modelo().objects.count() == 2


def test_o_comando_sem_conjunto_ou_sem_carga_diz_o_que_falta(dataset):
    with pytest.raises(CommandError, match="Nenhuma carga"):
        normalizar()
    dataset.delete()
    with pytest.raises(CommandError, match="não encontrado"):
        normalizar()


def test_o_comando_recusa_sem_vazar_o_valor_e_sem_gravar(dataset):
    carga(dataset, [linha(1, identificacao=SEGREDO * 5)])

    with pytest.raises(CommandError) as erro:
        normalizar()

    assert "identificacao" in str(erro.value) and SEGREDO not in str(erro.value)
    assert modelo().objects.count() == 0
