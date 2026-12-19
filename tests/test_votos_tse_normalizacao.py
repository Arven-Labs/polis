"""Normalização dos votos do TSE em CandidacyVotes (ADR 0039, fatia 1).

Dados sintéticos. O bruto de votos é o que o `ZipCsvSumReader` grava: uma linha por candidato e
turno, com os totais já somados (`tests/test_zip_csv_sum.py` prova a soma). Aqui se prova a
ligação com a `Candidacy`, o que a carga grava, pula (candidato sem candidatura) ou recusa, e que
a retirada da candidatura apaga os votos.
"""

from datetime import date, datetime
from io import StringIO
from zoneinfo import ZoneInfo

import pytest
from django.conf import settings
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.module_loading import import_string

from apps.elections import retirement, votes_normalization
from apps.elections.models import Candidacy, CandidacyVotes, Election, Person
from apps.sources.catalog import DATASETS
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source
from apps.sources.normalization import NormalizationWaiting

pytestmark = pytest.mark.django_db

HASH = "a" * 64
SEGREDO = "SEGREDO-DE-TESTE-NAO-PODE-APARECER"
SQ_ANA = 1_000_000_001
SQ_BETO = 1_000_000_002
BRASIL = "votacao_candidato_munzona_2026_BRASIL.csv"


# --- Montagem ---


@pytest.fixture
def fonte():
    return Source.objects.create(
        slug="tse",
        name="TSE",
        institution="Tribunal Superior Eleitoral",
        official_url="https://example.org",
        access_type=Source.AccessType.DOWNLOAD,
    )


@pytest.fixture
def consulta(fonte):
    return Dataset.objects.create(
        source=fonte,
        slug="consulta-cand-2026",
        name="Consulta de candidatos 2026",
        url="https://example.org/consulta_cand_2026.zip",
        format=Dataset.Format.ZIP_CSV,
    )


@pytest.fixture
def dataset(fonte):
    definicao = next(d for d in DATASETS if d["slug"] == "votacao-candidato-munzona-2026")
    return Dataset.objects.create(
        source=fonte,
        slug=definicao["slug"],
        name=definicao["name"],
        url=definicao["url"],
        format=Dataset.Format.ZIP_CSV_SUM,
        allowed_columns=definicao["allowed_columns"],
    )


@pytest.fixture
def origem(consulta):
    return IngestionRun.objects.create(dataset=consulta, source_url=consulta.url)


def eleicao(code=6259, round_=1):
    return Election.objects.get_or_create(
        tse_code=code,
        round=round_,
        defaults={
            "year": 2026,
            "kind_code": 2,
            "kind_name": "Eleição Ordinária",
            "description": f"Eleição {code} de 2026",
            "date": date(2026, 10, 4),
        },
    )[0]


def candidata(origem, sq=SQ_ANA, code=6259, round_=1):
    pessoa = Person.objects.get_or_create(
        cycle_year=2026, tse_candidate_id=sq, defaults={"public_name": f"Candidato {sq}"}
    )[0]
    return Candidacy.objects.create(
        election=eleicao(code, round_),
        person=pessoa,
        ballot_number=12345,
        office_code=6,
        office_name="DEPUTADO FEDERAL",
        scope="ESTADUAL",
        state="SP",
        electoral_unit_code="SP",
        electoral_unit_name="SÃO PAULO",
        party_number=12,
        party_acronym="XYZ",
        party_name="Partido de Teste",
        ingestion_run=origem,
        source_generated_at=timezone.now(),
    )


def voto(**mudancas):
    return {
        "DT_GERACAO": "01/12/2026",
        "HH_GERACAO": "08:31:46",
        "NR_TURNO": "1",
        "CD_ELEICAO": "6259",
        "SQ_CANDIDATO": str(SQ_ANA),
        "QT_VOTOS_NOMINAIS": "500",
        "QT_VOTOS_NOMINAIS_VALIDOS": "450",
        "NM_TIPO_DESTINACAO_VOTOS": "Válido",
        "LINHAS_SOMADAS": "2",
        **mudancas,
    }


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
    RawRecord.objects.bulk_create([RawRecord(run=run, item_name=BRASIL, values=v) for v in linhas])
    return run


def normalizar_pelo_comando():
    saida, erro = StringIO(), StringIO()
    call_command("normalize_votos_tse", stdout=saida, stderr=erro)
    return saida.getvalue() + erro.getvalue()


# --- O que a carga produz ---


def test_os_votos_ficam_na_candidatura_certa_com_a_origem_e_o_instante_da_fonte(dataset, origem):
    ana = candidata(origem)
    beto = candidata(origem, sq=SQ_BETO)
    run = carga(
        dataset,
        [
            voto(),
            voto(SQ_CANDIDATO=str(SQ_BETO), QT_VOTOS_NOMINAIS="70", QT_VOTOS_NOMINAIS_VALIDOS="0"),
        ],
    )
    resultado = votes_normalization.normalize(run)
    votos_ana = CandidacyVotes.objects.get(candidacy=ana)
    assert (votos_ana.nominal_votes, votos_ana.valid_votes, votos_ana.rows_summed) == (500, 450, 2)
    assert votos_ana.ingestion_run_id == run.pk
    esperado = datetime(2026, 12, 1, 8, 31, 46, tzinfo=ZoneInfo("America/Sao_Paulo"))
    assert votos_ana.source_generated_at == esperado
    votos_beto = CandidacyVotes.objects.get(candidacy=beto)
    assert (votos_beto.nominal_votes, votos_beto.valid_votes) == (70, 0)
    assert (resultado.rows_read, resultado.unique, resultado.created) == (2, 2, 2)
    assert (resultado.existing, resultado.orphans) == (0, 0)


def test_a_destinacao_de_cada_candidatura_e_gravada_na_candidatura_certa(dataset, origem):
    ana = candidata(origem)
    beto = candidata(origem, sq=SQ_BETO)
    run = carga(
        dataset,
        [
            voto(),
            voto(
                SQ_CANDIDATO=str(SQ_BETO),
                QT_VOTOS_NOMINAIS="70",
                QT_VOTOS_NOMINAIS_VALIDOS="0",
                NM_TIPO_DESTINACAO_VOTOS="Anulado sub judice",
            ),
        ],
    )
    votes_normalization.normalize(run)
    assert CandidacyVotes.objects.get(candidacy=ana).destination == "Válido"
    assert CandidacyVotes.objects.get(candidacy=beto).destination == "Anulado sub judice"


def test_a_carga_nova_atualiza_a_destinacao_gravada(dataset, origem):
    ana = candidata(origem)
    votes_normalization.normalize(carga(dataset, [voto()]))
    nova = carga(
        dataset,
        [voto(QT_VOTOS_NOMINAIS_VALIDOS="0", NM_TIPO_DESTINACAO_VOTOS="Anulado")],
    )
    votes_normalization.normalize(nova)
    assert CandidacyVotes.objects.get(candidacy=ana).destination == "Anulado"
    assert CandidacyVotes.objects.count() == 1


def test_destinacao_com_o_tamanho_do_limite_e_aceita_e_espaco_nas_pontas_e_tirado(dataset, origem):
    ana = candidata(origem)
    limite = "x" * 40
    votes_normalization.normalize(carga(dataset, [voto(NM_TIPO_DESTINACAO_VOTOS=f" {limite} ")]))
    assert CandidacyVotes.objects.get(candidacy=ana).destination == limite


DESTINACOES_INVALIDAS = {
    "vazia": "",
    "so-espacos": "   ",
    "marcador-nulo": "#NULO",
    "marcador-nao-registrado": "#NE",
    "com-quebra-de-linha": "Anulado\nsub judice",
    "um-caractere-acima-do-limite": "x" * 41,
}


@pytest.mark.parametrize(
    "destino", DESTINACOES_INVALIDAS.values(), ids=DESTINACOES_INVALIDAS.keys()
)
def test_destinacao_invalida_recusa_a_carga_pela_coluna_e_nada_e_gravado(dataset, origem, destino):
    candidata(origem)
    run = carga(dataset, [voto(NM_TIPO_DESTINACAO_VOTOS=destino)])
    with pytest.raises(votes_normalization.InvalidRowsError) as erro:
        votes_normalization.normalize(run)
    assert "NM_TIPO_DESTINACAO_VOTOS (1)" in str(erro.value)
    assert CandidacyVotes.objects.count() == 0


def test_linha_do_bruto_sem_a_coluna_de_destinacao_recusa_a_carga_pela_coluna(dataset, origem):
    candidata(origem)
    sem_destino = voto()
    del sem_destino["NM_TIPO_DESTINACAO_VOTOS"]
    run = carga(dataset, [sem_destino])
    with pytest.raises(votes_normalization.InvalidRowsError) as erro:
        votes_normalization.normalize(run)
    assert "NM_TIPO_DESTINACAO_VOTOS (1)" in str(erro.value)
    assert CandidacyVotes.objects.count() == 0


def test_os_dois_turnos_do_mesmo_candidato_viram_duas_linhas_cada_uma_no_seu_turno(dataset, origem):
    primeiro = candidata(origem, sq=SQ_BETO, code=6257, round_=1)
    segundo = candidata(origem, sq=SQ_BETO, code=6258, round_=2)
    run = carga(
        dataset,
        [
            voto(SQ_CANDIDATO=str(SQ_BETO), CD_ELEICAO="6257", QT_VOTOS_NOMINAIS="900"),
            voto(
                SQ_CANDIDATO=str(SQ_BETO),
                CD_ELEICAO="6258",
                NR_TURNO="2",
                QT_VOTOS_NOMINAIS="1200",
                QT_VOTOS_NOMINAIS_VALIDOS="1200",
            ),
        ],
    )
    votes_normalization.normalize(run)
    assert CandidacyVotes.objects.get(candidacy=primeiro).nominal_votes == 900
    assert CandidacyVotes.objects.get(candidacy=segundo).nominal_votes == 1200


@pytest.mark.parametrize(
    "orfa",
    [
        voto(SQ_CANDIDATO="1000000099"),
        voto(NR_TURNO="2", CD_ELEICAO="6259"),
        voto(CD_ELEICAO="6260"),
    ],
    ids=["sq-desconhecido", "turno-sem-candidatura", "eleicao-sem-candidatura"],
)
def test_voto_sem_candidatura_e_pulado_e_contado_sem_barrar_a_carga(dataset, origem, orfa):
    ana = candidata(origem)
    run = carga(dataset, [voto(), orfa])
    resultado = votes_normalization.normalize(run)
    assert list(CandidacyVotes.objects.values_list("candidacy_id", flat=True)) == [ana.pk]
    assert (resultado.rows_read, resultado.unique, resultado.orphans) == (2, 1, 1)


def test_sem_nenhuma_candidatura_normalizada_a_carga_espera_e_nao_grava(dataset, settings):
    run = carga(dataset, [voto()])
    with pytest.raises(NormalizationWaiting) as espera:
        votes_normalization.normalize(run)
    # O que falta é a normalização das candidaturas (P-25); o slug é o da chave de `NORMALIZERS`.
    assert espera.value.waiting_for == "tse/consulta-cand-2026"
    assert espera.value.waiting_for in settings.NORMALIZERS
    assert CandidacyVotes.objects.count() == 0


def test_normalizar_de_novo_nao_duplica_e_a_carga_nova_atualiza_os_totais(dataset, origem):
    ana = candidata(origem)
    votes_normalization.normalize(carga(dataset, [voto()]))
    nova = carga(dataset, [voto(QT_VOTOS_NOMINAIS="620", QT_VOTOS_NOMINAIS_VALIDOS="620")])
    resultado = votes_normalization.normalize(nova)
    votos = CandidacyVotes.objects.get(candidacy=ana)
    assert (votos.nominal_votes, votos.valid_votes, votos.ingestion_run_id) == (620, 620, nova.pk)
    assert (resultado.created, resultado.existing) == (0, 1)
    assert CandidacyVotes.objects.count() == 1


def test_candidatura_ausente_da_carga_nova_de_votos_mantem_os_votos_antigos(dataset, origem):
    ana = candidata(origem)
    beto = candidata(origem, sq=SQ_BETO)
    votes_normalization.normalize(
        carga(
            dataset,
            [
                voto(),
                voto(
                    SQ_CANDIDATO=str(SQ_BETO),
                    QT_VOTOS_NOMINAIS="70",
                    QT_VOTOS_NOMINAIS_VALIDOS="70",
                ),
            ],
        )
    )
    votes_normalization.normalize(carga(dataset, [voto(QT_VOTOS_NOMINAIS="510")]))
    assert CandidacyVotes.objects.get(candidacy=ana).nominal_votes == 510
    assert CandidacyVotes.objects.get(candidacy=beto).nominal_votes == 70


def test_retirar_a_candidatura_apaga_os_votos_e_nao_a_execucao(dataset, consulta, origem):
    ana = candidata(origem)
    run = carga(dataset, [voto()])
    votes_normalization.normalize(run)
    assert CandidacyVotes.objects.filter(candidacy=ana).count() == 1
    retirados, _, _ = retirement.erase(consulta, {retirement.make_key(2026, SQ_ANA, 6259, 1)})
    assert retirados == 1
    assert CandidacyVotes.objects.count() == 0
    assert IngestionRun.objects.filter(pk=run.pk).exists()


# --- O passo que o agendador encadeia ---


def test_normalize_latest_normaliza_a_carga_mais_recente_com_linhas(dataset, origem):
    ana = candidata(origem)
    carga(dataset, [voto(QT_VOTOS_NOMINAIS="400", QT_VOTOS_NOMINAIS_VALIDOS="400")])
    mais_nova = carga(dataset, [voto()])
    carga(dataset, [], rows_read=0, rows_loaded=0)  # arquivo igual ao anterior grava 0 linhas
    resultado = votes_normalization.normalize_latest(dataset)
    assert resultado.created == 1
    assert CandidacyVotes.objects.get(candidacy=ana).ingestion_run_id == mais_nova.pk


def test_normalize_latest_devolve_none_sem_carga_com_linhas(dataset, origem):
    candidata(origem)
    assert votes_normalization.normalize_latest(dataset) is None
    carga(dataset, [], rows_read=0, rows_loaded=0)
    assert votes_normalization.normalize_latest(dataset) is None


def test_normalize_latest_reprocessa_a_mesma_carga_e_liga_a_candidatura_que_chegou_depois(
    dataset, origem
):
    candidata(origem)
    beto_votos = voto(
        SQ_CANDIDATO=str(SQ_BETO), QT_VOTOS_NOMINAIS="70", QT_VOTOS_NOMINAIS_VALIDOS="70"
    )
    carga(dataset, [voto(), beto_votos])
    primeira = votes_normalization.normalize_latest(dataset)
    assert (primeira.created, primeira.orphans) == (1, 1)
    beto = candidata(origem, sq=SQ_BETO)
    segunda = votes_normalization.normalize_latest(dataset)
    assert (segunda.created, segunda.existing, segunda.orphans) == (1, 1, 0)
    assert CandidacyVotes.objects.get(candidacy=beto).nominal_votes == 70


def test_candidatura_reintegrada_depois_da_retirada_recupera_os_votos(dataset, consulta, origem):
    candidata(origem)
    beto = candidata(origem, sq=SQ_BETO)
    carga(dataset, [voto(), voto(SQ_CANDIDATO=str(SQ_BETO))])
    votes_normalization.normalize_latest(dataset)
    retirement.erase(consulta, {retirement.make_key(2026, SQ_ANA, 6259, 1)})
    # Os votos do Beto continuam: a carga ainda "tem votos ligados", e só a Ana ficou sem.
    assert list(CandidacyVotes.objects.values_list("candidacy_id", flat=True)) == [beto.pk]
    reintegrada = candidata(origem)
    # A retirada apagou o bruto de votos da Ana: reprocessar a carga retida não os traz de volta.
    votes_normalization.normalize_latest(dataset)
    assert not CandidacyVotes.objects.filter(candidacy=reintegrada).exists()
    # Quem os traz de volta é a próxima coleta de votos (o arquivo é diário).
    carga(dataset, [voto(), voto(SQ_CANDIDATO=str(SQ_BETO))])
    votes_normalization.normalize_latest(dataset)
    assert CandidacyVotes.objects.get(candidacy=reintegrada).nominal_votes == 500


def _sqs_do_bruto_de_votos(dataset):
    return sorted(r.values["SQ_CANDIDATO"] for r in RawRecord.objects.filter(run__dataset=dataset))


def test_retirar_a_candidatura_apaga_o_bruto_de_votos_dela_e_so_dele(dataset, consulta, origem):
    candidata(origem)
    candidata(origem, sq=SQ_BETO)
    carga(dataset, [voto(), voto(SQ_CANDIDATO=str(SQ_BETO))])
    retirados, _, brutos = retirement.erase(consulta, {retirement.make_key(2026, SQ_ANA, 6259, 1)})
    # A `origem` não tem linha bruta: o 1 só pode ser a linha de votos da Ana.
    assert (retirados, brutos) == (1, 1)
    assert _sqs_do_bruto_de_votos(dataset) == [str(SQ_BETO)]


@pytest.mark.parametrize(
    "outra_linha",
    [{"CD_ELEICAO": "6300"}, {"NR_TURNO": "2"}],
    ids=["mesmo-sq-e-turno-em-outra-eleicao", "mesmo-sq-e-eleicao-em-outro-turno"],
)
def test_o_bruto_de_votos_do_mesmo_sq_em_outra_eleicao_ou_turno_fica(
    dataset, consulta, origem, outra_linha
):
    candidata(origem)
    carga(dataset, [voto(), voto(**outra_linha)])
    retirement.erase(consulta, {retirement.make_key(2026, SQ_ANA, 6259, 1)})
    restante = RawRecord.objects.get(run__dataset=dataset)
    assert {c: restante.values[c] for c in outra_linha} == outra_linha


def test_apagar_o_bruto_de_votos_de_novo_nao_apaga_mais_nada(dataset, consulta, origem):
    candidata(origem)
    carga(dataset, [voto()])
    chaves = {retirement.make_key(2026, SQ_ANA, 6259, 1)}
    assert retirement.erase(consulta, chaves)[2] == 1
    assert retirement.erase(consulta, chaves) == (0, 0, 0)


def test_o_bruto_de_votos_some_em_todas_as_cargas_retidas(dataset, consulta, origem):
    candidata(origem)
    candidata(origem, sq=SQ_BETO)
    for _ in range(2):
        carga(dataset, [voto(), voto(SQ_CANDIDATO=str(SQ_BETO))])
    retirement.erase(consulta, {retirement.make_key(2026, SQ_ANA, 6259, 1)})
    assert _sqs_do_bruto_de_votos(dataset) == [str(SQ_BETO), str(SQ_BETO)]


def test_chave_de_retirada_malformada_e_ignorada_e_as_outras_valem(dataset, consulta, origem):
    candidata(origem)
    carga(dataset, [voto()])
    malformadas = [
        "lixo",
        "2026:1:2",
        "2026:x:6259:1",
        "2026:1:2:3:4",
        # Acima do limite de 4300 dígitos do `int()` do Python (3.11+): também é ValueError.
        "2026:" + "9" * 5000 + ":6259:1",
    ]
    # Lista, com a chave válida por último: a ordem de um `set` de texto muda a cada processo, e
    # só assim um `break` no lugar do `continue` deixa de passar por acaso.
    chaves = [*malformadas, retirement.make_key(2026, SQ_ANA, 6259, 1)]
    retirados, _, brutos = retirement.erase(consulta, chaves)
    assert (retirados, brutos) == (1, 1)


@pytest.mark.parametrize(
    "chave",
    [
        "2026:+1000000001:6259:1",
        "2026:01000000001:6259:1",
        "2026: 1000000001:6259:1",
        "2026:1000000001:06259:1",
        "2026:1000000001:6259:01",
        "02026:1000000001:6259:1",
    ],
    ids=[
        "sq-com-sinal",
        "sq-com-zero",
        "sq-com-espaco",
        "codigo-com-zero",
        "turno-com-zero",
        "ano-com-zero",
    ],
)
def test_chave_de_retirada_que_nao_e_a_canonica_nao_apaga_o_bruto_de_votos(
    dataset, consulta, origem, chave
):
    # No consulta-cand a chave compara texto e não casa; nos votos ela não pode casar por `int()`.
    candidata(origem)
    carga(dataset, [voto()])
    assert retirement.erase(consulta, {chave}) == (0, 0, 0)
    assert _sqs_do_bruto_de_votos(dataset) == [str(SQ_ANA)]


def test_o_bruto_de_votos_de_outra_fonte_com_o_mesmo_slug_fica(fonte, consulta, origem):
    definicao = next(d for d in DATASETS if d["slug"] == "votacao-candidato-munzona-2026")

    def conjunto_de_votos(da_fonte):
        return Dataset.objects.create(
            source=da_fonte,
            slug=definicao["slug"],
            name=definicao["name"],
            url=definicao["url"],
            format=Dataset.Format.ZIP_CSV_SUM,
            allowed_columns=definicao["allowed_columns"],
        )

    outra = Source.objects.create(
        slug="outra",
        name="Outra fonte",
        institution="Outra",
        official_url="https://example.org",
        access_type=Source.AccessType.DOWNLOAD,
    )
    da_outra = conjunto_de_votos(outra)
    do_tse = conjunto_de_votos(fonte)
    # Sem o filtro por fonte, `.first()` (ordem `source__slug`, `slug`) escolheria o da "outra",
    # porque "outra" vem antes de "tse". Se alguém renomear a fonte, esta linha avisa.
    assert Dataset.objects.filter(slug=do_tse.slug).first() == da_outra
    candidata(origem)
    carga(da_outra, [voto()])
    carga(do_tse, [voto()])
    retirement.erase(consulta, {retirement.make_key(2026, SQ_ANA, 6259, 1)})
    assert _sqs_do_bruto_de_votos(da_outra) == [str(SQ_ANA)]
    assert _sqs_do_bruto_de_votos(do_tse) == []


def test_retirar_sem_o_conjunto_de_votos_cadastrado_funciona_como_antes(consulta, origem):
    candidata(origem)
    retirados, _, brutos = retirement.erase(consulta, {retirement.make_key(2026, SQ_ANA, 6259, 1)})
    assert (retirados, brutos) == (1, 0)


def test_gravacao_em_lotes_nao_perde_linha_na_fronteira(dataset, origem, monkeypatch):
    monkeypatch.setattr(votes_normalization, "BATCH_SIZE", 2)
    sqs = [SQ_ANA + i for i in range(5)]
    for sq in sqs:
        candidata(origem, sq=sq)
    run = carga(dataset, [voto(SQ_CANDIDATO=str(sq)) for sq in sqs])
    resultado = votes_normalization.normalize(run)
    assert CandidacyVotes.objects.count() == 5
    assert (resultado.unique, resultado.created) == (5, 5)


def test_o_agendador_conhece_o_normalizador_dos_votos():
    nome = "tse/votacao-candidato-munzona-2026"
    funcao = import_string(settings.NORMALIZERS[nome])
    assert funcao is votes_normalization.normalize_latest


# --- Falha fechada: nada é gravado e a mensagem não cita valor ---

INVALIDAS = {
    "voto-nao-inteiro": {"QT_VOTOS_NOMINAIS": SEGREDO},
    "voto-negativo": {"QT_VOTOS_NOMINAIS": "-5", "QT_VOTOS_NOMINAIS_VALIDOS": "0"},
    "validos-acima-dos-nominais": {"QT_VOTOS_NOMINAIS_VALIDOS": "501"},
    "linhas-somadas-zero": {"LINHAS_SOMADAS": "0"},
    "linhas-somadas-nao-inteiro": {"LINHAS_SOMADAS": SEGREDO},
    "sq-zero": {"SQ_CANDIDATO": "0"},
    "sq-acima-do-teto": {"SQ_CANDIDATO": str(10**12)},
    "sq-texto": {"SQ_CANDIDATO": SEGREDO},
    "eleicao-vazia": {"CD_ELEICAO": ""},
    "turno-vazio": {"NR_TURNO": ""},
    "turno-zero": {"NR_TURNO": "0"},
    "data-inexistente": {"DT_GERACAO": "31/02/2026"},
    "data-um-dia-antes-da-faixa": {"DT_GERACAO": "31/12/1999"},
    "data-um-dia-depois-da-faixa": {"DT_GERACAO": "01/01/2101"},
    "hora-invalida": {"HH_GERACAO": "25:00:00"},
}


@pytest.mark.parametrize("mudancas", INVALIDAS.values(), ids=INVALIDAS.keys())
def test_linha_invalida_recusa_a_carga_inteira_sem_citar_valor(dataset, origem, mudancas):
    candidata(origem)
    candidata(origem, sq=SQ_BETO)
    run = carga(dataset, [voto(SQ_CANDIDATO=str(SQ_BETO)), voto(**mudancas)])
    with pytest.raises(votes_normalization.NormalizationRefused) as erro:
        votes_normalization.normalize(run)
    assert SEGREDO not in str(erro.value)
    assert "Nada foi gravado" in str(erro.value)
    assert CandidacyVotes.objects.count() == 0


@pytest.mark.parametrize("data", ["01/01/2000", "31/12/2100"])
def test_data_de_geracao_nas_pontas_da_faixa_e_aceita(dataset, origem, data):
    ana = candidata(origem)
    run = carga(dataset, [voto(DT_GERACAO=data)])
    votes_normalization.normalize(run)
    gerado = CandidacyVotes.objects.get(candidacy=ana).source_generated_at
    assert (gerado.day, gerado.month, gerado.year) == tuple(int(p) for p in data.split("/"))


def test_nenhuma_linha_liga_a_candidatura_recusa_a_carga_sem_citar_valor(dataset, origem):
    candidata(origem)
    run = carga(
        dataset,
        [
            voto(CD_ELEICAO="7000", SQ_CANDIDATO=str(SQ_BETO)),
            voto(SQ_CANDIDATO="1000000099"),
        ],
    )
    with pytest.raises(votes_normalization.NormalizationRefused) as erro:
        votes_normalization.normalize(run)
    texto = str(erro.value)
    assert "nenhuma" in texto and "Nada foi gravado" in texto
    assert "7000" not in texto and "1000000099" not in texto
    assert CandidacyVotes.objects.count() == 0


def test_comando_repassa_a_recusa_de_nenhuma_linha_ligada(dataset, origem):
    candidata(origem)
    carga(dataset, [voto(SQ_CANDIDATO="1000000099")])
    with pytest.raises(CommandError, match="nenhuma"):
        normalizar_pelo_comando()
    assert CandidacyVotes.objects.count() == 0


def test_coluna_ausente_do_bruto_recusa_a_carga(dataset, origem):
    candidata(origem)
    sem_votos = {k: v for k, v in voto().items() if k != "QT_VOTOS_NOMINAIS"}
    run = carga(dataset, [sem_votos])
    with pytest.raises(votes_normalization.NormalizationRefused):
        votes_normalization.normalize(run)
    assert CandidacyVotes.objects.count() == 0


def test_chave_repetida_no_bruto_recusa_a_carga_mesmo_com_valores_iguais(dataset, origem):
    candidata(origem)
    run = carga(dataset, [voto(), voto()])
    with pytest.raises(votes_normalization.NormalizationRefused) as erro:
        votes_normalization.normalize(run)
    assert "repetid" in str(erro.value)
    assert CandidacyVotes.objects.count() == 0


def test_carga_recusada_nao_apaga_os_votos_de_antes(dataset, origem):
    ana = candidata(origem)
    votes_normalization.normalize(carga(dataset, [voto()]))
    ruim = carga(dataset, [voto(QT_VOTOS_NOMINAIS="999"), voto(SQ_CANDIDATO="0")])
    with pytest.raises(votes_normalization.NormalizationRefused):
        votes_normalization.normalize(ruim)
    assert CandidacyVotes.objects.get(candidacy=ana).nominal_votes == 500


# --- O comando manual ---


def test_comando_normaliza_a_carga_mais_recente_e_conta_na_saida(dataset, origem):
    candidata(origem)
    run = carga(dataset, [voto(), voto(SQ_CANDIDATO="1000000099")])
    saida = normalizar_pelo_comando()
    assert f"Execução {run.pk}" in saida
    assert "linhas lidas 2" in saida
    assert "criadas 1" in saida
    assert "sem candidatura 1" in saida
    assert CandidacyVotes.objects.count() == 1


def test_comando_limpa_a_recusa_gravada_pelo_agendador_so_no_sucesso(dataset, origem):
    candidata(origem)
    Dataset.objects.filter(pk=dataset.pk).update(last_normalization_error="Normalização recusada")
    carga(dataset, [voto()])
    normalizar_pelo_comando()
    dataset.refresh_from_db()
    assert dataset.last_normalization_error == ""
    assert dataset.last_normalization_at is not None


def test_comando_sem_o_conjunto_ou_sem_carga_diz_o_que_falta(fonte):
    with pytest.raises(CommandError, match="não encontrado"):
        normalizar_pelo_comando()


def test_comando_sem_carga_com_linhas_manda_rodar_a_coleta(dataset):
    with pytest.raises(CommandError, match="ingest_dataset"):
        normalizar_pelo_comando()


def test_comando_sem_candidaturas_manda_normalizar_o_consulta_cand_antes(dataset):
    carga(dataset, [voto()])
    with pytest.raises(CommandError, match="normalize_tse"):
        normalizar_pelo_comando()
    assert CandidacyVotes.objects.count() == 0


def test_comando_falha_inesperada_so_diz_a_classe_e_nao_limpa_o_erro_gravado(
    dataset, origem, monkeypatch
):
    candidata(origem)
    Dataset.objects.filter(pk=dataset.pk).update(last_normalization_error="recusa antiga")
    carga(dataset, [voto()])

    def quebra(run):
        raise RuntimeError(SEGREDO)

    monkeypatch.setattr(votes_normalization, "normalize", quebra)
    with pytest.raises(CommandError) as erro:
        normalizar_pelo_comando()
    texto = str(erro.value)
    assert "inesperada" in texto and "RuntimeError" in texto
    assert SEGREDO not in texto
    assert erro.value.__context__ is None and erro.value.__cause__ is None
    dataset.refresh_from_db()
    assert dataset.last_normalization_error == "recusa antiga"


def test_comando_repassa_a_recusa_sem_valor_e_nao_limpa_o_erro_gravado(dataset, origem):
    candidata(origem)
    Dataset.objects.filter(pk=dataset.pk).update(last_normalization_error="recusa antiga")
    carga(dataset, [voto(QT_VOTOS_NOMINAIS=SEGREDO)])
    with pytest.raises(CommandError) as erro:
        normalizar_pelo_comando()
    assert SEGREDO not in str(erro.value)
    dataset.refresh_from_db()
    assert dataset.last_normalization_error == "recusa antiga"


# --- O modelo ---


def test_valido_acima_do_nominal_e_recusado_pelo_banco(dataset, origem):
    ana = candidata(origem)
    run = carga(dataset, [])
    with pytest.raises(IntegrityError), transaction.atomic():
        CandidacyVotes.objects.create(
            candidacy=ana,
            nominal_votes=10,
            valid_votes=11,
            rows_summed=1,
            ingestion_run=run,
            source_generated_at=timezone.now(),
        )


def test_zero_linhas_somadas_e_recusado_pelo_banco(dataset, origem):
    ana = candidata(origem)
    run = carga(dataset, [])
    with pytest.raises(IntegrityError), transaction.atomic():
        CandidacyVotes.objects.create(
            candidacy=ana,
            nominal_votes=10,
            valid_votes=10,
            rows_summed=0,
            ingestion_run=run,
            source_generated_at=timezone.now(),
        )


def test_candidatura_tem_no_maximo_uma_linha_de_votos(dataset, origem):
    ana = candidata(origem)
    run = carga(dataset, [])
    campos = {
        "candidacy": ana,
        "nominal_votes": 10,
        "valid_votes": 10,
        "rows_summed": 1,
        "ingestion_run": run,
        "source_generated_at": timezone.now(),
    }
    CandidacyVotes.objects.create(**campos)
    with pytest.raises(IntegrityError), transaction.atomic():
        CandidacyVotes.objects.create(**campos)


def test_admin_dos_votos_e_so_leitura(admin_client, dataset, origem):
    ana = candidata(origem)
    votes_normalization.normalize(carga(dataset, [voto()]))
    votos = CandidacyVotes.objects.get(candidacy=ana)
    assert admin_client.get("/admin/elections/candidacyvotes/").status_code == 200
    assert admin_client.get("/admin/elections/candidacyvotes/add/").status_code == 403
    apagar = f"/admin/elections/candidacyvotes/{votos.pk}/delete/"
    assert admin_client.get(apagar).status_code == 403
