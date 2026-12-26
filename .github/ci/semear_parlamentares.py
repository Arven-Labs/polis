"""Semente das fotos do deputado, do senador e do processo do Senado (job `ponta-a-ponta`).

Roda SÓ no CI, dentro do contêiner `web` do Compose de desenvolvimento, pelo stdin, DEPOIS de
`semear_camara.py` (`manage.py shell < .github/ci/semear_parlamentares.py`).
Dados todos sintéticos (nomes genéricos, nenhuma pessoa real), no formato dos helpers de
`tests/test_deputy_votes_api.py`, `tests/test_senator_votes_api.py` e
`tests/test_senate_process_api.py` (de onde vêm os campos). Grava com o ORM, sem passar pelo
normalizador. Não tem teste próprio: o passo "As telas de parlamentares trazem a tabela larga"
só prova que cada tabela existe com pelo menos 1 linha (ela some com a lista vazia); as
contagens abaixo não são conferidas por ele. `web/e2e/reflow-320.e2e.test.mjs` depende das siglas
e das datas dos votos do deputado 9100001 e do senador 9100002: mudar a data base ou
`NUMERO_DE_VOTACOES` derruba os testes dos dois perfis.

O que prepara, para as telas que têm tabela larga (P-28, tarefa 3, fatia 2b) e para o índice
"Nesta página" da votação:
- deputado 57-9100001 com 24 votos, um por votação (6 colunas: data, órgão, descrição, aprovação,
  partido, voto), com descrição de ~150 caracteres (tamanho escolhido por mim, não medido na fonte);
- a votação 9100001-1 também ligada à proposição 14666 de `semear_camara.py` (P-28/P-22, Sessão 256:
  com totais, votos e proposições, o índice "Nesta página" dela tem os 4 links, inclusive
  `#proposicoes`, que o teste `indice-ancoras.e2e.test.mjs` mede);
- a votação 9100100-1 da Câmara com 513 votantes sintéticos (a tabela "Votos" com muitas linhas;
  o 513 é teto meu, não máximo medido por votação; P-22, Sessão 258);
- a votação 9100150 do Senado com 81 votantes sintéticos (a tabela "Votos" com muitas linhas; o 81 é
  o que a fonte traz por votação; P-22, Sessão 260);
- senador 9100002 com 24 votos, um por votação do Senado (5 colunas);
- duas siglas nos votos desses dois (`ANTES` na 1ª votação do deputado, `S/Partido` nas 2 primeiras
  do senador), para a seção "Partido nas votações nominais" aparecer (ADR 0027);
- processo 9100003 do Senado com 5 informes e 3 votações (as tabelas Informes e Votações).
"""

from datetime import UTC, date, datetime, timedelta

from apps.legislature.models import (
    CamaraVote,
    CamaraVoting,
    CamaraVotingProposition,
    Deputy,
    SenateProcess,
    SenateProcessStep,
    SenateVote,
    SenateVoting,
    Senator,
)
from apps.sources.models import Dataset, IngestionRun, Source

LEGISLATURA = 57
DEPUTADO = 9100001
SENADOR = 9100002
PROCESSO = 9100003
MATERIA = 9100004
NUMERO_DE_VOTACOES = 24

fonte_camara, _ = Source.objects.get_or_create(
    slug="camara",
    defaults={
        "name": "Câmara dos Deputados: Dados Abertos",
        "institution": "Câmara dos Deputados",
        "official_url": "https://example.org",
        "access_type": Source.AccessType.FILE,
    },
)
fonte_senado, _ = Source.objects.get_or_create(
    slug="senado",
    defaults={
        "name": "Senado Federal: Dados Abertos Legislativos",
        "institution": "Senado Federal",
        "official_url": "https://example.org",
        "access_type": Source.AccessType.API,
    },
)


def criar_run(fonte, slug, nome, url, formato, started_at):
    conjunto, _ = Dataset.objects.get_or_create(
        source=fonte,
        slug=slug,
        defaults={
            "name": nome,
            "url": url,
            "format": formato,
            "license_basis": Dataset.LicenseBasis.OWNER_DECISION,
            "license_justification": "Semente descartável do CI.",
        },
    )
    return IngestionRun.objects.create(
        dataset=conjunto, source_url=conjunto.url, started_at=started_at
    )


coleta = datetime(2026, 11, 26, 7, 0, tzinfo=UTC)
run_votacoes_camara = criar_run(
    fonte_camara,
    "votacoes-2026",
    "Votações da Câmara (2026)",
    "https://example.org/arquivos/votacoes/csv/votacoes-2026.csv",
    Dataset.Format.CSV,
    coleta,
)
run_votos_camara = criar_run(
    fonte_camara,
    "votos-2026",
    "Votos da Câmara (2026)",
    "https://example.org/arquivos/votacoesVotos/csv/votacoesVotos-2026.csv",
    Dataset.Format.CSV,
    coleta,
)
run_votacoes_senado = criar_run(
    fonte_senado,
    "votacoes",
    "Votações do Senado",
    "https://example.org/dadosabertos/votacao",
    Dataset.Format.JSON_SENADO_VOTACOES,
    coleta,
)
run_processos = criar_run(
    fonte_senado,
    "processos",
    "Processos do Senado citados pelas votações",
    "https://example.org/dadosabertos/processo",
    Dataset.Format.JSON_SENADO_PROCESS,
    coleta,
)
run_informes = criar_run(
    fonte_senado,
    "informes",
    "Informes legislativos dos processos do Senado",
    "https://example.org/dadosabertos/processo/informes",
    Dataset.Format.JSON_SENADO_STEP,
    coleta,
)
# O perfil cita o conjunto que listou o parlamentar, não o dos votos: a "Origem dos dados: perfil"
# da foto mostra este nome.
run_deputados = criar_run(
    fonte_camara,
    "deputados",
    "Deputados em exercício da Câmara",
    "https://example.org/arquivos/deputados/csv/deputados.csv",
    Dataset.Format.CSV,
    coleta,
)
run_senadores = criar_run(
    fonte_senado,
    "senadores",
    "Senadores em exercício do Senado",
    "https://example.org/dadosabertos/senador/lista/atual",
    Dataset.Format.JSON_SENADO,
    coleta,
)

# --- Deputado: 24 votos, um por votação ---
DESCRICAO = (
    "Aprovada a Emenda de Plenário nº {n} ao Projeto de Lei, nos termos do parecer do relator, "
    "ressalvados os destaques apresentados pelas bancadas."
)
Deputy.objects.create(
    legislature_id=LEGISLATURA,
    camara_id=DEPUTADO,
    name="Deputado Sintético do CI",
    party_acronym="PART",
    state="SP",
    ingestion_run=run_deputados,
)
for n in range(1, NUMERO_DE_VOTACOES + 1):
    votacao = CamaraVoting.objects.create(
        camara_voting_id=f"9100{n:03d}-1",
        voted_on=date(2026, 11, 1) + timedelta(days=n),
        organ_acronym=("PLEN", "CCJC", "CFT")[n % 3],
        approval="1" if n % 2 else "0",
        total_yes=300 + n,
        total_no=150 - n,
        total_other=2,
        description=DESCRICAO.format(n=n),
        proposition_id=14000 + n,
        ingestion_run=run_votacoes_camara,
    )
    CamaraVote.objects.create(
        voting=votacao,
        camara_id=DEPUTADO,
        legislature_id=LEGISLATURA,
        # A 1ª votação tem outra sigla: o perfil mostra "Partido nas votações nominais" (ADR 0027),
        # com um período de um dia e um intervalo.
        party_acronym="ANTES" if n == 1 else "PART",
        vote=("Sim", "Não", "Abstenção", "Obstrução")[n % 4],
        ingestion_run=run_votos_camara,
    )

# A 1ª votação também liga a proposição 14666 (criada por `semear_camara.py`, que roda antes: sem
# ela o `get` falha alto), com a execução do vínculo que já existe para `9000001-1`. É a única
# votação com proposições E mais uma seção (totais ou votos): as de `semear_camara.py` têm
# proposições mas totais 0/0/0 e nenhum voto (1 seção, sem índice), e as outras `9100NNN-1` não
# têm proposição. O índice só aparece com 2 ou mais seções, então só esta tem `#proposicoes`.
ligacao_semeada = CamaraVotingProposition.objects.get(
    camara_voting_id="9000001-1", proposition__camara_id=14666
)
CamaraVotingProposition.objects.create(
    camara_voting_id="9100001-1",
    proposition=ligacao_semeada.proposition,
    origin=ligacao_semeada.origin,
    ingestion_run=ligacao_semeada.ingestion_run,
)

# --- Votação com MUITOS votantes (P-22, Sessão 258): a tabela "Votos", uma linha por deputado ---
# 513 é o número de deputados em exercício medido (`fontes/camara.md`: `X-Total-Count: 513`); o
# máximo de votos por votação NÃO foi medido (o ADR 0031 dá 57.855 votos em 170 votações, média
# ~340), então 513 é um teto escolhido por mim, não um dado da fonte. Os 513 deputados são
# sintéticos e têm perfil (`tem_perfil`), então cada nome é um link.
VOTANTES = 513
VOTACAO_COM_MUITOS_VOTANTES = "9100100-1"
votantes = Deputy.objects.bulk_create(
    Deputy(
        legislature_id=LEGISLATURA,
        camara_id=9200000 + i,
        name=f"Deputado Sintético {i:03d} do CI",
        party_acronym=("PART", "PARTLONGO")[i % 2],
        state="SP",
        ingestion_run=run_deputados,
    )
    for i in range(1, VOTANTES + 1)
)
votacao_cheia = CamaraVoting.objects.create(
    camara_voting_id=VOTACAO_COM_MUITOS_VOTANTES,
    voted_on=date(2026, 12, 1),
    organ_acronym="PLEN",
    approval="1",
    total_yes=300,
    total_no=150,
    total_other=63,
    description="Votação sintética do CI com 513 votantes.",
    proposition_id=14100,
    ingestion_run=run_votacoes_camara,
)
CamaraVote.objects.bulk_create(
    CamaraVote(
        voting=votacao_cheia,
        camara_id=deputado.camara_id,
        legislature_id=LEGISLATURA,
        party_acronym=deputado.party_acronym,
        vote=("Sim", "Não", "Abstenção", "Obstrução")[i % 4],
        ingestion_run=run_votos_camara,
    )
    for i, deputado in enumerate(votantes)
)

# --- Senador: 24 votos, um por votação do Senado; as 3 primeiras são do processo ---
Senator.objects.create(
    senate_id=SENADOR,
    name="Senador Sintético do CI",
    party_acronym="PART",
    state="RJ",
    ingestion_run=run_senadores,
)
for n in range(1, NUMERO_DE_VOTACOES + 1):
    votacao = SenateVoting.objects.create(
        session_voting_code=9100100 + n,
        voted_on=date(2026, 11, 1) + timedelta(days=n),
        type_acronym="PL",
        number=str(1000 + n),
        year=2026,
        identification=f"PL {1000 + n}/2026",
        summary="Dispõe sobre um assunto sintético do CI, com texto longo o bastante para quebrar.",
        result="A" if n % 2 else "R",
        secret=False,
        process_id=PROCESSO if n <= 3 else 9100200 + n,
        matter_id=MATERIA if n <= 3 else 9100300 + n,
        ingestion_run=run_votacoes_senado,
    )
    SenateVote.objects.create(
        voting=votacao,
        senate_id=SENADOR,
        name="Senador Sintético do CI",
        # As duas primeiras sem partido: o perfil mostra a seção de partido, com "Sem partido".
        party_acronym="S/Partido" if n <= 2 else "PART",
        state="RJ",
        vote_code=("Sim", "Não", "Abstenção", "P-NRV")[n % 4],
        ingestion_run=run_votacoes_senado,
    )

# --- Votação do Senado com 81 votantes (P-22, Sessão 260): a tabela "Votos", 1 linha por voto ---
# 81 é o que a fonte traz por votação (`fontes/senado.md:155`: "cada votação traz exatamente 81
# votos"). Os 12 valores de `siglaVotoParlamentar` das votações NÃO secretas vêm da fonte (13 no
# ano, mais "Votou", que só existe na secreta; `fontes/senado.md:156`); partidos e UFs são escolha
# minha: "S/Partido" é o texto literal da fonte (vira "Sem partido" na tela) e "PARTLONGO" é
# sintético.
VOTANTES_DO_SENADO = 81
VOTACAO_DO_SENADO_COM_MUITOS_VOTANTES = 9100150
SIGLAS_DE_VOTO_DO_SENADO = (
    "Sim",
    "Não",
    "Abstenção",
    "P-NRV",
    "AP",
    "LS",
    "MIS",
    "NCom",
    "LP",
    "NA",
    "LAP",
    "Presidente (art. 51 RISF)",
)
senadores_votantes = Senator.objects.bulk_create(
    Senator(
        senate_id=9300000 + i,
        name=f"Senador Sintético {i:02d} do CI",
        party_acronym=("PART", "PARTLONGO", "S/Partido")[i % 3],
        state=("RJ", "SP", "DF")[i % 3],
        ingestion_run=run_senadores,
    )
    for i in range(1, VOTANTES_DO_SENADO + 1)
)
votacao_cheia_do_senado = SenateVoting.objects.create(
    session_voting_code=VOTACAO_DO_SENADO_COM_MUITOS_VOTANTES,
    voted_on=date(2026, 12, 1),
    type_acronym="PL",
    number="1500",
    year=2026,
    identification="PL 1500/2026",
    summary="Votação sintética do CI com 81 votantes.",
    result="A",
    secret=False,
    process_id=9100250,
    matter_id=9100350,
    ingestion_run=run_votacoes_senado,
)
SenateVote.objects.bulk_create(
    SenateVote(
        voting=votacao_cheia_do_senado,
        senate_id=senador.senate_id,
        name=senador.name,
        party_acronym=senador.party_acronym,
        state=senador.state,
        vote_code=SIGLAS_DE_VOTO_DO_SENADO[i % len(SIGLAS_DE_VOTO_DO_SENADO)],
        ingestion_run=run_votacoes_senado,
    )
    for i, senador in enumerate(senadores_votantes)
)

# --- Processo do Senado: 5 informes (as 3 votações vêm das votações acima) ---
SenateProcess.objects.create(
    process_id=PROCESSO,
    matter_id=MATERIA,
    identification="PL 1001/2026",
    summary="Altera a Lei nº 8.080, de 19 de setembro de 1990, sobre um assunto sintético.",
    document_type="Projeto de Lei",
    presented_on=date(2026, 3, 1),
    situation="Em tramitação",
    situation_on=date(2026, 3, 2),
    updated_at_source=datetime(2026, 11, 20, 15, 0, tzinfo=UTC),
    document_url="https://legis.senado.gov.br/documento/9100003",
    ingestion_run=run_processos,
)
for k, (colegiado, ente, situacao) in enumerate(
    [
        ("PLEN", "SLSF", "AGDREL"),
        ("CCJ", "SLSF", "EMTRAM"),
        ("CAE", "SLSF", "AGDPAR"),
        ("CCJ", "SLSF", "AGDVOT"),
        ("PLEN", "SLSF", "APROV"),
    ],
    start=1,
):
    SenateProcessStep.objects.create(
        process_id=PROCESSO,
        step_id=9100400 + k,
        occurred_at=datetime(2026, 3, 1 + k, 14, 30, tzinfo=UTC),
        collegiate_acronym=colegiado,
        entity_acronym=ente,
        situation_acronym=situacao,
        ingestion_run=run_informes,
    )

print(
    "semente ok: 1 deputado e 24 votos, 1 senador e 24 votos, 1 processo, 5 informes, 3 votações, "
    "votação 9100001-1 ligada à proposição 14666, votação 9100100-1 com 513 votantes, "
    "votação 9100150 do Senado com 81 votantes"
)
