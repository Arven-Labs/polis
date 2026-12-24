"""Testes do cadastro inicial (`seed_sources`) e da allowlist do TSE (ADR 0005 e 0008).

A lista de 50 colunas é o esquema medido de `consulta_cand_2026` (project/fontes/tse.md).
"""

from io import StringIO

import pytest
from django.conf import settings
from django.core.management import call_command

from apps.sources import catalog
from apps.sources.models import Dataset, Source
from apps.sources.zip_csv import ZipCsvReader

pytestmark = pytest.mark.django_db

ESQUEMA_MEDIDO = (
    "DT_GERACAO HH_GERACAO ANO_ELEICAO CD_TIPO_ELEICAO NM_TIPO_ELEICAO NR_TURNO CD_ELEICAO "
    "DS_ELEICAO DT_ELEICAO TP_ABRANGENCIA SG_UF SG_UE NM_UE CD_CARGO DS_CARGO SQ_CANDIDATO "
    "NR_CANDIDATO NM_CANDIDATO NM_URNA_CANDIDATO NM_SOCIAL_CANDIDATO NR_CPF_CANDIDATO DS_EMAIL "
    "CD_SITUACAO_CANDIDATURA DS_SITUACAO_CANDIDATURA TP_AGREMIACAO NR_PARTIDO SG_PARTIDO "
    "NM_PARTIDO NR_FEDERACAO NM_FEDERACAO SG_FEDERACAO DS_COMPOSICAO_FEDERACAO SQ_COLIGACAO "
    "NM_COLIGACAO DS_COMPOSICAO_COLIGACAO SG_UF_NASCIMENTO DT_NASCIMENTO "
    "NR_TITULO_ELEITORAL_CANDIDATO CD_GENERO DS_GENERO CD_GRAU_INSTRUCAO DS_GRAU_INSTRUCAO "
    "CD_ESTADO_CIVIL DS_ESTADO_CIVIL CD_COR_RACA DS_COR_RACA CD_OCUPACAO DS_OCUPACAO "
    "CD_SIT_TOT_TURNO DS_SIT_TOT_TURNO"
).split()

# ADR 0005: decisão 1 (CPF, título, e-mail) e decisão 4 (demográficos). O nome civil, a data e a
# UF de nascimento saíram desta lista no ADR 0047: entram como INTERNAS (nunca expostas).
EXCLUIDAS = {
    "NR_CPF_CANDIDATO",
    "DS_EMAIL",
    "NR_TITULO_ELEITORAL_CANDIDATO",
    "CD_GENERO",
    "DS_GENERO",
    "CD_GRAU_INSTRUCAO",
    "DS_GRAU_INSTRUCAO",
    "CD_ESTADO_CIVIL",
    "DS_ESTADO_CIVIL",
    "CD_COR_RACA",
    "DS_COR_RACA",
    "CD_OCUPACAO",
    "DS_OCUPACAO",
}

URL_TSE = "https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/consulta_cand_2026.zip"

# `deputados.csv` (Câmara), medido em 2026-12-24 (`project/fontes/camara.md`): 13 colunas, 7.891
# linhas, 1,3 MB, regenerado de madrugada. Não há coluna `id`: o identificador está no fim da `uri`.
ESQUEMA_DEPUTADOS_CSV = (
    "uri nome idLegislaturaInicial idLegislaturaFinal nomeCivil cpf siglaSexo urlRedeSocial "
    "urlWebsite dataNascimento dataFalecimento ufNascimento municipioNascimento"
).split()


def seed():
    saida = StringIO()
    call_command("seed_sources", stdout=saida)
    return saida.getvalue()


def dataset_tse():
    return Dataset.objects.get(source__slug="tse", slug="consulta-cand-2026")


# --- Contrato da allowlist (ADR 0005, decisões 1 e 4) ---


def test_o_esquema_medido_tem_50_colunas_sem_repeticao():
    assert len(ESQUEMA_MEDIDO) == 50
    assert len(set(ESQUEMA_MEDIDO)) == 50


def test_allowlist_do_tse_tem_37_colunas_sem_repeticao():
    colunas = catalog.DATASETS[0]["allowed_columns"]
    assert len(colunas) == 37
    assert len(set(colunas)) == 37


def test_allowlist_so_usa_colunas_do_esquema_medido():
    colunas = catalog.DATASETS[0]["allowed_columns"]
    assert set(colunas) <= set(ESQUEMA_MEDIDO)


def test_allowlist_nao_traz_nenhuma_das_13_colunas_excluidas():
    colunas = set(catalog.DATASETS[0]["allowed_columns"])
    assert colunas & EXCLUIDAS == set()
    assert colunas == set(ESQUEMA_MEDIDO) - EXCLUIDAS


def test_allowlist_mantem_identificacao_publica_e_situacao():
    colunas = set(catalog.DATASETS[0]["allowed_columns"])
    assert {"SQ_CANDIDATO", "NM_URNA_CANDIDATO", "NM_SOCIAL_CANDIDATO"} <= colunas
    assert {"SG_PARTIDO", "DS_CARGO", "DS_SITUACAO_CANDIDATURA", "DS_SIT_TOT_TURNO"} <= colunas
    assert {"DT_GERACAO", "HH_GERACAO"} <= colunas


def test_o_tse_le_nome_civil_data_e_uf_de_nascimento_como_colunas_internas():
    # ADR 0047: os três atributos da ligação parlamentar × TSE entram internos, nunca expostos.
    colunas = catalog.DATASETS[0]["internal_columns"]
    assert colunas == ["NM_CANDIDATO", "DT_NASCIMENTO", "SG_UF_NASCIMENTO"]
    assert set(colunas) <= set(catalog.DATASETS[0]["allowed_columns"])


def test_o_leitor_aceita_a_allowlist_do_catalogo():
    ZipCsvReader("nao-importa.zip", catalog.DATASETS[0]["allowed_columns"])


# --- O que o seed cria ---


def test_seed_cria_as_tres_fontes_e_os_conjuntos_do_tse_da_camara_e_do_senado():
    seed()
    assert set(Source.objects.values_list("slug", flat=True)) == {"camara", "senado", "tse"}
    assert {str(d) for d in Dataset.objects.all()} == {
        "tse/consulta-cand-2026",
        "tse/votacao-candidato-munzona-2026",
        "camara/deputados",
        "camara/deputados-identidade",
        "camara/votacoes-2026",
        "camara/votos-2026",
        "camara/votacoes-proposicoes-2026",
        "camara/votacoes-objetos-2026",
        "camara/proposicoes-tramitacoes-2026",
        "senado/senadores",
        "senado/senadores-identidade",
        "senado/votacoes",
        "senado/processos",
        "senado/informes",
    }
    assert str(dataset_tse()) == "tse/consulta-cand-2026"


def test_os_conjuntos_sem_licenca_declarada_nascem_desabilitados_e_sem_justificativa():
    seed()
    conjuntos = Dataset.objects.filter(source__slug__in=("camara", "senado"))
    assert conjuntos.count() == 12
    for conjunto in conjuntos:
        assert conjunto.enabled is False
        assert conjunto.license_basis == Dataset.LicenseBasis.OWNER_DECISION
        assert conjunto.license_justification == "", "a justificativa é do dono, no admin"


def test_senadores_identidade_le_a_allowlist_de_4_campos_e_nasce_desabilitado():
    seed()
    conjunto = Dataset.objects.get(source__slug="senado", slug="senadores-identidade")
    assert conjunto.format == Dataset.Format.JSON_SENADO_SENADOR
    assert conjunto.url == "https://legis.senado.leg.br/dadosabertos/senador"
    assert conjunto.allowed_columns == [
        "CodigoParlamentar",
        "NomeCompletoParlamentar",
        "DataNascimento",
        "UfNaturalidade",
    ]
    assert conjunto.internal_columns == [
        "NomeCompletoParlamentar",
        "DataNascimento",
        "UfNaturalidade",
    ]
    assert conjunto.license_basis == Dataset.LicenseBasis.OWNER_DECISION
    assert conjunto.enabled is False
    assert conjunto.schedule_interval_hours == 24
    assert conjunto.earliest_hour_utc == 8


def test_o_catalogo_do_senado_tem_nome_civil_interno_na_lista_e_no_detalhe():
    seed()
    senadores = Dataset.objects.get(source__slug="senado", slug="senadores")
    assert senadores.allowed_columns == [
        "CodigoParlamentar",
        "NomeParlamentar",
        "SiglaPartidoParlamentar",
        "UfParlamentar",
        "NomeCompletoParlamentar",
    ]
    assert senadores.internal_columns == ["NomeCompletoParlamentar"]
    assert senadores.enabled is False


def test_o_agendador_normaliza_a_identidade_dos_senadores_depois_da_coleta():
    from django.utils.module_loading import import_string

    assert settings.NORMALIZERS["senado/senadores-identidade"] == (
        "apps.legislature.senator_identity_normalization.normalize_latest"
    )
    assert callable(import_string(settings.NORMALIZERS["senado/senadores-identidade"]))
    assert "senado/senadores-identidade" not in settings.RETIREMENT_DATASETS


def test_deputados_em_massa_leem_so_a_allowlist_de_identidade_e_nascem_desabilitados():
    seed()
    conjunto = Dataset.objects.get(source__slug="camara", slug="deputados-identidade")
    assert conjunto.format == Dataset.Format.CSV
    # Medido em 2026-12-24: 13 colunas, 7.891 linhas, 1,3 MB, regenerado de madrugada.
    assert conjunto.url == (
        "https://dadosabertos.camara.leg.br/arquivos/deputados/csv/deputados.csv"
    )
    assert conjunto.allowed_columns == ["uri", "nomeCivil", "dataNascimento", "ufNascimento"]
    assert conjunto.internal_columns == ["nomeCivil", "dataNascimento", "ufNascimento"]
    # Minimização (ADR 0005 e 0047): `cpf` e o resto das 13 colunas medidas ficam de fora.
    for fora in (
        "cpf",
        "nome",
        "idLegislaturaInicial",
        "idLegislaturaFinal",
        "siglaSexo",
        "urlRedeSocial",
        "urlWebsite",
        "dataFalecimento",
        "municipioNascimento",
    ):
        assert fora not in conjunto.allowed_columns
    assert conjunto.license_basis == Dataset.LicenseBasis.OWNER_DECISION
    assert conjunto.enabled is False
    assert conjunto.schedule_interval_hours == 24
    assert conjunto.earliest_hour_utc == 8


def test_o_esquema_medido_de_deputados_csv_tem_13_colunas_sem_repeticao():
    assert len(ESQUEMA_DEPUTADOS_CSV) == 13
    assert len(set(ESQUEMA_DEPUTADOS_CSV)) == 13


def test_a_allowlist_de_identidade_so_usa_colunas_do_esquema_medido():
    permitidas = next(
        d["allowed_columns"] for d in catalog.DATASETS if d["slug"] == "deputados-identidade"
    )
    assert len(permitidas) == 4
    assert len(set(permitidas)) == 4
    assert set(permitidas) <= set(ESQUEMA_DEPUTADOS_CSV)
    assert set(permitidas) == {"uri", "nomeCivil", "dataNascimento", "ufNascimento"}
    assert "cpf" not in permitidas


def test_o_leitor_descarta_o_cpf_e_as_demais_colunas_de_deputados_csv(tmp_path):
    from apps.sources.plain_csv import PlainCsvReader

    permitidas = next(
        d["allowed_columns"] for d in catalog.DATASETS if d["slug"] == "deputados-identidade"
    )
    canario = "CANARIO-CPF-NAO-VAZAR"
    linha = [
        "https://dadosabertos.camara.leg.br/api/v2/deputados/204554",
        "Ana da Câmara",
        "57",
        "57",
        "Ana Civil",
        canario,
        "F",
        "https://example.org/rede",
        "https://example.org/site",
        "1980-03-04",
        "",
        "SP",
        "Cidade",
    ]
    assert len(linha) == len(ESQUEMA_DEPUTADOS_CSV)
    caminho = tmp_path / "deputados.csv"
    caminho.write_text(
        "\ufeff" + ";".join(ESQUEMA_DEPUTADOS_CSV) + "\r\n" + ";".join(linha) + "\r\n",
        encoding="utf-8",
    )

    leitor = PlainCsvReader(str(caminho), permitidas)
    linhas = list(leitor.rows())

    assert len(linhas) == 1
    _, valores = linhas[0]
    assert valores == {
        "uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/204554",
        "nomeCivil": "Ana Civil",
        "dataNascimento": "1980-03-04",
        "ufNascimento": "SP",
    }
    assert leitor.ignored_columns == set(ESQUEMA_DEPUTADOS_CSV) - set(permitidas)
    assert canario not in repr(valores) and canario not in repr(linhas)
    assert leitor.rows_read == 1


def test_o_agendador_normaliza_a_identidade_dos_deputados_depois_da_coleta():
    from django.utils.module_loading import import_string

    assert settings.NORMALIZERS["camara/deputados-identidade"] == (
        "apps.legislature.deputy_identity_normalization.normalize_latest"
    )
    assert callable(import_string(settings.NORMALIZERS["camara/deputados-identidade"]))


def test_votacoes_do_senado_so_leem_a_allowlist_combinada_e_coletam_uma_vez_por_dia():
    seed()
    votacoes = Dataset.objects.get(source__slug="senado", slug="votacoes")
    assert votacoes.format == Dataset.Format.JSON_SENADO_VOTACOES
    # O cliente não envia `Accept`: o sufixo `.json` escolhe o formato (medido em 2026-11-13).
    assert votacoes.url == "https://legis.senado.leg.br/dadosabertos/votacao.json"
    assert votacoes.allowed_columns == [
        "codigoSessaoVotacao",
        "dataSessao",
        "sigla",
        "numero",
        "ano",
        "identificacao",
        "ementa",
        "resultadoVotacao",
        "votacaoSecreta",
        "totalVotosSim",
        "totalVotosNao",
        "totalVotosAbstencao",
        "idProcesso",
        "codigoMateria",
        "codigoParlamentar",
        "nomeParlamentar",
        "siglaPartidoParlamentar",
        "siglaUFParlamentar",
        "siglaVotoParlamentar",
    ]
    # Minimização (ADR 0005): sexo, texto livre do voto e o informe legislativo ficam de fora.
    for fora in ("sexoParlamentar", "descricaoVotoParlamentar", "informeLegislativo"):
        assert fora not in votacoes.allowed_columns
    assert votacoes.internal_columns == []
    assert votacoes.schedule_interval_hours == 24
    assert votacoes.earliest_hour_utc == 8


def test_votacoes_da_camara_leem_so_a_allowlist_e_coletam_uma_vez_por_dia():
    seed()
    votacoes = Dataset.objects.get(source__slug="camara", slug="votacoes-2026")
    assert votacoes.format == Dataset.Format.CSV
    # Medido em 2026-11-24: 20 colunas, 9.153 votações, 5,6 MB, regeneradas às 06:50 GMT.
    assert votacoes.url == (
        "https://dadosabertos.camara.leg.br/arquivos/votacoes/csv/votacoes-2026.csv"
    )
    assert votacoes.allowed_columns == [
        "id",
        "data",
        "dataHoraRegistro",
        "siglaOrgao",
        "aprovacao",
        "votosSim",
        "votosNao",
        "votosOutros",
        "descricao",
        "ultimaApresentacaoProposicao_idProposicao",
    ]
    # Minimização (ADR 0005): as `uri*`, o órgão e o evento por id, e a abertura e a
    # apresentação (texto longo, com quebra de linha) ficam de fora.
    for fora in (
        "uri",
        "uriOrgao",
        "uriEvento",
        "idOrgao",
        "idEvento",
        "ultimaAberturaVotacao_descricao",
        "ultimaApresentacaoProposicao_descricao",
        "ultimaApresentacaoProposicao_uriProposicao",
    ):
        assert fora not in votacoes.allowed_columns
    assert votacoes.internal_columns == []
    assert votacoes.license_basis == Dataset.LicenseBasis.OWNER_DECISION
    assert votacoes.enabled is False
    assert votacoes.schedule_interval_hours == 24
    assert votacoes.earliest_hour_utc == 8


def test_votos_da_camara_leem_so_a_allowlist_e_nunca_a_identidade_do_deputado():
    seed()
    votos = Dataset.objects.get(source__slug="camara", slug="votos-2026")
    assert votos.format == Dataset.Format.CSV
    # Medido em 2026-11-24: 12 colunas, 57.855 votos, 19,2 MB.
    assert votos.url == (
        "https://dadosabertos.camara.leg.br/arquivos/votacoesVotos/csv/votacoesVotos-2026.csv"
    )
    assert votos.allowed_columns == [
        "idVotacao",
        "dataHoraVoto",
        "voto",
        "deputado_id",
        "deputado_siglaPartido",
        "deputado_idLegislatura",
    ]
    # ADR 0005: nome, uri, uri do partido, UF e foto do deputado nunca entram.
    for fora in (
        "uriVotacao",
        "deputado_nome",
        "deputado_uri",
        "deputado_uriPartido",
        "deputado_siglaUf",
        "deputado_urlFoto",
    ):
        assert fora not in votos.allowed_columns
    assert votos.internal_columns == []
    assert votos.license_basis == Dataset.LicenseBasis.OWNER_DECISION
    assert votos.enabled is False
    assert votos.schedule_interval_hours == 24
    assert votos.earliest_hour_utc == 8


COLUNAS_PROPOSICOES = [
    "idVotacao",
    "proposicao_id",
    "proposicao_titulo",
    "proposicao_ementa",
    "proposicao_siglaTipo",
    "proposicao_numero",
    "proposicao_ano",
]


@pytest.mark.parametrize(
    ("slug", "arquivo", "pasta"),
    [
        ("votacoes-proposicoes-2026", "votacoesProposicoes-2026", "votacoesProposicoes"),
        ("votacoes-objetos-2026", "votacoesObjetos-2026", "votacoesObjetos"),
    ],
)
def test_proposicoes_das_votacoes_da_camara_leem_so_a_allowlist_e_nascem_desabilitadas(
    slug, arquivo, pasta
):
    seed()
    conjunto = Dataset.objects.get(source__slug="camara", slug=slug)
    assert conjunto.format == Dataset.Format.CSV
    # Medido em 2026-11-26 (`fontes/camara.md`, Rodada 4): 12 colunas, regeneradas às 07:11 e
    # 07:23 GMT.
    assert conjunto.url == f"https://dadosabertos.camara.leg.br/arquivos/{pasta}/csv/{arquivo}.csv"
    assert conjunto.allowed_columns == COLUNAS_PROPOSICOES
    # Minimização (ADR 0005): `uri*`, a data e a descrição (a votação já as tem) e o código do
    # tipo (a sigla basta) ficam de fora.
    for fora in ("uriVotacao", "proposicao_uri", "data", "descricao", "proposicao_codTipo"):
        assert fora not in conjunto.allowed_columns
    assert conjunto.internal_columns == []
    assert conjunto.license_basis == Dataset.LicenseBasis.OWNER_DECISION
    assert conjunto.enabled is False
    assert conjunto.schedule_interval_hours == 24
    assert conjunto.earliest_hour_utc == 8


def test_tramitacoes_das_proposicoes_da_camara_leem_so_a_allowlist_e_nascem_desabilitadas():
    seed()
    conjunto = Dataset.objects.get(source__slug="camara", slug="proposicoes-tramitacoes-2026")
    assert conjunto.format == Dataset.Format.CSV
    # Medido em 2026-11-27 (`fontes/camara.md`, Rodada 5): 14 colunas, 118.724 linhas, 38,5 MB.
    assert conjunto.url == (
        "https://dadosabertos.camara.leg.br/arquivos/proposicoesTramitacoes/csv/"
        "proposicoesTramitacoes-2026.csv"
    )
    assert conjunto.allowed_columns == [
        "uriProposicao",
        "sequencia",
        "dataHora",
        "siglaOrgao",
        "descricaoTramitacao",
    ]
    # Minimização (ADR 0005 e 0034): `despacho` cita agentes públicos pelo nome; `idTramitacao`
    # não é chave; o resto a proposição e o órgão já têm.
    for fora in (
        "despacho",
        "idTramitacao",
        "siglaTipo",
        "numero",
        "ano",
        "uriOrgao",
        "regime",
        "codSituacao",
        "url",
    ):
        assert fora not in conjunto.allowed_columns
    assert conjunto.internal_columns == []
    assert conjunto.license_basis == Dataset.LicenseBasis.OWNER_DECISION
    assert conjunto.enabled is False
    assert conjunto.schedule_interval_hours == 24
    assert conjunto.earliest_hour_utc == 8


def test_o_agendador_normaliza_as_tramitacoes_das_proposicoes_da_camara_depois_da_coleta():
    assert (
        settings.NORMALIZERS["camara/proposicoes-tramitacoes-2026"]
        == "apps.legislature.camara_tramitacao_normalization.normalize_latest"
    )


@pytest.mark.parametrize("slug", ["votacoes-proposicoes-2026", "votacoes-objetos-2026"])
def test_o_agendador_normaliza_as_proposicoes_das_votacoes_da_camara_depois_da_coleta(slug):
    assert (
        settings.NORMALIZERS[f"camara/{slug}"]
        == "apps.legislature.camara_proposition_normalization.normalize_latest"
    )


def test_processos_do_senado_so_leem_a_allowlist_do_adr_0036_e_nao_coletam_antes_das_10h_utc():
    # A ordem em relação às votações NÃO é garantida pelo catálogo: o piso de hora só impede a
    # coleta antes das 10:00 GMT. Quem a garante é o agendador (`test_scheduling.py`, ADR 0036).
    seed()
    processos = Dataset.objects.get(source__slug="senado", slug="processos")
    assert processos.url == "https://legis.senado.leg.br/dadosabertos/processo.json"
    assert processos.format == Dataset.Format.JSON_SENADO_PROCESS
    assert processos.allowed_columns == [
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
    assert processos.internal_columns == []
    assert processos.schedule_interval_hours == 24
    assert processos.earliest_hour_utc == 10


def test_o_catalogo_nao_deixa_o_processo_ler_autoria_nem_apelido():
    seed()
    processos = Dataset.objects.get(source__slug="senado", slug="processos")
    assert not {"autoria", "apelido"} & set(processos.allowed_columns)


def test_informes_do_senado_so_leem_as_6_colunas_do_adr_0037_e_nascem_desabilitados():
    # A ordem em relação às votações NÃO é garantida pelo catálogo: quem a garante é o agendador
    # (`test_scheduling.py`, ADR 0037, decisão 10).
    seed()
    informes = Dataset.objects.get(source__slug="senado", slug="informes")
    assert informes.name == "Informes legislativos dos processos do Senado citados pelas votações"
    assert informes.url == "https://legis.senado.leg.br/dadosabertos/processo"
    assert informes.format == Dataset.Format.JSON_SENADO_STEP == "json_senado_step"
    assert informes.allowed_columns == [
        "processo",
        "id",
        "data",
        "colegiado_sigla",
        "ente_sigla",
        "situacao_sigla",
    ]
    assert informes.internal_columns == []
    assert informes.license_basis == Dataset.LicenseBasis.OWNER_DECISION
    assert (informes.license_id, informes.license_url, informes.license_check_url) == ("", "", "")
    assert informes.license_justification == ""
    assert informes.enabled is False
    assert informes.schedule_interval_hours == 24
    assert informes.earliest_hour_utc == 10


def test_o_catalogo_nao_deixa_os_informes_ler_descricao_nome_nem_autoria():
    seed()
    informes = Dataset.objects.get(source__slug="senado", slug="informes")
    fora = {"descricao", "documentosAssociados", "autoria", "nome", "colegiado_nome", "ente_nome"}
    assert not fora & set(informes.allowed_columns)


def test_o_agendador_normaliza_as_votacoes_do_senado_depois_da_coleta():
    assert (
        settings.NORMALIZERS["senado/votacoes"]
        == "apps.legislature.senate_voting_normalization.normalize_latest"
    )


def test_fontes_nascem_medidas_e_sem_integracao():
    seed()
    assert set(Source.objects.values_list("status", flat=True)) == {Source.Status.MEASURED}


def test_conjunto_nasce_desabilitado_com_licenca_declarada():
    seed()
    dataset = dataset_tse()
    assert dataset.enabled is False
    assert dataset.license_basis == Dataset.LicenseBasis.DECLARED
    assert dataset.license_id == "cc-by"
    assert dataset.license_url == "http://www.opendefinition.org/licenses/cc-by"
    assert dataset.format == Dataset.Format.ZIP_CSV
    assert dataset.url == URL_TSE
    assert dataset.allowed_columns == catalog.DATASETS[0]["allowed_columns"]


def test_conjunto_do_tse_aponta_para_o_pacote_do_ckan_que_declara_a_licenca():
    seed()
    assert dataset_tse().license_check_url == (
        "https://dadosabertos.tse.jus.br/api/3/action/package_show?id=candidatos-2026"
    )


def test_registros_criados_passam_na_validacao_do_modelo():
    seed()
    for fonte in Source.objects.all():
        fonte.full_clean()
    dataset = dataset_tse()
    dataset.full_clean()


def test_toda_fonte_tem_termos_em_https_e_nota_de_licenca():
    seed()
    for fonte in Source.objects.all():
        assert fonte.terms_url.startswith("https://")
        assert fonte.license_note.strip() != ""
        assert fonte.official_url.startswith("https://")


def test_seed_resume_so_com_contagens():
    texto = seed()
    assert "3" in texto
    assert "NR_CPF" not in texto


# --- Idempotência e respeito às decisões do dono ---


def test_segunda_execucao_nao_duplica_nem_cria():
    seed()
    texto = seed()
    assert Source.objects.count() == 3
    assert Dataset.objects.count() == 14
    assert "0 criad" in texto


def test_seed_nao_sobrescreve_status_nem_habilitacao_do_dono():
    seed()
    Source.objects.filter(slug="tse").update(status=Source.Status.PAUSED)
    Dataset.objects.filter(source__slug="tse").update(enabled=True)
    seed()
    assert Source.objects.get(slug="tse").status == Source.Status.PAUSED
    assert dataset_tse().enabled is True


def test_seed_nao_sobrescreve_observacoes_nem_a_licenca_registrada():
    seed()
    Source.objects.filter(slug="tse").update(notes="anotação do dono")
    Dataset.objects.update(
        license_basis=Dataset.LicenseBasis.OWNER_DECISION,
        license_id="",
        license_url="",
        license_justification="Decisão do dono em 2026-11-07.",
    )
    seed()
    assert Source.objects.get(slug="tse").notes == "anotação do dono"
    dataset = dataset_tse()
    assert dataset.license_basis == Dataset.LicenseBasis.OWNER_DECISION
    assert dataset.license_id == ""
    assert dataset.license_url == ""
    assert dataset.license_justification == "Decisão do dono em 2026-11-07."


def test_seed_restaura_campos_descritivos_alterados_no_banco():
    seed()
    Source.objects.filter(slug="tse").update(official_url="https://errado.example.org")
    Dataset.objects.update(name="outro nome", url="https://errado.example.org/a.zip")
    seed()
    assert Source.objects.get(slug="tse").official_url == "https://dadosabertos.tse.jus.br"
    assert dataset_tse().url == URL_TSE
    assert dataset_tse().name != "outro nome"


def test_seed_aplica_mudanca_da_allowlist_do_catalogo(monkeypatch):
    seed()
    nova = {**catalog.DATASETS[0], "allowed_columns": ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]}
    monkeypatch.setattr(catalog, "DATASETS", [nova])
    texto = seed()
    assert dataset_tse().allowed_columns == ["SQ_CANDIDATO", "NM_URNA_CANDIDATO"]
    assert "1 atualiz" in texto
