"""Definições do cadastro inicial de fontes e conjuntos (aplicadas por `seed_sources`).

Revisadas em PR: a allowlist é a decisão de dado pessoal do ADR 0005 e não muda por baixo dos
panos. Fontes nascem `measured` e conjuntos `enabled=False`; ligar a integração e habilitar o
conjunto é decisão do dono, no admin, antes da primeira requisição real (ADR 0008).

Allowlist de `consulta_cand_2026` (TSE): 37 das 50 colunas medidas (`project/fontes/tse.md`).
Ficam de fora: CPF, título de eleitor e e-mail (decisão 1), cor/raça, gênero, grau de instrução,
estado civil e ocupação (decisão 4). O nome civil, a data de nascimento e a UF de nascimento
entram como colunas INTERNAS (ADR 0047; nunca expostas) para a ligação com deputados e senadores.
Qualquer mudança nesta lista exige recarregar o arquivo.
"""

SOURCES = [
    {
        "slug": "tse",
        "name": "TSE: Portal de Dados Abertos",
        "institution": "Tribunal Superior Eleitoral",
        "official_url": "https://dadosabertos.tse.jus.br",
        "access_type": "download",
        "terms_url": "https://dadosabertos.tse.jus.br/about",
        "license_note": (
            "CC BY declarada por conjunto no CKAN (metadado license_id); os 9 conjuntos do portal "
            "sem licença não são coletados (ADR 0008, decisão 1). Portaria TSE 93/2021: dados "
            "abertos sob licença aberta, com atribuição como única condição. Uso comercial e "
            "redistribuição: P-16."
        ),
    },
    {
        "slug": "camara",
        "name": "Câmara dos Deputados: Dados Abertos",
        "institution": "Câmara dos Deputados",
        "official_url": "https://dadosabertos.camara.leg.br",
        "access_type": "api",
        "terms_url": "https://www2.camara.leg.br/termo-de-uso-e-politica-de-privacidade",
        "license_note": (
            "Sem licença nem atribuição declaradas (portal, FAQ e Ato da Mesa 45/2012). O Art. 27 "
            "do Ato limita informações pessoais, incluindo documentos de identificação. Coleta "
            "só por decisão registrada do dono (ADR 0008, decisão 1)."
        ),
    },
    {
        "slug": "senado",
        "name": "Senado Federal: Dados Abertos",
        "institution": "Senado Federal",
        "official_url": "https://legis.senado.leg.br/dadosabertos",
        "access_type": "api",
        "terms_url": (
            "https://www12.senado.leg.br/institucional/documentos/"
            "politica-de-uso-do-portal-do-senado-federal"
        ),
        "license_note": (
            "A política de uso do portal pede citar a fonte; a especificação da API não declara "
            "licença nem termos. Uso comercial não declarado e não presumido (ADR 0008, decisões "
            "3 e 9). Coleta só por decisão registrada do dono."
        ),
    },
]

DATASETS = [
    {
        "source": "tse",
        "slug": "consulta-cand-2026",
        "name": "Consulta de candidatos 2026",
        "url": (
            "https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/consulta_cand_2026.zip"
        ),
        "format": "zip_csv",
        "allowed_columns": [
            "DT_GERACAO",
            "HH_GERACAO",
            "ANO_ELEICAO",
            "CD_TIPO_ELEICAO",
            "NM_TIPO_ELEICAO",
            "NR_TURNO",
            "CD_ELEICAO",
            "DS_ELEICAO",
            "DT_ELEICAO",
            "TP_ABRANGENCIA",
            "SG_UF",
            "SG_UE",
            "NM_UE",
            "CD_CARGO",
            "DS_CARGO",
            "SQ_CANDIDATO",
            "NR_CANDIDATO",
            "NM_CANDIDATO",
            "NM_URNA_CANDIDATO",
            "NM_SOCIAL_CANDIDATO",
            "CD_SITUACAO_CANDIDATURA",
            "DS_SITUACAO_CANDIDATURA",
            "TP_AGREMIACAO",
            "NR_PARTIDO",
            "SG_PARTIDO",
            "NM_PARTIDO",
            "NR_FEDERACAO",
            "NM_FEDERACAO",
            "SG_FEDERACAO",
            "DS_COMPOSICAO_FEDERACAO",
            "SQ_COLIGACAO",
            "NM_COLIGACAO",
            "DS_COMPOSICAO_COLIGACAO",
            "SG_UF_NASCIMENTO",
            "DT_NASCIMENTO",
            "CD_SIT_TOT_TURNO",
            "DS_SIT_TOT_TURNO",
        ],
        "internal_columns": ["NM_CANDIDATO", "DT_NASCIMENTO", "SG_UF_NASCIMENTO"],
        "license_basis": "declared",
        "license_id": "cc-by",
        "license_url": "http://www.opendefinition.org/licenses/cc-by",
        "license_check_url": (
            "https://dadosabertos.tse.jus.br/api/3/action/package_show?id=candidatos-2026"
        ),
        # Agendamento (ADR 0008, decisão 6): uma vez por dia; o SHA-256 evita recarga inútil.
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 0,
    },
    {
        # Votos por candidato, município e zona (ADR 0039): o leitor soma por `SQ_CANDIDATO` e
        # turno e lê só o item `_BRASIL.csv`. Allowlist mínima, sem nome nem documento (o rótulo
        # `NM_TIPO_DESTINACAO_VOTOS` é a destinação dos votos, não nome de pessoa). A licença
        # vem do pacote `resultados-2026` do CKAN (cc-by, medido em 2026-12-01).
        "source": "tse",
        "slug": "votacao-candidato-munzona-2026",
        "name": "Votação por candidato, município e zona 2026",
        "url": (
            "https://cdn.tse.jus.br/estatistica/sead/odsele/votacao_candidato_munzona/"
            "votacao_candidato_munzona_2026.zip"
        ),
        "format": "zip_csv_sum",
        "allowed_columns": [
            "DT_GERACAO",
            "HH_GERACAO",
            "NR_TURNO",
            "CD_ELEICAO",
            "SQ_CANDIDATO",
            "QT_VOTOS_NOMINAIS",
            "QT_VOTOS_NOMINAIS_VALIDOS",
            "NM_TIPO_DESTINACAO_VOTOS",
        ],
        "internal_columns": [],
        "license_basis": "declared",
        "license_id": "cc-by",
        "license_url": "http://www.opendefinition.org/licenses/cc-by",
        "license_check_url": (
            "https://dadosabertos.tse.jus.br/api/3/action/package_show?id=resultados-2026"
        ),
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 0,
    },
    {
        # Lista dos deputados em exercício (legislatura atual), pela API paginada. Sem licença
        # declarada: a base é a decisão do dono (ADR 0008, decisão 1; ADR 0021). O cadastro
        # nunca habilita nem copia a justificativa: o dono faz isso no admin, com o texto do ADR.
        # Fora da allowlist e descartados na leitura: `email`, `urlFoto` e `uriPartido`; nunca
        # `cpf`, nome civil nem data de nascimento (ADR 0005).
        "source": "camara",
        "slug": "deputados",
        "name": "Deputados em exercício (legislatura atual)",
        "url": "https://dadosabertos.camara.leg.br/api/v2/deputados?itens=100&ordem=ASC&ordenarPor=id",
        "format": "json",
        "allowed_columns": ["id", "uri", "nome", "siglaPartido", "siglaUf", "idLegislatura"],
        "internal_columns": [],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        # Agendamento: uma vez por dia, só depois das 08:00 GMT (regeneração de madrugada).
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 8,
    },
    {
        # Arquivo em massa de todos os deputados (todas as legislaturas) com os campos internos de
        # identidade da ligação parlamentar × pessoa do TSE (ADR 0047): 13 colunas, 7.891 linhas,
        # 1,3 MB, medido em 2026-12-24. Sem licença declarada: a base é a decisão do dono, no
        # admin. O id vem no fim da `uri` (não há coluna `id`); `nome` (parlamentar),
        # `idLegislatura*`, `cpf`, sexo, redes, website, falecimento e município ficam de fora e
        # são descartados na leitura (ADR 0005). `dataNascimento` é `aaaa-mm-dd`; a UF é
        # `[A-Z]{2}` (não a lista das 27: há 1 código fora dela em 6 linhas reais).
        "source": "camara",
        "slug": "deputados-identidade",
        "name": "Identidade dos deputados (arquivo em massa)",
        "url": "https://dadosabertos.camara.leg.br/arquivos/deputados/csv/deputados.csv",
        "format": "csv",
        "allowed_columns": ["uri", "nomeCivil", "dataNascimento", "ufNascimento"],
        "internal_columns": ["nomeCivil", "dataNascimento", "ufNascimento"],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        # Agendamento: uma vez por dia, só depois das 08:00 GMT (regeneração de madrugada).
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 8,
    },
    {
        # Lista dos senadores em exercício: uma resposta só, aninhada (ADR 0028). Sem licença
        # declarada: a base é a decisão do dono, feita no admin com o texto do ADR. Da
        # `IdentificacaoParlamentar` entram 4 campos públicos e o nome completo (civil) INTERNO
        # para a ligação com o TSE (ADR 0047); e-mail, telefones, foto, suplentes e mandato ficam
        # fora e são descartados na leitura (ADR 0005). O sufixo `.json` escolhe o formato (o
        # cliente não envia `Accept`).
        "source": "senado",
        "slug": "senadores",
        "name": "Senadores em exercício",
        "url": "https://legis.senado.leg.br/dadosabertos/senador/lista/atual.json",
        "format": "json_senado",
        "allowed_columns": [
            "CodigoParlamentar",
            "NomeParlamentar",
            "SiglaPartidoParlamentar",
            "UfParlamentar",
            "NomeCompletoParlamentar",
        ],
        "internal_columns": ["NomeCompletoParlamentar"],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        # Uma vez por dia, depois das 08:00 GMT; a política do Senado pede fugir de horários
        # redondos de pico (a coleta é 1 requisição por dia).
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 8,
    },
    {
        # Identidade dos senadores (ADR 0047, fatia 1c): um detalhe por código, em série, para
        # `DataNascimento` e `UfNaturalidade`; o nome civil é copiado do bruto de `senadores`.
        # Medido em 2026-12-24 (81/81 códigos, 1): 81/81 com `DataNascimento` (`aaaa-mm-dd`, anos
        # 1943 a 1984) e 73/81 com `UfNaturalidade` (`[A-Z]{2}`, 25 valores; 8 ausentes). Sem
        # licença declarada: a base é a decisão do dono, no admin. Ficam de fora e são descartados
        # `Naturalidade` (município), endereço, sexo, e-mail, telefones e serviços (ADR 0005).
        "source": "senado",
        "slug": "senadores-identidade",
        "name": "Identidade dos senadores (detalhe por código)",
        "url": "https://legis.senado.leg.br/dadosabertos/senador",
        "format": "json_senado_senador",
        "allowed_columns": [
            "CodigoParlamentar",
            "NomeCompletoParlamentar",
            "DataNascimento",
            "UfNaturalidade",
        ],
        "internal_columns": ["NomeCompletoParlamentar", "DataNascimento", "UfNaturalidade"],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        # Uma vez por dia, depois das 08:00 GMT; o agendador espera a lista de `senadores`.
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 8,
    },
    {
        # Votações do Senado com o voto de cada senador embutido (ADR 0029). Sem licença
        # declarada: a base é a decisão do dono, no admin. O leitor pede os últimos 360 dias (a
        # API aceita até 1 ano) e achata a resposta: uma linha por voto. Ficam de fora e são
        # descartados na leitura o sexo, o texto livre do voto, a descrição da votação e o informe
        # legislativo (ADR 0005). O sufixo `.json` escolhe o formato (o cliente não envia
        # `Accept`).
        "source": "senado",
        "slug": "votacoes",
        "name": "Votações do Senado",
        "url": "https://legis.senado.leg.br/dadosabertos/votacao.json",
        "format": "json_senado_votacoes",
        "allowed_columns": [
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
        ],
        "internal_columns": [],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        # Uma requisição por dia, depois das 08:00 GMT (mesma política do conjunto dos senadores).
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 8,
    },
    {
        # Processos do Senado citados pelas votações (ADR 0036): os `idProcesso` saem do bruto da
        # última carga de `senado/votacoes` e são pedidos em blocos de 20 (`?idProcesso=` repetido).
        # Sem licença declarada: a base é a decisão do dono, no admin (a justificativa é dele).
        # Ficam de fora e são descartados na leitura `autoria` e `apelido` (podem citar pessoas) e
        # as demais colunas do esquema (ADR 0005, emenda de leitura de 2026-11-28). Não coleta
        # antes das 10:00 GMT (só um piso de hora, que NÃO ordena nada): o agendador só o coleta
        # depois de uma carga de `senado/votacoes` mais nova que a última dele (ADR 0036,
        # decisão 2). O sufixo `.json` escolhe o formato (o cliente não envia `Accept`).
        "source": "senado",
        "slug": "processos",
        "name": "Processos do Senado citados pelas votações",
        "url": "https://legis.senado.leg.br/dadosabertos/processo.json",
        "format": "json_senado_process",
        "allowed_columns": [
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
        ],
        "internal_columns": [],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 10,
    },
    {
        # Informes legislativos (tramitações) dos processos citados pelas votações (ADR 0037): uma
        # requisição `GET <url>/<id>.json` por processo, em série, com os ids do bruto da última
        # carga de `senado/votacoes` (o id vai no CAMINHO, validado de novo na coleta; a URL do
        # conjunto não é um template). Sem `Accept`: o detalhe devolve JSON de qualquer jeito
        # (medido em `project/fontes/senado-processo-informes.md`). A coleta achata cada informe
        # numa linha de 6 colunas: `processo` e `id`, `data`, e as siglas de `colegiado`,
        # `enteAdministrativo` e `siglaSituacaoIniciada`. `descricao` (cita pessoas),
        # `documentosAssociados` e os nomes ficam de fora (decisões 2 e 6). Sem licença declarada: a
        # base é a decisão do dono, no admin (a justificativa é dele). Mesmo piso de hora e mesma
        # espera pelas votações dos processos (decisão 10), que o catálogo não ordena.
        "source": "senado",
        "slug": "informes",
        "name": "Informes legislativos dos processos do Senado citados pelas votações",
        "url": "https://legis.senado.leg.br/dadosabertos/processo",
        "format": "json_senado_step",
        "allowed_columns": [
            "processo",
            "id",
            "data",
            "colegiado_sigla",
            "ente_sigla",
            "situacao_sigla",
        ],
        "internal_columns": [],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 10,
    },
    {
        # Votações da Câmara em 2026, pelo arquivo anual em massa (ADR 0031): 20 colunas, 9.153
        # votações, 5,6 MB, medido em 2026-11-24 (arquivo regenerado às 06:50 GMT). Sem licença
        # declarada: a base é a decisão do dono, no admin. Ano fixo no cadastro: virar o ano é um
        # cadastro novo e uma decisão do dono. Ficam de fora e são descartados na leitura as `uri*`,
        # o órgão e o evento por id, a abertura da votação e o texto da última apresentação, que
        # tem quebra de linha e até 3.426 caracteres (ADR 0005). `descricao` tem quebra de linha em
        # 5 registros: o formato `csv` aceita registro multilinha.
        "source": "camara",
        "slug": "votacoes-2026",
        "name": "Votações da Câmara (2026)",
        "url": "https://dadosabertos.camara.leg.br/arquivos/votacoes/csv/votacoes-2026.csv",
        "format": "csv",
        "allowed_columns": [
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
        ],
        "internal_columns": [],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 8,
    },
    {
        # Votos nominais da Câmara em 2026 (ADR 0031): 12 colunas, 57.855 votos em 170 votações,
        # 19,2 MB, medido em 2026-11-24. Só 6 colunas: o partido é o do momento do voto. Nome,
        # `uri`, `uriPartido`, UF e foto do deputado são descartados na leitura (ADR 0005);
        # `deputado_idLegislatura` entra porque, com `deputado_id`, é a chave de `Deputy`.
        "source": "camara",
        "slug": "votos-2026",
        "name": "Votos nominais da Câmara (2026)",
        "url": "https://dadosabertos.camara.leg.br/arquivos/votacoesVotos/csv/votacoesVotos-2026.csv",
        "format": "csv",
        "allowed_columns": [
            "idVotacao",
            "dataHoraVoto",
            "voto",
            "deputado_id",
            "deputado_siglaPartido",
            "deputado_idLegislatura",
        ],
        "internal_columns": [],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 8,
    },
    {
        # Proposições das votações da Câmara em 2026, primeiro arquivo (ADR 0033): 12 colunas,
        # 7.160 linhas em 7.084 votações, 3,6 MB, medido em 2026-11-26 (regenerado às 07:11 GMT).
        # Sem licença declarada: a base é a decisão do dono, no admin. Ano fixo no cadastro, como
        # os outros. Só 7 colunas (ADR 0005): `uriVotacao`, `proposicao_uri`, `data`, `descricao`
        # e `proposicao_codTipo` são descartados na leitura (a votação já tem data e descrição,
        # e a sigla do tipo basta). A `ementa` tem quebra de linha e TAB: o formato `csv` aceita
        # registro multilinha e a normalização troca os dois por espaço.
        "source": "camara",
        "slug": "votacoes-proposicoes-2026",
        "name": "Proposições das votações da Câmara (2026)",
        "url": "https://dadosabertos.camara.leg.br/arquivos/votacoesProposicoes/csv/votacoesProposicoes-2026.csv",
        "format": "csv",
        "allowed_columns": [
            "idVotacao",
            "proposicao_id",
            "proposicao_titulo",
            "proposicao_ementa",
            "proposicao_siglaTipo",
            "proposicao_numero",
            "proposicao_ano",
        ],
        "internal_columns": [],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 8,
    },
    {
        # Objetos das votações da Câmara em 2026, segundo arquivo (ADR 0033): 12 colunas, 39.416
        # linhas em 8.842 votações (até 212 por votação), 17,2 MB, medido em 2026-11-26
        # (regenerado às 07:23 GMT). Os dois arquivos não repetem nenhum par votação-proposição, e
        # juntos cobrem as 9.417 votações. Mesma allowlist do primeiro.
        "source": "camara",
        "slug": "votacoes-objetos-2026",
        "name": "Objetos das votações da Câmara (2026)",
        "url": "https://dadosabertos.camara.leg.br/arquivos/votacoesObjetos/csv/votacoesObjetos-2026.csv",
        "format": "csv",
        "allowed_columns": [
            "idVotacao",
            "proposicao_id",
            "proposicao_titulo",
            "proposicao_ementa",
            "proposicao_siglaTipo",
            "proposicao_numero",
            "proposicao_ano",
        ],
        "internal_columns": [],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 8,
    },
    {
        # Tramitações das proposições da Câmara em 2026 (ADR 0034): 14 colunas, 118.724 linhas,
        # 38,5 MB, medido em 2026-11-27 (Rodada 5 de `fontes/camara.md`). Allowlist de 5: a URI da
        # proposição (só para extrair o id), a sequência, a data e hora, o órgão e a descrição.
        # Fora, por minimização (ADR 0005): `despacho` (texto livre que cita agentes públicos pelo
        # nome; decisão do dono), `idTramitacao` (não é chave: 400 valores em 118.724 linhas) e o
        # que a proposição e o órgão já têm.
        "source": "camara",
        "slug": "proposicoes-tramitacoes-2026",
        "name": "Tramitações das proposições da Câmara (2026)",
        "url": (
            "https://dadosabertos.camara.leg.br/arquivos/proposicoesTramitacoes/csv/"
            "proposicoesTramitacoes-2026.csv"
        ),
        "format": "csv",
        "allowed_columns": [
            "uriProposicao",
            "sequencia",
            "dataHora",
            "siglaOrgao",
            "descricaoTramitacao",
        ],
        "internal_columns": [],
        "license_basis": "owner_decision",
        "license_id": "",
        "license_url": "",
        "license_check_url": "",
        "schedule_interval_hours": 24,
        "earliest_hour_utc": 8,
    },
]
