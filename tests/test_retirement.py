"""Retirada pela fonte e lápide (ADR 0005, decisão 9), só para o TSE. Dados sintéticos.

Regras: candidatura que some de uma carga ÍNTEGRA (execução `succeeded` com linhas) é apagada,
junto com a pessoa se for a última, e com as linhas brutas do id nas cargas retidas (as do
consulta-cand e as do bruto de votos, ADR 0039); fica uma
lápide só com ids. Falha técnica e "arquivo igual" nunca apagam. Mais de `max(20, 1%)` retiradas
numa carga recusam a normalização inteira (disjuntor) até `--aceitar-retiradas`. Registro que
reaparece segue a fonte: volta e a lápide fica reativada. `apply_tombstones` reaplica as ativas
depois de um restore. Deputado da Câmara não é tocado (ADR 0022).
"""

import logging
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection
from django.utils import timezone

from apps.elections import normalization
from apps.elections.models import Candidacy, CandidacyVotes, Election, Person
from apps.sources import models as sources_models
from apps.sources.catalog import DATASETS
from apps.sources.models import Dataset, IngestionRun, RawRecord, Source

pytestmark = pytest.mark.django_db

HASH = "a" * 64

BASE = {
    "DT_GERACAO": "08/11/2026",
    "HH_GERACAO": "20:00:00",
    "ANO_ELEICAO": "2026",
    "CD_TIPO_ELEICAO": "2",
    "NM_TIPO_ELEICAO": "Eleição Ordinária",
    "NR_TURNO": "1",
    "CD_ELEICAO": "6259",
    "DS_ELEICAO": "Eleições Gerais Estaduais 2026",
    "DT_ELEICAO": "04/10/2026",
    "TP_ABRANGENCIA": "ESTADUAL",
    "SG_UF": "SP",
    "SG_UE": "SP",
    "NM_UE": "SÃO PAULO",
    "CD_CARGO": "6",
    "DS_CARGO": "DEPUTADO FEDERAL",
    "SQ_CANDIDATO": "1000000001",
    "NR_CANDIDATO": "12345",
    "NM_CANDIDATO": "Ana Civil de Teste",
    "NM_URNA_CANDIDATO": "Ana da Urna",
    "NM_SOCIAL_CANDIDATO": "#NULO",
    "CD_SITUACAO_CANDIDATURA": "-3",
    "DS_SITUACAO_CANDIDATURA": "#NE",
    "TP_AGREMIACAO": "PARTIDO ISOLADO",
    "NR_PARTIDO": "12",
    "SG_PARTIDO": "XYZ",
    "NM_PARTIDO": "Partido de Teste",
    "NR_FEDERACAO": "-1",
    "NM_FEDERACAO": "#NULO",
    "SG_FEDERACAO": "#NULO",
    "DS_COMPOSICAO_FEDERACAO": "#NULO",
    "SQ_COLIGACAO": "1",
    "NM_COLIGACAO": "PARTIDO ISOLADO",
    "DS_COMPOSICAO_COLIGACAO": "Partido de Teste",
    "SG_UF_NASCIMENTO": "SP",
    "DT_NASCIMENTO": "01/02/1980",
    "CD_SIT_TOT_TURNO": "-1",
    "DS_SIT_TOT_TURNO": "#NULO",
}


def ana():
    return dict(BASE)


def beto(turno=1):
    """Beto concorre à Presidência nos dois turnos (eleições diferentes, mesma pessoa)."""
    return {
        **BASE,
        "NR_TURNO": str(turno),
        "CD_ELEICAO": "6257" if turno == 1 else "6258",
        "DS_ELEICAO": "Eleição Geral Federal 2026",
        "TP_ABRANGENCIA": "FEDERAL",
        "SG_UF": "BR",
        "SG_UE": "BR",
        "NM_UE": "BRASIL",
        "CD_CARGO": "1",
        "DS_CARGO": "PRESIDENTE",
        "SQ_CANDIDATO": "1000000002",
        "NR_CANDIDATO": "13",
        "NM_URNA_CANDIDATO": "Beto da Urna",
    }


def gente(numero):
    """Uma pessoa distinta por número, todas na mesma eleição."""
    return {
        **BASE,
        "SQ_CANDIDATO": str(2000000000 + numero),
        "NR_CANDIDATO": str(10000 + numero),
        "NM_URNA_CANDIDATO": f"Gente {numero}",
    }


@pytest.fixture
def dataset():
    fonte = Source.objects.create(
        slug="tse",
        name="TSE",
        institution="Tribunal Superior Eleitoral",
        official_url="https://example.org",
        access_type=Source.AccessType.DOWNLOAD,
    )
    return Dataset.objects.create(
        source=fonte,
        slug="consulta-cand-2026",
        name="Consulta de candidatos 2026",
        url="https://example.org/consulta_cand_2026.zip",
        format=Dataset.Format.ZIP_CSV,
        allowed_columns=DATASETS[0]["allowed_columns"],
    )


def carga(dataset, linhas):
    run = IngestionRun.objects.create(
        dataset=dataset,
        source_url=dataset.url,
        state=IngestionRun.State.SUCCEEDED,
        finished_at=timezone.now(),
        sha256_original=HASH,
        rows_read=len(linhas),
        rows_loaded=len(linhas),
    )
    RawRecord.objects.bulk_create(
        [RawRecord(run=run, item_name="BRASIL.csv", values=v) for v in linhas]
    )
    return run


def carga_com_falha(dataset):
    return IngestionRun.objects.create(
        dataset=dataset,
        source_url=dataset.url,
        state=IngestionRun.State.FAILED,
        error_code=IngestionRun.ErrorCode.DOWNLOAD,
        finished_at=timezone.now(),
    )


def normalizar(*argumentos):
    saida = StringIO()
    call_command("normalize_tse", *argumentos, stdout=saida, stderr=saida)
    return saida.getvalue()


def reaplicar():
    saida = StringIO()
    call_command("apply_tombstones", stdout=saida, stderr=saida)
    return saida.getvalue()


def lapidas():
    """As lápides (`Tombstone` é lido só ao usar: cada teste falha por si, não a coleta)."""
    return sources_models.Tombstone.objects


ANA = "2026:1000000001:6259:1"
BETO_2O_TURNO = "2026:1000000002:6258:2"


# --- A retirada em si ---


def test_candidatura_ausente_de_carga_integra_apaga_tudo_e_deixa_a_lapide(dataset):
    carga(dataset, [ana(), beto()])
    normalizar()
    assert (Person.objects.count(), Candidacy.objects.count()) == (2, 2)  # controle

    segunda = carga(dataset, [beto()])
    normalizar()

    assert list(Person.objects.values_list("public_name", flat=True)) == ["Beto da Urna"]
    assert Candidacy.objects.count() == 1
    lapide = lapidas().get()
    assert lapide.source_key == ANA
    assert lapide.dataset_id == dataset.pk
    assert lapide.retired_in_run_id == segunda.pk
    assert lapide.retired_at is not None
    assert lapide.reinstated_at is None


def test_normalizar_de_novo_a_mesma_carga_nao_duplica_a_lapide(dataset):
    carga(dataset, [ana(), beto()])
    normalizar()
    carga(dataset, [beto()])
    normalizar()
    normalizar()
    assert lapidas().count() == 1


def test_pessoa_com_dois_turnos_so_perde_a_candidatura_retirada(dataset):
    carga(dataset, [beto(1), beto(2)])
    normalizar()
    carga(dataset, [beto(1)])
    normalizar()
    pessoa = Person.objects.get()
    assert pessoa.candidacies.count() == 1
    assert set(lapidas().values_list("source_key", flat=True)) == {BETO_2O_TURNO}


def test_linhas_brutas_do_id_somem_das_cargas_retidas_e_as_outras_ficam(dataset):
    primeira = carga(dataset, [ana(), beto()])
    normalizar()
    segunda = carga(dataset, [beto()])
    normalizar()
    nomes_na_primeira = {r.values["NM_URNA_CANDIDATO"] for r in primeira.raw_records.all()}
    assert nomes_na_primeira == {"Beto da Urna"}
    assert segunda.raw_records.count() == 1


def _votos_do_tse(dataset, *linhas):
    """Conjunto de votos do TSE (ADR 0039) com uma carga cujo bruto é uma linha por candidato."""
    definicao = next(d for d in DATASETS if d["slug"] == "votacao-candidato-munzona-2026")
    votos = Dataset.objects.create(
        source=dataset.source,
        slug=definicao["slug"],
        name=definicao["name"],
        url=definicao["url"],
        format=Dataset.Format.ZIP_CSV_SUM,
        allowed_columns=definicao["allowed_columns"],
    )
    carga(votos, [_voto(**linha) for linha in linhas])
    return votos


def _voto(sq, code, turno):
    return {
        "SQ_CANDIDATO": sq,
        "CD_ELEICAO": code,
        "NR_TURNO": turno,
        "QT_VOTOS_NOMINAIS": "10",
        "QT_VOTOS_NOMINAIS_VALIDOS": "10",
    }


ANA_VOTOS = {"sq": "1000000001", "code": "6259", "turno": "1"}
BETO_VOTOS = {"sq": "1000000002", "code": "6257", "turno": "1"}


def test_retirada_pelo_normalize_apaga_o_bruto_de_votos_da_candidata_e_so_dela(dataset):
    votos = _votos_do_tse(dataset, ANA_VOTOS, BETO_VOTOS)
    carga(dataset, [ana(), beto()])
    normalizar()
    carga(dataset, [beto()])
    normalizar()
    assert [r.values["SQ_CANDIDATO"] for r in RawRecord.objects.filter(run__dataset=votos)] == [
        "1000000002"
    ]


def test_apply_tombstones_apaga_de_novo_o_bruto_de_votos_restaurado_de_um_backup(dataset):
    votos = _votos_do_tse(dataset, ANA_VOTOS, BETO_VOTOS)
    carga(dataset, [ana(), beto()])
    normalizar()
    carga(dataset, [beto()])
    normalizar()
    # Simula o restore: a linha de votos da Ana volta do backup, a lápide da Ana segue ativa.
    carga(votos, [_voto(**ANA_VOTOS)])
    reaplicar()
    assert [r.values["SQ_CANDIDATO"] for r in RawRecord.objects.filter(run__dataset=votos)] == [
        "1000000002"
    ]


def _com_espacos(valor):
    return f" {valor} "


def _com_zeros_a_esquerda(valor):
    return f"000{valor}"


def _em_digitos_arabe_indicos(valor):
    return "".join(chr(0x0660 + int(digito)) for digito in valor)


@pytest.mark.parametrize(
    ("campo", "formato"),
    [
        ("SQ_CANDIDATO", _com_espacos),
        ("SQ_CANDIDATO", _com_zeros_a_esquerda),
        ("SQ_CANDIDATO", _em_digitos_arabe_indicos),
        ("ANO_ELEICAO", _com_espacos),
        ("ANO_ELEICAO", _em_digitos_arabe_indicos),
        ("CD_ELEICAO", _com_zeros_a_esquerda),
        ("NR_TURNO", _com_zeros_a_esquerda),
    ],
    ids=lambda parametro: getattr(parametro, "__name__", parametro).lstrip("_"),
)
def test_linha_bruta_com_formato_diferente_tambem_some_e_a_de_outro_candidato_fica(
    dataset, campo, formato
):
    """Caracteriza a leniência de `_raw_key` (decisão do dono, mantida): o `int()` direto faz a
    linha bruta do id retirado sumir mesmo com espaço, zero à esquerda ou dígitos de outra
    escrita. As linhas entram direto no bruto da carga retida (`bulk_create`), por simplicidade.
    A divergência real entre `_raw_key` e o parser da normalização (`tse.py`) são os dígitos
    árabe-índicos: o parser os recusa e o `int()` os aceita. Espaço e zero à esquerda o parser
    também aceita, com o mesmo valor; estão aqui para fixar que o `int()` os trata igual (e que
    uma comparação de string crua falharia). Formatos que o `int()` aceita e ficam SEM teste:
    `_` (`1_000`), `+`, float truncado vindo do JSON e bool."""
    primeira = carga(dataset, [ana(), beto()])
    normalizar()
    ana_fora_do_padrao = {**ana(), campo: formato(ana()[campo])}
    beto_fora_do_padrao = {**beto(), campo: formato(beto()[campo])}
    assert ana_fora_do_padrao[campo] != ana()[campo]  # controle: o formato mudou o valor
    RawRecord.objects.bulk_create(
        [
            RawRecord(run=primeira, item_name="BRASIL.csv", values=ana_fora_do_padrao),
            RawRecord(run=primeira, item_name="BRASIL.csv", values=beto_fora_do_padrao),
        ]
    )
    assert primeira.raw_records.count() == 4  # controle

    carga(dataset, [beto()])
    normalizar()

    assert lapidas().get().source_key == ANA
    restantes = list(primeira.raw_records.order_by("pk").values_list("values", flat=True))
    assert restantes == [beto(), beto_fora_do_padrao]


# --- O que NUNCA apaga ---


def test_carga_que_falhou_nunca_apaga(dataset):
    carga(dataset, [ana(), beto()])
    normalizar()
    carga_com_falha(dataset)
    normalizar()
    assert (Person.objects.count(), Candidacy.objects.count()) == (2, 2)
    assert lapidas().count() == 0


def test_arquivo_igual_com_zero_linhas_nunca_apaga(dataset):
    carga(dataset, [ana(), beto()])
    normalizar()
    carga(dataset, [])
    normalizar()
    assert (Person.objects.count(), Candidacy.objects.count()) == (2, 2)
    assert lapidas().count() == 0


# --- O disjuntor: max(20, 1% das candidaturas já normalizadas) ---


def _carga_com_retiradas(dataset, total, retiradas):
    carga(dataset, [gente(i) for i in range(total)])
    normalizar()
    assert Candidacy.objects.count() == total  # controle
    # Entra uma pessoa nova na mesma carga, para provar que NADA é gravado se for recusada.
    return carga(dataset, [gente(i) for i in range(retiradas, total)] + [gente(total + 1)])


@pytest.mark.parametrize(
    ("total", "retiradas", "passa"),
    [
        (100, 20, True),  # no mínimo de 20: passa
        (100, 21, False),  # 21 > 20: recusa
        (2500, 25, True),  # 1% de 2500 = 25: passa
        (2500, 26, False),  # 26 > 25: recusa
    ],
)
def test_limite_exato_passa_e_um_a_mais_recusa(dataset, total, retiradas, passa):
    _carga_com_retiradas(dataset, total, retiradas)
    if passa:
        normalizar()
        assert lapidas().count() == retiradas
        assert Candidacy.objects.count() == total - retiradas + 1
        return
    with pytest.raises(CommandError) as erro:
        normalizar()
    assert "--aceitar-retiradas" in str(erro.value)
    assert lapidas().count() == 0
    assert Candidacy.objects.count() == total
    assert not Person.objects.filter(tse_candidate_id=2000000000 + total + 1).exists()


def test_mensagem_do_disjuntor_so_tem_contagens(dataset):
    _carga_com_retiradas(dataset, 100, 21)
    with pytest.raises(CommandError) as erro:
        normalizar()
    mensagem = str(erro.value)
    assert "21" in mensagem
    assert "Gente" not in mensagem
    assert "20000000" not in mensagem


def test_aceitar_retiradas_libera_o_que_o_disjuntor_segurou(dataset):
    _carga_com_retiradas(dataset, 100, 21)
    with pytest.raises(CommandError):
        normalizar()
    normalizar("--aceitar-retiradas")
    assert lapidas().count() == 21
    assert Candidacy.objects.count() == 100 - 21 + 1


def test_o_passo_encadeado_do_agendador_nunca_aceita_retiradas_acima_do_limite(dataset):
    _carga_com_retiradas(dataset, 100, 21)
    with pytest.raises(normalization.RetirementsHeld):
        normalization.normalize_latest(dataset)
    assert lapidas().count() == 0


# --- Reaparecimento segue a fonte; reaplicação após restore ---


def test_reaparecimento_recria_o_registro_e_reativa_a_lapide(dataset):
    carga(dataset, [ana(), beto()])
    normalizar()
    carga(dataset, [beto()])
    normalizar()
    assert not Person.objects.filter(public_name="Ana da Urna").exists()  # controle

    carga(dataset, [ana(), beto()])
    normalizar()

    assert Person.objects.filter(public_name="Ana da Urna").exists()
    assert lapidas().get().reinstated_at is not None


def test_apply_tombstones_nao_apaga_o_que_foi_reativado(dataset):
    carga(dataset, [ana(), beto()])
    normalizar()
    carga(dataset, [beto()])
    normalizar()
    carga(dataset, [ana(), beto()])
    normalizar()
    reaplicar()
    assert Person.objects.filter(public_name="Ana da Urna").exists()


def test_retirar_de_novo_depois_de_reativar_torna_a_lapide_ativa(dataset):
    carga(dataset, [ana(), beto()])
    normalizar()
    carga(dataset, [beto()])
    normalizar()
    carga(dataset, [ana(), beto()])
    normalizar()
    quarta = carga(dataset, [beto()])
    normalizar()
    lapide = lapidas().get()
    assert lapide.reinstated_at is None
    assert lapide.retired_in_run_id == quarta.pk
    assert not Person.objects.filter(public_name="Ana da Urna").exists()


def test_restore_simulado_apply_tombstones_apaga_de_novo_e_e_idempotente(dataset):
    primeira = carga(dataset, [ana(), beto()])
    normalizar()
    carga(dataset, [beto()])
    normalizar()

    # Simula um backup antigo restaurado: o dado que a fonte retirou volta ao banco.
    eleicao = Election.objects.get(tse_code=6259)
    pessoa = Person.objects.create(
        cycle_year=2026, tse_candidate_id=1000000001, public_name="Ana da Urna"
    )
    Candidacy.objects.create(
        election=eleicao,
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
        ingestion_run=primeira,
        source_generated_at=timezone.now(),
    )
    RawRecord.objects.create(run=primeira, item_name="BRASIL.csv", values=ana())

    saida = reaplicar()
    assert "candidaturas apagadas 1" in saida
    assert not Person.objects.filter(public_name="Ana da Urna").exists()
    assert not RawRecord.objects.filter(values__SQ_CANDIDATO="1000000001").exists()
    assert Person.objects.filter(public_name="Beto da Urna").exists()

    assert "candidaturas apagadas 0" in reaplicar()


# --- A camada de votos (ADR 0039) ---


def _com_votos(run):
    """Uma linha de `CandidacyVotes` por candidatura, como a normalização de votos a deixaria."""
    CandidacyVotes.objects.bulk_create(
        CandidacyVotes(
            candidacy=candidatura,
            nominal_votes=10,
            valid_votes=10,
            destination="Válido",
            rows_summed=1,
            ingestion_run=run,
            source_generated_at=timezone.now(),
        )
        for candidatura in Candidacy.objects.all()
    )


def _votos_de_gente(numero):
    return {"sq": str(2000000000 + numero), "code": "6259", "turno": "1"}


def test_retirada_apaga_a_linha_de_votos_da_candidatura_e_so_dela(dataset):
    carga(dataset, [ana(), beto()])
    normalizar()
    votos = _votos_do_tse(dataset)
    _com_votos(IngestionRun.objects.get(dataset=votos))
    assert CandidacyVotes.objects.count() == 2  # controle: o efeito existe antes da retirada

    carga(dataset, [beto()])
    normalizar()

    # `count()` sem JOIN: uma linha de votos órfã não apareceria numa consulta por candidatura.
    assert CandidacyVotes.objects.count() == 1
    assert CandidacyVotes.objects.get().candidacy.person.public_name == "Beto da Urna"


def test_disjuntor_segura_tambem_a_camada_de_votos_e_aceitar_retiradas_a_libera(dataset):
    total, retiradas, nao_retiradas = 100, 21, 5
    carga(dataset, [gente(i) for i in range(total)])
    normalizar()
    # Bruto de votos dos 21 que serão retirados e de mais 5 que ficam: a retirada tem de apagar
    # só os 21 (um apagar-tudo também daria 0).
    votos = _votos_do_tse(dataset, *[_votos_de_gente(i) for i in range(retiradas + nao_retiradas)])
    _com_votos(IngestionRun.objects.get(dataset=votos))

    def camadas():
        brutos = RawRecord.objects.filter(run__dataset=votos).count()
        return CandidacyVotes.objects.count(), brutos

    assert camadas() == (100, 26)  # controle: as duas camadas têm o que apagar

    # Entra uma pessoa nova na mesma carga (como em `_carga_com_retiradas`) para provar que
    # NADA é gravado nem apagado quando o disjuntor recusa.
    carga(dataset, [gente(i) for i in range(retiradas, total)] + [gente(total + 1)])
    with pytest.raises(CommandError) as erro:
        normalizar()
    assert "--aceitar-retiradas" in str(erro.value)  # recusou pelo disjuntor, não por outro erro
    assert camadas() == (100, 26)

    normalizar("--aceitar-retiradas")
    assert camadas() == (79, 5)


def test_apply_tombstones_soma_as_linhas_brutas_do_consulta_cand_e_dos_votos(dataset):
    votos = _votos_do_tse(dataset, ANA_VOTOS, BETO_VOTOS)
    carga(dataset, [ana(), beto()])
    normalizar()
    carga(dataset, [beto()])
    normalizar()
    # Simula o restore: 1 linha da Ana volta no consulta-cand e 2 no bruto de votos (duas
    # zonas); a lápide da Ana segue ativa. Os números diferem para a soma não passar por 1 só.
    carga(dataset, [ana()])
    carga(votos, [_voto(**ANA_VOTOS), _voto(**ANA_VOTOS)])
    assert RawRecord.objects.filter(values__SQ_CANDIDATO="1000000001").count() == 3  # controle

    saida = reaplicar()

    assert "candidaturas apagadas 0, pessoas apagadas 0, linhas brutas apagadas 3." in saida
    assert not RawRecord.objects.filter(values__SQ_CANDIDATO="1000000001").exists()
    # O Beto não é tocado: 1 linha em cada uma das duas cargas do consulta-cand e 1 nos votos.
    assert RawRecord.objects.filter(values__SQ_CANDIDATO="1000000002").count() == 3


# --- O que o público vê ---


def test_pessoa_retirada_some_do_perfil_e_da_busca(dataset, client):
    carga(dataset, [ana(), beto()])
    normalizar()
    perfil = "/internal/v1/pessoas/2026-1000000001/"
    assert client.get(perfil).status_code == 200  # controle
    assert "Ana da Urna" in client.get("/internal/v1/busca/?q=Ana").content.decode()  # controle

    carga(dataset, [beto()])
    normalizar()

    assert client.get(perfil).status_code == 404
    assert "Ana da Urna" not in client.get("/internal/v1/busca/?q=Ana").content.decode()


# --- Deputado da Câmara não é tocado (ADR 0022: sumir da lista de exercício não é retirada) ---


def deputado(id, nome):
    return {
        "id": id,
        "uri": f"https://dadosabertos.camara.leg.br/api/v2/deputados/{id}",
        "nome": nome,
        "siglaPartido": "XYZ",
        "siglaUf": "SP",
        "idLegislatura": 57,
    }


def test_deputado_que_some_da_lista_de_exercicio_continua_e_nao_gera_lapide():
    from apps.legislature.models import Deputy

    fonte = Source.objects.create(
        slug="camara",
        name="Câmara",
        institution="Câmara dos Deputados",
        official_url="https://example.org",
        access_type=Source.AccessType.API,
    )
    camara = Dataset.objects.create(
        source=fonte,
        slug="deputados",
        name="Deputados em exercício",
        url="https://example.org/deputados",
        format=Dataset.Format.JSON,
        allowed_columns=DATASETS[-1]["allowed_columns"],
    )
    carga(camara, [deputado(1, "Ana da Câmara"), deputado(2, "Beto da Câmara")])
    call_command("normalize_camara", stdout=StringIO())
    assert Deputy.objects.count() == 2  # controle

    carga(camara, [deputado(2, "Beto da Câmara")])
    call_command("normalize_camara", stdout=StringIO())

    assert Deputy.objects.count() == 2
    assert lapidas().count() == 0


# --- A lápide não guarda dado pessoal ---


def test_lapide_so_tem_campos_de_origem_e_datas():
    campos = {campo.name for campo in sources_models.Tombstone._meta.get_fields()}
    esperado = {"id", "dataset", "source_key", "retired_at", "retired_in_run", "reinstated_at"}
    assert campos == esperado


# --- P-46: falha do apply_tombstones sai como mensagem curta, sem o erro do banco ---

NOME_CIVIL = "Nome Civil Ficticio"


def _mensagem_de_falha(classe):
    return (
        f"A reaplicação das lápides falhou ({classe}). Parte pode ter sido aplicada. "
        "Não suba o web; rode de novo até terminar sem erro (repetir é seguro)."
    )


def _restaurado_do_backup(dataset):
    """Estado depois de um restore: lápides ativas e o dado apagado de volta, nas duas fontes."""
    from apps.legislature.models import Deputy

    run = carga(dataset, [ana()])
    normalizar()
    fonte = Source.objects.create(
        slug="camara",
        name="Câmara",
        institution="Câmara dos Deputados",
        official_url="https://example.org",
        access_type=Source.AccessType.API,
    )
    camara = Dataset.objects.create(
        source=fonte,
        slug="deputados-identidade",
        name="Identidade dos deputados",
        url="https://example.org/deputados.csv",
        format=Dataset.Format.CSV,
        allowed_columns=["uri", "nomeCivil", "dataNascimento", "ufNascimento"],
    )
    run_camara = carga(camara, [])
    deputada = Deputy.objects.create(
        legislature_id=57,
        camara_id=1,
        name="Ana da Câmara",
        party_acronym="XYZ",
        state="SP",
        civil_name=NOME_CIVIL,
        ingestion_run=run_camara,
    )
    lapidas().create(dataset=dataset, source_key=ANA, retired_in_run=run)
    lapidas().create(dataset=camara, source_key="1", retired_in_run=run_camara)
    assert Person.objects.count() == 1 and Candidacy.objects.count() == 1
    return camara, deputada


def _sql(*comandos):
    with connection.cursor() as cursor:
        # As FKs adiadas do Django impedem DDL na mesma transação do teste.
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        for comando in comandos:
            cursor.execute(comando)


def _falha_do_comando(capsys, caplog):
    """Roda o comando esperando falha e devolve o `CommandError` e tudo o que foi escrito."""
    caplog.set_level(logging.DEBUG)
    capsys.readouterr()
    caplog.clear()
    saida, erros = StringIO(), StringIO()
    with pytest.raises(CommandError) as erro:
        call_command("apply_tombstones", stdout=saida, stderr=erros)
    do_processo = capsys.readouterr()
    canais = saida.getvalue() + erros.getvalue() + do_processo.out + do_processo.err + caplog.text
    assert erro.value.__cause__ is None and erro.value.__context__ is None
    return erro.value, canais


def test_apply_tombstones_recusado_na_camara_nao_mostra_a_linha_do_banco(dataset, capsys, caplog):
    from apps.legislature import deputy_identity_retirement

    camara, deputada = _restaurado_do_backup(dataset)
    _sql(
        f"ALTER TABLE {deputada._meta.db_table} ADD CONSTRAINT p46_recusa CHECK (civil_name <> '')"
    )
    with pytest.raises(IntegrityError) as bruto:
        deputy_identity_retirement.erase(camara, {"1"})
    # A premissa: o banco escreve a linha no DETAIL (a nova, já sem o nome civil).
    assert "Ana da Câmara" in str(bruto.value)
    assert NOME_CIVIL not in str(bruto.value)

    erro, canais = _falha_do_comando(capsys, caplog)

    assert str(erro) == _mensagem_de_falha("IntegrityError")
    assert "Ana da Câmara" not in canais and "p46_recusa" not in canais
    assert Candidacy.objects.count() == 0 and Person.objects.count() == 0  # o TSE foi aplicado
    deputada.refresh_from_db()
    assert deputada.civil_name == NOME_CIVIL


def test_apply_tombstones_recusado_no_tse_nao_segue_para_a_camara(dataset, capsys, caplog):
    camara, deputada = _restaurado_do_backup(dataset)
    _sql(
        f"CREATE TABLE p46_ref (person_id bigint REFERENCES {Person._meta.db_table} (id))",
        f"INSERT INTO p46_ref SELECT id FROM {Person._meta.db_table}",  # noqa: S608
    )

    erro, canais = _falha_do_comando(capsys, caplog)

    assert str(erro) == _mensagem_de_falha("IntegrityError")
    assert "p46_ref" not in canais
    assert Person.objects.count() == 1 and Candidacy.objects.count() == 1
    deputada.refresh_from_db()
    assert deputada.civil_name == NOME_CIVIL


def test_apply_tombstones_com_erro_inesperado_mostra_so_a_classe(
    dataset, monkeypatch, capsys, caplog
):
    from apps.elections import retirement

    _restaurado_do_backup(dataset)

    # Classe criada aqui: um `except` mais estreito que `Exception` não a pega.
    class FalhaInesperada(Exception):
        pass

    def falha(*args):
        raise FalhaInesperada("DETAIL: SEGREDO-DE-TESTE")

    monkeypatch.setattr(retirement, "erase", falha)

    erro, canais = _falha_do_comando(capsys, caplog)

    assert str(erro) == _mensagem_de_falha("FalhaInesperada")
    assert "SEGREDO-DE-TESTE" not in canais
