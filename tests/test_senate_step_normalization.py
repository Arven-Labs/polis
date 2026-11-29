"""Normalização de `senado/informes` em `SenateProcessStep` (ADR 0037, molde do ADR 0036).

Dados sintéticos.

Regras: lê a carga mais recente que gravou linhas, sem rede; linha inválida ou conflito não gravam
nada; upsert por (processo, informe), nunca apaga; linhas idênticas viram uma. O resultado conta
`updated` (já existia e mudou) e `missing` (informe do banco, de processo desta carga, que a carga
não traz). As mensagens de erro citam só nomes de coluna e contagens.
"""

from datetime import UTC, datetime
from io import StringIO
from zoneinfo import ZoneInfo

import pytest
from django.conf import settings
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.module_loading import import_string

from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

pytestmark = pytest.mark.django_db

BRASILIA = ZoneInfo("America/Sao_Paulo")
HASH = "a" * 64
SEGREDO = "valor-de-linha-que-nao-pode-vazar"
COLUNAS = ["processo", "id", "data", "colegiado_sigla", "ente_sigla", "situacao_sigla"]


def linha(processo, informe, **extra):
    base = {
        "processo": str(processo),
        "id": str(informe),
        "data": "2026-03-05 14:30:00",
        "colegiado_sigla": "CCJ",
        "ente_sigla": "SLSF",
        "situacao_sigla": "APRCD(DT)",
    }
    return {**base, **extra}


def modelo():
    """O modelo, importado só ao usar: cada teste falha por si."""
    from apps.legislature.models import SenateProcessStep

    return SenateProcessStep


def gravado(processo, informe):
    return modelo().objects.get(process_id=processo, step_id=informe)


def chaves():
    return sorted(modelo().objects.values_list("process_id", "step_id"))


@pytest.fixture
def dataset():
    fonte = Source.objects.create(
        slug="senado",
        name="Senado Federal: Dados Abertos",
        institution="Senado Federal",
        official_url="https://example.org",
        access_type=Source.AccessType.API,
    )
    # Formato JSON genérico: a normalização lê o bruto e não olha o formato.
    return Dataset.objects.create(
        source=fonte,
        slug="informes",
        name="Informes dos processos do Senado",
        url="https://example.org/processo.json",
        format=Dataset.Format.JSON,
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
    call_command("normalize_senado_informes", stdout=saida, stderr=saida)
    return saida.getvalue()


def normalizar_run(run):
    from apps.legislature import senate_step_normalization as normalizacao

    return normalizacao.normalize(run)


def recusa(run):
    from apps.legislature import senate_step_normalization as normalizacao

    with pytest.raises(normalizacao.NormalizationRefused) as erro:
        normalizacao.normalize(run)
    return str(erro.value)


def contagens(resultado):
    return (
        resultado.rows_read,
        resultado.unique,
        resultado.created,
        resultado.existing,
        resultado.updated,
        resultado.missing,
    )


# --- caminho feliz -----------------------------------------------------------------------------


def test_dois_informes_criam_duas_linhas_com_os_campos_certos(dataset):
    resultado = normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2, ente_sigla="Mesa")]))

    assert contagens(resultado) == (2, 2, 2, 0, 0, 0)
    informe = gravado(10, 1)
    assert informe.occurred_at == datetime(2026, 3, 5, 14, 30, 0, tzinfo=BRASILIA)
    assert informe.collegiate_acronym == "CCJ"
    assert informe.entity_acronym == "SLSF"
    assert informe.situation_acronym == "APRCD(DT)"
    assert gravado(10, 2).entity_acronym == "Mesa"


def test_colunas_opcionais_vazias_ficam_em_branco(dataset):
    normalizar_run(carga(dataset, [linha(10, 1, colegiado_sigla="", situacao_sigla="")]))

    informe = gravado(10, 1)
    assert (informe.collegiate_acronym, informe.situation_acronym) == ("", "")


def test_o_mesmo_codigo_de_informe_em_dois_processos_gera_duas_linhas(dataset):
    resultado = normalizar_run(
        carga(dataset, [linha(10, 1), linha(20, 1, ente_sigla="Mesa"), linha(10, 2)])
    )

    assert contagens(resultado) == (3, 3, 3, 0, 0, 0)
    assert chaves() == [(10, 1), (10, 2), (20, 1)]
    assert gravado(20, 1).entity_acronym == "Mesa"
    assert gravado(10, 1).entity_acronym == "SLSF"


def test_linhas_identicas_viram_uma(dataset):
    resultado = normalizar_run(carga(dataset, [linha(10, 1), linha(10, 1), linha(10, 2)]))

    assert contagens(resultado) == (3, 2, 2, 0, 0, 0)
    assert modelo().objects.count() == 2


def test_mais_de_mil_informes_sao_gravados_em_lotes_sem_perder_nenhum(dataset):
    resultado = normalizar_run(carga(dataset, [linha(10, i) for i in range(1, 1002)]))

    assert (resultado.unique, resultado.created) == (1001, 1001)
    assert modelo().objects.count() == 1001


def test_cada_linha_aponta_para_a_execucao_que_a_gravou(dataset):
    run = carga(dataset, [linha(10, 1)])
    normalizar_run(run)
    assert gravado(10, 1).ingestion_run_id == run.pk


# --- idempotência, atualização e "nunca apaga" ----------------------------------------------------


def test_a_mesma_carga_normalizada_duas_vezes_nao_cria_nem_atualiza_nada(dataset):
    run = carga(dataset, [linha(10, 1), linha(10, 2)])
    normalizar_run(run)
    resultado = normalizar_run(run)

    assert contagens(resultado) == (2, 2, 0, 2, 0, 0)
    assert modelo().objects.count() == 2


def test_segunda_carga_com_o_mesmo_conteudo_nao_conta_como_atualizada(dataset):
    normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2)]))
    segunda = carga(dataset, [linha(10, 1), linha(10, 2)])

    resultado = normalizar_run(segunda)

    assert contagens(resultado) == (2, 2, 0, 2, 0, 0)
    assert gravado(10, 1).ingestion_run_id == segunda.pk


def test_mudar_a_sigla_entre_cargas_atualiza_e_conta_so_o_que_mudou(dataset):
    normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2)]))
    segunda = carga(dataset, [linha(10, 1, situacao_sigla="ARQUIVADA"), linha(10, 2)])

    resultado = normalizar_run(segunda)

    assert contagens(resultado) == (2, 2, 0, 2, 1, 0)
    assert modelo().objects.count() == 2
    assert gravado(10, 1).situation_acronym == "ARQUIVADA"
    assert gravado(10, 1).ingestion_run_id == segunda.pk
    assert gravado(10, 2).situation_acronym == "APRCD(DT)"


def test_segunda_carga_atualiza_todos_os_campos_que_a_fonte_pode_corrigir(dataset):
    normalizar_run(carga(dataset, [linha(10, 1)]))
    corrigida = linha(
        10,
        1,
        data="2026-04-06 08:15:45",
        colegiado_sigla="Plenário",
        ente_sigla="AUDIÊNCIA",
        situacao_sigla="",
    )

    resultado = normalizar_run(carga(dataset, [corrigida]))

    assert resultado.updated == 1
    informe = gravado(10, 1)
    assert informe.occurred_at == datetime(2026, 4, 6, 8, 15, 45, tzinfo=BRASILIA)
    assert informe.collegiate_acronym == "Plenário"
    assert informe.entity_acronym == "AUDIÊNCIA"
    assert informe.situation_acronym == ""


def test_informe_que_sumiu_da_resposta_de_um_processo_da_carga_e_contado_e_nao_apagado(dataset):
    normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2), linha(20, 7)]))

    resultado = normalizar_run(carga(dataset, [linha(10, 1)]))

    assert contagens(resultado) == (1, 1, 0, 1, 0, 1)
    assert chaves() == [(10, 1), (10, 2), (20, 7)]


def test_informe_de_processo_que_nem_aparece_na_carga_nao_conta_como_sumido(dataset):
    normalizar_run(carga(dataset, [linha(10, 1), linha(20, 7), linha(20, 8)]))

    resultado = normalizar_run(carga(dataset, [linha(10, 1)]))

    assert resultado.missing == 0
    assert chaves() == [(10, 1), (20, 7), (20, 8)]


def test_sumido_e_atualizado_e_criado_juntos_na_mesma_carga(dataset):
    normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2), linha(10, 3), linha(20, 7)]))
    segunda = carga(dataset, [linha(10, 1, ente_sigla="Mesa"), linha(10, 3), linha(10, 4)])

    resultado = normalizar_run(segunda)

    assert contagens(resultado) == (3, 3, 1, 2, 1, 1)
    assert chaves() == [(10, 1), (10, 2), (10, 3), (10, 4), (20, 7)]


def test_informe_que_voltou_depois_de_sumir_nao_duplica_e_nao_conta_como_sumido(dataset):
    normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2)]))
    sumiu = normalizar_run(carga(dataset, [linha(10, 1)]))

    voltou = normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2)]))

    assert sumiu.missing == 1
    assert contagens(voltou) == (2, 2, 0, 2, 0, 0)
    assert modelo().objects.count() == 2


def test_o_sumico_e_contado_uma_vez_e_nao_acumula_nas_cargas_seguintes(dataset):
    normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2)]))

    primeira = normalizar_run(carga(dataset, [linha(10, 1)]))
    repetida = normalizar_run(carga(dataset, [linha(10, 1)]))

    assert (primeira.missing, repetida.missing) == (1, 0)
    assert chaves() == [(10, 1), (10, 2)]


def test_normalizar_de_novo_a_mesma_execucao_manualmente_zera_o_missing(dataset):
    # Limite conhecido, NÃO garantia: `missing` não é idempotente no comando manual. Depois da 1ª
    # normalização as linhas já apontam para a 2ª execução, então repetir dá 0. O `normalize_latest`
    # do agendador tem a guarda (só normaliza a carga que nenhum informe referencia).
    normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2)]))
    segunda = carga(dataset, [linha(10, 1)])

    primeira_vez = normalizar_run(segunda)
    repetida = normalizar_run(segunda)

    assert (primeira_vez.missing, repetida.missing) == (1, 0)
    assert chaves() == [(10, 1), (10, 2)]


def test_cada_sumico_novo_conta_so_o_que_sumiu_na_carga_anterior(dataset):
    normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2), linha(10, 3)]))

    sumiu_o_3 = normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2)]))
    sumiu_o_2 = normalizar_run(carga(dataset, [linha(10, 1)]))

    assert (sumiu_o_3.missing, sumiu_o_2.missing) == (1, 1)
    assert chaves() == [(10, 1), (10, 2), (10, 3)]


def test_o_sumico_e_medido_por_processo_e_nao_pela_carga_inteira(dataset):
    normalizar_run(carga(dataset, [linha(10, 1), linha(10, 2), linha(20, 7), linha(20, 8)]))
    # O processo 20 não veio nesta carga e o 10 perdeu o informe 2.
    normalizar_run(carga(dataset, [linha(10, 1)]))

    # O processo 20 volta com o informe 7 só: o 8 sumiu em relação à última carga DELE.
    resultado = normalizar_run(carga(dataset, [linha(10, 1), linha(20, 7)]))

    assert resultado.missing == 1
    assert chaves() == [(10, 1), (10, 2), (20, 7), (20, 8)]


def test_horario_ambiguo_ou_inexistente_repetido_nao_conta_como_atualizado(dataset):
    # Em São Paulo, 2015-02-21 23:30 ocorre duas vezes (fim do horário de verão) e 2015-10-18 00:30
    # não ocorre (início): o `==` entre datetimes de fusos diferentes dá False nos dois casos.
    horarios = {1: "2015-02-21 23:30:00", 2: "2015-10-18 00:30:00", 3: "2026-03-05 14:30:00"}
    linhas = [linha(10, i, data=data) for i, data in horarios.items()]
    primeira = normalizar_run(carga(dataset, linhas))

    repetida = normalizar_run(carga(dataset, linhas))

    assert (primeira.created, primeira.updated) == (3, 0)
    assert contagens(repetida) == (3, 3, 0, 3, 0, 0)
    for i, data in horarios.items():
        esperado = datetime.fromisoformat(data).replace(tzinfo=BRASILIA).astimezone(UTC)
        assert gravado(10, i).occurred_at == esperado


def test_mudar_o_horario_ambiguo_ou_inexistente_conta_como_atualizado(dataset):
    normalizar_run(
        carga(
            dataset,
            [linha(10, 1, data="2015-02-21 23:30:00"), linha(10, 2, data="2015-10-18 00:30:00")],
        )
    )

    resultado = normalizar_run(
        carga(
            dataset,
            [linha(10, 1, data="2015-02-21 23:31:00"), linha(10, 2, data="2015-10-18 00:30:00")],
        )
    )

    assert (resultado.existing, resultado.updated) == (2, 1)
    assert gravado(10, 1).occurred_at == datetime(2015, 2, 22, 1, 31, tzinfo=UTC)


def test_a_restricao_unique_do_banco_recusa_a_duplicata_direta(dataset):
    run = carga(dataset, [])
    campos = {
        "occurred_at": datetime(2026, 3, 5, 14, 30, tzinfo=BRASILIA),
        "entity_acronym": "SLSF",
        "ingestion_run": run,
    }
    modelo().objects.create(process_id=10, step_id=1, **campos)

    with pytest.raises(IntegrityError), transaction.atomic():
        modelo().objects.create(process_id=10, step_id=1, **campos)
    modelo().objects.create(process_id=10, step_id=2, **campos)
    modelo().objects.create(process_id=11, step_id=1, **campos)


# --- falha fechada -----------------------------------------------------------------------------


def test_linha_invalida_nao_grava_nada_e_a_mensagem_cita_so_a_coluna(dataset):
    run = carga(
        dataset,
        [linha(10, 1), linha(10, 2, ente_sigla=SEGREDO + " x"), linha(10, 3, id="0")],
    )

    mensagem = recusa(run)

    assert "linhas inválidas: 2" in mensagem
    assert "ente_sigla (1)" in mensagem and "id (1)" in mensagem
    assert SEGREDO not in mensagem
    assert modelo().objects.count() == 0


def test_data_com_t_recusa_a_linha_e_nao_grava_nada(dataset):
    run = carga(dataset, [linha(10, 1), linha(10, 2, data="2026-03-05T14:30:00")])

    mensagem = recusa(run)

    assert "data (1)" in mensagem
    assert modelo().objects.count() == 0


def test_mesma_chave_com_dados_diferentes_e_conflito_e_nao_grava_nada(dataset):
    run = carga(dataset, [linha(10, 1), linha(10, 1, ente_sigla="Mesa"), linha(10, 2)])

    mensagem = recusa(run)

    assert "conflitantes" in mensagem and "informes: 1" in mensagem
    assert "Mesa" not in mensagem
    assert modelo().objects.count() == 0


def test_conflito_so_na_data_tambem_recusa(dataset):
    run = carga(dataset, [linha(10, 1), linha(10, 1, data="2026-03-05 14:30:01")])

    assert "conflitantes" in recusa(run)
    assert modelo().objects.count() == 0


def test_recusa_nao_desfaz_nem_altera_o_que_ja_estava_gravado(dataset):
    normalizar_run(carga(dataset, [linha(10, 1)]))
    recusa(carga(dataset, [linha(10, 1, ente_sigla="Mesa"), linha(10, 2, id="0")]))
    recusa(carga(dataset, [linha(10, 1, ente_sigla="Mesa"), linha(10, 1, ente_sigla="CCJ")]))

    assert chaves() == [(10, 1)]
    assert gravado(10, 1).entity_acronym == "SLSF"


# --- o passo do agendador ----------------------------------------------------------------------


def normalizar_ultima(dataset):
    from apps.legislature import senate_step_normalization as normalizacao

    return normalizacao.normalize_latest(dataset)


def test_sem_carga_com_linhas_nao_ha_o_que_normalizar(dataset):
    assert normalizar_ultima(dataset) is None
    carga(dataset, [], rows_loaded=0)
    assert normalizar_ultima(dataset) is None


def test_normaliza_a_carga_mais_recente_e_depois_diz_que_nao_ha_mais(dataset):
    carga(dataset, [linha(10, 1)])
    carga(dataset, [linha(20, 2)])

    resultado = normalizar_ultima(dataset)

    assert resultado.created == 1
    assert chaves() == [(20, 2)]
    assert normalizar_ultima(dataset) is None


def test_carga_falhada_nao_e_a_mais_recente(dataset):
    carga(dataset, [linha(10, 1)])
    carga(
        dataset,
        [linha(90, 9)],
        state=IngestionRun.State.FAILED,
        error_code=IngestionRun.ErrorCode.MALFORMED_ROW,
        sha256_original="",
    )

    normalizar_ultima(dataset)

    assert chaves() == [(10, 1)]


def test_carga_de_outro_conjunto_nao_e_lida(dataset):
    carga(dataset, [linha(10, 1)])
    outro = Dataset.objects.create(
        source=dataset.source,
        slug="votacoes",
        name="Votações do Senado",
        url="https://example.org/votacao.json",
        format=Dataset.Format.JSON_SENADO_VOTACOES,
        allowed_columns=["idProcesso"],
    )
    carga(outro, [linha(50, 5)])

    normalizar_ultima(dataset)

    assert chaves() == [(10, 1)]


def test_o_agendador_normaliza_os_informes_do_senado_depois_da_coleta():
    caminho = "apps.legislature.senate_step_normalization.normalize_latest"
    assert settings.NORMALIZERS["senado/informes"] == caminho
    assert callable(import_string(caminho))


# --- o comando ---------------------------------------------------------------------------------


def test_o_comando_normaliza_e_conta_criados_existentes_atualizados_e_sumidos(dataset):
    carga(dataset, [linha(10, 1), linha(10, 2)])
    primeira = normalizar()
    assert "linhas lidas 2" in primeira and "criados 2" in primeira
    assert "já existentes 0" in primeira and "atualizados 0" in primeira
    assert "sumidos 0" in primeira

    carga(dataset, [linha(10, 1, ente_sigla="Mesa")])
    segunda = normalizar()

    assert "criados 0" in segunda and "já existentes 1" in segunda
    assert "atualizados 1" in segunda and "sumidos 1" in segunda
    assert modelo().objects.count() == 2


def test_o_comando_sem_conjunto_ou_sem_carga_diz_o_que_falta(dataset):
    with pytest.raises(CommandError, match="Nenhuma carga"):
        normalizar()
    dataset.delete()
    with pytest.raises(CommandError, match="não encontrado"):
        normalizar()


def test_o_comando_recusa_sem_vazar_o_valor_e_sem_gravar(dataset):
    carga(dataset, [linha(10, 1, ente_sigla=SEGREDO + " x")])

    with pytest.raises(CommandError) as erro:
        normalizar()

    assert "ente_sigla" in str(erro.value) and SEGREDO not in str(erro.value)
    assert modelo().objects.count() == 0
