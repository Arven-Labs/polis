# Fonte: Câmara dos Deputados (Dados Abertos)

Campos do PRD §8.1. Rótulos de origem: ver [README.md](README.md). Medições feitas em **2026-11-05**, a partir das 22:05 GMT, de uma única máquina e sem paralelismo (latências dependem da minha rede). Versão da API no momento: `0.4.349 - 11/05/2026` (declarada na própria especificação).

## Identificação
- **Instituição:** Câmara dos Deputados. Serviço "Dados Abertos" (existe desde 2006; versão atual lançada em 2017). Fonte: FAQ (documentação).
- **Portal:** <https://dadosabertos.camara.leg.br/>
- **Documentação técnica:** <https://dadosabertos.camara.leg.br/swagger/api.html> e a especificação OpenAPI 3.0.1 em <https://dadosabertos.camara.leg.br/api/v2/api-docs> (medido: 200, JSON, 194 KB, 78 caminhos).
- **FAQ (termos práticos):** <https://dadosabertos.camara.leg.br/faq/faq-home.html>

## Tipo de acesso
Dois caminhos (medido):
1. **API REST**, base `https://dadosabertos.camara.leg.br/api/v2`, método GET (e HEAD, segundo a documentação).
2. **Arquivos em massa**, `https://dadosabertos.camara.leg.br/arquivos/<conjunto>/<formato>/<conjunto>[-<ano>].<formato>`. A especificação lista 32 conjuntos (deputados, proposições, proposicoesAutores, proposicoesTemas, votações, votacoesVotos, votacoesOrientacoes, votacoesObjetos, votacoesProposicoes, eventos, órgãos, frentes, grupos, legislaturas, licitações e outros).

## Formatos
- **API:** JSON e XML (documentação). Medido apenas JSON (`Accept: application/json`).
- **Arquivos:** CSV, JSON e XLSX existem (medido, via `HEAD`). XML e ODS: não verificado.
- **CSV de deputados (medido):** UTF-8 com BOM, separador `;`, campos entre aspas, 13 colunas (`uri, nome, idLegislaturaInicial, idLegislaturaFinal, nomeCivil, cpf, siglaSexo, urlRedeSocial, urlWebsite, dataNascimento, dataFalecimento, ufNascimento, municipioNascimento`). **Não há coluna `id`**: o identificador está no fim da `uri`.
- **Discursos (documentação, FAQ):** o texto vem em RTF (Windows-1252) codificado em Base64.

## Autenticação
Nenhuma. O FAQ diz que não há cadastro nem identificação (documentação), e todas as chamadas abaixo foram feitas sem credencial (medido).

## Limites de requisição
- **Documentado:** listagens retornam 15 itens por padrão; limite de **100** por requisição. Nenhum limite de taxa (requisições por tempo) documentado.
- **Medido:** `itens=100` funciona (200). `itens=101` (acima do limite documentado) respondeu **504 após 15,2 s**, com corpo de texto simples `upstream request timeout`, e não um erro de validação (uma única tentativa; não repeti).
- **Medido:** todas as respostas, inclusive as 200, trazem o cabeçalho `retry-after: 30`. O significado não é documentado; não é um 429. Não sei se há limitação por taxa.
- **Não verificado:** comportamento sob volume (não testei de propósito, por etiqueta com um serviço público).

## Frequência de atualização
- **Arquivos em massa (medido):** em 2026-11-05, os arquivos consultados tinham `Last-Modified` entre 04:00 e 07:06 GMT do mesmo dia, **inclusive de anos já encerrados** (`votacoes-2025`, `proposicoes-1990`). Inferência: são regenerados diariamente, de madrugada, mesmo sem mudança nos dados. Não confirmei por mais de um dia.
- **API (medido):** `Cache-Control: public, max-age=1800` em `/deputados`, `max-age=360` em `/proposicoes`. Sem `ETag` nem `Last-Modified` nas respostas JSON observadas. Há registros de hoje nas listagens (votação de 2026-11-05T15:51:53).

## Termos de uso e licença
Texto do FAQ (documentação, <https://dadosabertos.camara.leg.br/faq/faq-home.html>), transcrito:
- "É totalmente de graça — os dados são públicos! E não, não é preciso se cadastrar, nem se identificar para baixar qualquer dos conjuntos de dados."
- "Posso cobrar por um aplicativo ou serviço que use os dados da Câmara? Sim, pode. Não há qualquer restrição quanto ao isso. Mas se você puder tornar pública pelo menos uma pequena parte do resultado do seu trabalho, seria uma honrosa retribuição à sociedade!"
- "Os dados abertos incluem as informações pessoais de parlamentares e colaboradores? Não, pelo menos por enquanto. Existem restrições às informações que podem ser divulgadas, especialmente as de caráter pessoal e/ou familiar. O Ato da Mesa 45/2012 é atualmente o principal dos marcos regulatórios da Câmara que definem quais informações podem ser tornadas públicas ou não."
- Marcos citados no FAQ: Lei 12.527/2011 (Lei de Acesso à Informação) e Ato da Mesa 45/2012.

**Leitura de 2026-11-06 (documentação):** reli `https://dadosabertos.camara.leg.br/`, o FAQ e `https://dadosabertos.camara.leg.br/swagger/api.html`: nenhuma menção a Creative Commons, ODbL, domínio público, regra de atribuição, limite de requisições ou termos de uso. `www2.camara.leg.br/transparencia/dados-abertos` redireciona (302) para `dadosabertos.camara.leg.br`, então não há página institucional separada. A página de metadados do Ato da Mesa 45/2012 traz só a ementa ("Dispõe sobre a aplicação, no âmbito da Câmara dos Deputados, da Lei de Acesso à Informação") e "Não consta revogação expressa".

**Ato da Mesa 45/2012, texto atualizado (documentação, lido em 2026-11-06 depois de um 429 anterior, com uma nova requisição de User-Agent genérico):** `http://www2.camara.leg.br/legin/int/atomes/2012/atodamesa-45-16-julho-2012-773823-normaatualizada-cd-mesa.html`. O Art. 27 (com redação dada pelo Ato da Mesa nº 246/2018) trata das informações pessoais:
- **§ 1º lista, "entre outros", como informações pessoais:** nome de cônjuge ou companheiro e parentes até o 4º grau; endereço de residência, e-mail particular e telefone particular; **número de documentos de identificação pessoal**; identificadores de contratos de telecomunicações reembolsáveis; dados de reembolso médico-hospitalar; informações médicas; descontos facultativos ou judiciais sobre remuneração; **informações patrimoniais e financeiras**; dados biométricos.
- **§ 2º:** quando relativas à intimidade, vida privada, honra e imagem, têm acesso restrito por até 100 anos.
- **§ 4º e § 6º:** quem obtém acesso responde pelo uso indevido; o acesso de terceiros "vincula-se à finalidade e à destinação" e exige termo de responsabilidade.
- **§ 8º:** o interesse público preponderante se caracteriza, entre outros, quando a informação é "decorrente de investidura em cargo ou função pública" ou "vinculada a atos e documentos atinentes ao exercício da atividade legislativa".
- O Ato é sobre **acesso** a informação pela Câmara (aplicação da LAI); **não** fala de licença nem de reuso por terceiros dos dados abertos. Isso é leitura minha do texto.

**Termos de uso e política de privacidade do portal (documentação, lido em 2026-11-06):** `https://www2.camara.leg.br/termo-de-uso-e-politica-de-privacidade`. É voltado a quem se cadastra e usa o portal (cadastro, senha, comentários). Não cita dados abertos, licença, atribuição ou reuso. Único ponto técnico: "Podemos coibir a participação de sistemas automatizados ou robôs (scripts, bots, entre outros) que tentem **imitar pessoas**" (item 22). Não é o caso de um coletor que se identifica como tal; a aplicação à API é interpretação (P-16).

**Conclusão:** depois de ler tudo o que a Câmara publica sobre o tema, a Câmara continua **sem licença nem atribuição declaradas**. O que existe é o FAQ (uso, inclusive comercial, sem restrição) e o Art. 27 do Ato, que limita as informações pessoais. O CPF de deputado (que a API de detalhe traz) cai em "número de documentos de identificação pessoal" no § 1º, III; o § 8º não o torna público por si só. Isso reforça a regra do ADR 0005 de não coletar o CPF. Interpretação jurídica é do P-16.

**Não verificado:** a aplicação do Art. 27 ao CPF que a API devolve no detalhe do deputado (por que a Câmara o serve, se o Ato o lista como pessoal); o regulamento do § 10.

## Restrições de armazenamento, transformação e redistribuição
Nenhuma sobre reuso declarada no FAQ nem nos termos do portal (documentação). As restrições existentes são sobre **informações pessoais** (Art. 27 do Ato da Mesa 45/2012, acima). Ausência de restrição declarada não é autorização verificada: PRD §8.2.

## Regras operacionais (decisão de engenharia, não parecer jurídico)
| Tema | Regra proposta | Base |
|---|---|---|
| Atribuição | Citar "Câmara dos Deputados, Dados Abertos" mesmo sem exigência encontrada; o FAQ pede retribuição à sociedade | FAQ (documentação) |
| Taxa | Série, sem paralelismo; pausa entre requisições; respeitar `retry-after: 30` se vier em 429/503 | medido: `retry-after: 30` em todas as respostas, sem 429 |
| Tamanho de página | `itens` ≤ 100 (acima disso houve 504) | FAQ e medido |
| Canal | Arquivos anuais em massa para carga; API para detalhe e atualização incremental | medido |
| Janela | Arquivos regenerados de madrugada (04:00 a 07:00 GMT): coletar depois das 08:00 GMT | medido, um dia só |
| Dado pessoal | Só o que a allowlist do ADR 0005 permite; CPF vem no detalhe da API mas não no CSV em massa: não coletar o detalhe para obter CPF (o Ato da Mesa 45/2012, Art. 27 § 1º, III, lista documentos de identificação como informação pessoal) | ADR 0005; Ato da Mesa 45/2012 (documentação) |
| Robôs | Identificar o coletor com `User-Agent` próprio e honesto; os termos do portal só falam em sistemas que "imitem pessoas" | termos do portal, item 22 |
| Armazenamento e redistribuição | Sem restrição declarada; **não tratar como autorização** até o P-16 | PRD §8.2 |

## Entidades e campos (medido, listagens da API, 2026-11-05)
| Recurso | Campos de cada item da listagem |
|---|---|
| `/deputados` | `id, uri, nome, siglaPartido, uriPartido, siglaUf, idLegislatura, urlFoto, email` |
| `/proposicoes` | `id, uri, siglaTipo, codTipo, numero, ano, ementa, dataApresentacao` |
| `/votacoes` | `id, uri, data, dataHoraRegistro, siglaOrgao, uriOrgao, uriEvento, proposicaoObjeto, uriProposicaoObjeto, descricao, aprovacao` |
| `/legislaturas` | `id, uri, dataInicio, dataFim` |

Resposta de listagem: `{"dados": [...], "links": [...]}`; paginação por `pagina` e `itens`, com `X-Total-Count` e cabeçalho `Link` (`self`, `next`, ...). Recursos documentados (sem medir todos): deputados (e despesas, discursos, eventos, órgãos, frentes, histórico, mandatos externos, ocupações, profissões), proposições (autores, relacionadas, temas, tramitações, votações), votações (orientações, votos), eventos (pauta, deputados, órgãos, votações), órgãos, partidos, blocos, frentes, grupos, legislaturas e `/referencias/*` (27 caminhos).

## Identificadores oficiais (medido)
- Deputado: inteiro (ex.: `220593`), na `uri`. Cada deputado que exerceu mandato por um dia recebe um id exclusivo (documentação, portal).
- Proposição: inteiro (ex.: `2651254`).
- Votação: **texto** no formato `<número>-<número>` (ex.: `2641546-7`), não inteiro.

## Volumes (medido, 2026-11-05)
| O quê | Valor |
|---|---|
| `/deputados` | `X-Total-Count: 513` (página de 100: 35 KB). Páginas 1 e 2: 200 ids distintos. |
| `/proposicoes` (sem filtro) | `X-Total-Count: 15022`; página 151 (a última) traz itens de 2003 a 2007 |
| `/votacoes` (sem filtro de data) | `X-Total-Count: 1452`; item mais antigo observado: `2026-08-11T10:08:39` |
| `/legislaturas` | 57 itens (de 1826 a 2027) |
| `deputados.csv` | 1,3 MB; 7.889 linhas de dados, 7.889 `uri` distintas; legislaturas 1 a 57 |
| `proposicoes-2026` | CSV 42,3 MB; JSON 76,4 MB; XLSX 11,5 MB |
| `proposicoes-1990.csv` | 2,6 MB |
| `votacoes-2025.csv` | 8,8 MB |
| `votacoesVotos-2025.csv` | 58,2 MB |

Tempos de resposta (medido, uma amostra cada): `/deputados` 0,19 a 0,22 s; `/legislaturas` 0,5 s; `/votacoes` p.1 4,4 s e p.15 5,7 s; `/proposicoes` p.1 4,6 s e p.151 10,4 s; arquivo `deputados.csv` 0,45 s.

## Dados pessoais (medido, em agregado)
O CSV de deputados tem as colunas `cpf`, `nomeCivil` e `dataNascimento`. Em 7.889 linhas: `cpf` **vazio em todas**; `nomeCivil` preenchido em todas; `dataNascimento` em 7.004; `municipioNascimento` em 6.519; `dataFalecimento` em 4.359; `urlRedeSocial` em 567. Coerente com o FAQ, que diz não incluir informação pessoal de caráter restrito. Para o P-12 (retenção) e o P-16 (LGPD): o que fica público na fonte ainda inclui nome civil e data de nascimento.

## Problemas conhecidos e limitações
- **Aviso oficial:** a especificação diz que a versão "é ainda incompleta, sujeita a mudanças e não substitui a versão original do Dados Abertos". A página inicial traz alerta de mudança em `/eventos/{id}/pauta`. Implica: conector com versionamento de esquema (PRD §9.2).
- **`ano = 0` em proposições recentes (medido):** 62 dos 100 itens mais recentes de `/proposicoes` têm `ano: 0` (tipos como PRL, EMR, SBT, com `dataApresentacao` de 2026-11). Não usar `ano` como chave sem validar.
- **Escopo das listagens sem filtro (inferência):** `/votacoes` sem filtro de data parece cobrir só uma janela recente (o item mais antigo tem ~86 dias), e não o histórico. Para histórico, os arquivos por ano parecem o caminho. Não confirmei.
- **Paginação profunda é lenta** (10,4 s na página 151 de proposições).
- **Erro fora do padrão:** o 504 com texto simples (acima) quebra um parser que espera JSON de erro. Um 404 normal traz JSON com `status, title, detail, instance, code` e o cabeçalho `x-business-error: true` (medido).
- **Discursos** exigem decodificar Base64 e converter RTF (documentação).

## Insumos para o P-02 (sem decidir)
- A API serve consulta e sincronização por filtros de data; o arquivo em massa serve carga histórica. O volume de um ano (dezenas de MB) cabe em disco comum, mas um conector precisa tratar arquivos grandes sem carregá-los inteiros na memória.
- Sem `ETag` na API e com arquivos regenerados diariamente (inclusive anos fechados), detectar mudança exige comparar conteúdo ou `ETag`/`Last-Modified` dos arquivos, não só a data.
- Ids heterogêneos (inteiro e texto) pedem uma coluna de id de origem em texto.

## Rodada 2: detalhe do deputado e votos individuais (medido, 2026-11-05)
Complementa as seções acima. Só estrutura e contagens; nenhum valor individual foi impresso ou commitado.

**Detalhe `GET /deputados/{id}` (um deputado em exercício, n=1).** Campos: `id, uri, nomeCivil, cpf, sexo, urlWebsite, redeSocial[], dataNascimento, dataFalecimento, ufNascimento, municipioNascimento, escolaridade` e o bloco `ultimoStatus` (`id, uri, nome, siglaPartido, uriPartido, siglaUf, idLegislatura, urlFoto, email, data, nomeEleitoral, situacao, condicaoEleitoral, descricaoStatus` e `gabinete`: `nome, predio, sala, andar, telefone, email`).
- **`cpf` vem preenchido: 11 dígitos, e passa na verificação dos dígitos de CPF** (um deputado; não sei se vale para todos). No CSV em massa `deputados.csv` a mesma coluna está **vazia nas 7.889 linhas** (medido na rodada 1). Ou seja: o mesmo dado sai com tratamento diferente conforme o canal. O FAQ diz que os dados abertos não incluem informação pessoal de caráter restrito (documentação); não interpreto a divergência, só registro.
- `dataNascimento` em `aaaa-mm-dd`; `escolaridade`, `sexo` e `redeSocial` presentes; `ultimoStatus.email` vazio, mas `gabinete.email` e `gabinete.telefone` preenchidos (institucionais; não examinei o conteúdo).
- A listagem `GET /deputados` **não** traz esses campos (só `id, uri, nome, siglaPartido, uriPartido, siglaUf, idLegislatura, urlFoto, email`).

**Votos individuais pela API (não consegui medir).**
- `GET /votacoes/{id}/votos` de uma votação de plenário com objeto: **200 com lista vazia** (`dados: []`), provavelmente votação simbólica.
- `GET /votacoes/{id}/votos` de outra votação de plenário: **504 após cerca de 15 s, com corpo de texto simples** (`upstream request timeout`), **2 tentativas, 2 falhas** (a segunda após 20 s de pausa).
- `GET /votacoes/{id}/orientacoes`: **504 após cerca de 15 s**, 1 tentativa.
- Com o `itens=101` da rodada 1, são **quatro casos do mesmo 504** em chamadas diferentes. Para um conector: subrecursos de votação podem travar de forma repetível; é preciso timeout, retentativa limitada e tratamento de corpo que não é JSON.

**Votos individuais pelo arquivo em massa (`votacoesVotos-2025.csv`, 58,2 MB, lido por `Range` nos primeiros 250 KB).** UTF-8 com BOM, separador `;`, 12 colunas: `idVotacao, uriVotacao, dataHoraVoto, voto, deputado_id, deputado_uri, deputado_nome, deputado_siglaPartido, deputado_uriPartido, deputado_siglaUf, deputado_idLegislatura, deputado_urlFoto`. Nas 751 linhas da amostra (as primeiras do arquivo, enviesadas): 100% preenchidas; `voto` com os valores `Sim` (632), `Não` (117) e `Artigo 17` (2); outros valores, como abstenção ou obstrução, não apareceram e **não foram verificados**. Sem coluna de CPF nem de data de nascimento. Cada linha repete nome, partido, UF e foto do deputado, ou seja, é desnormalizada.

Reproduzir o CPF do detalhe (imprime só comprimento e se são dígitos; o `id` é público):
```bash
curl -sS -H 'Accept: application/json' https://dadosabertos.camara.leg.br/api/v2/deputados/204379 \
  | python3 -c 'import json,sys;c=json.load(sys.stdin)["dados"].get("cpf") or "";print("cpf: comprimento",len(c),"| só dígitos",c.isdigit())'
# esperado em 2026-11-05: cpf: comprimento 11 | só dígitos True
```

**Não verificado nesta rodada:** os campos de todos os deputados no detalhe (o CPF em mais de um); votos nominais pela API; `orientacoes`; a lista completa de valores de `voto`; discursos e despesas (despesas pertencem à Etapa 3, ADR 0005).

## Remedição de `/deputados` (2026-11-10, Sessão 52)
Duas requisições GET identificadas (página 1 e página 6, `itens=100&ordem=ASC&ordenarPor=id`, pausa de 4 s), só agregados:
- **Página 1:** HTTP 200, 35.246 bytes, 2,1 s; `X-Total-Count: 513` (5 páginas de 100 e uma de 13: a página 6 trouxe 13 itens, 5.000 bytes, 3,2 s); `content-type: application/json`; `cache-control: public, max-age=1800`; `retry-after: 30` de novo (sem 429).
- **Corpo:** `{"dados": [...], "links": [...]}`; 9 chaves por item, as mesmas de 2026-11-05 (`id, uri, nome, siglaPartido, uriPartido, siglaUf, idLegislatura, urlFoto, email`); todos os valores escalares (`id` e `idLegislatura` inteiros, o resto texto), nenhum vazio nas 113 linhas lidas; `idLegislatura` 57 em todas; maior valor com 61 caracteres; ids distintos dentro de cada página.
- **Não verificado:** páginas 2 a 5, ids repetidos entre páginas, o comportamento da API com `pagina` fora do intervalo (a coleta só pede até a primeira página incompleta).

## Rodada 3: arquivos anuais de votações e votos de 2026 (2026-11-24)
Duas leituras dos arquivos em massa (`HEAD` e um `GET` de cada, com `User-Agent` identificado e 30 s de pausa), só agregados; nenhum valor pessoal foi impresso. Base de leitura: `/arquivos/votacoes/csv/votacoes-2026.csv` e `/arquivos/votacoesVotos/csv/votacoesVotos-2026.csv`.
- **Tamanhos e tempos:** `votacoes-2026.csv` 5.555.430 bytes (0,44 s); `votacoesVotos-2026.csv` 19.220.425 bytes (0,74 s); `votacoes-2025.csv` 8.764.929 bytes. `Last-Modified` 06:50, 06:56 e 06:52 GMT do mesmo dia. `Accept-Ranges: bytes`; `retry-after: 30` de novo, sem 429. As variantes `.zip` de `votacoes-2026` e `votacoesVotos-2026` dão **404**.
- **Formato:** os dois com BOM UTF-8 e `;`. `votacoes` mistura fim de linha CRLF e LF.
- **`votacoes-2026.csv`:** 20 colunas (`id, uri, data, dataHoraRegistro, idOrgao, uriOrgao, siglaOrgao, idEvento, uriEvento, aprovacao, votosSim, votosNao, votosOutros, descricao, ultimaAberturaVotacao_dataHoraRegistro, ultimaAberturaVotacao_descricao, ultimaApresentacaoProposicao_dataHoraRegistro, ultimaApresentacaoProposicao_descricao, ultimaApresentacaoProposicao_idProposicao, ultimaApresentacaoProposicao_uriProposicao`); **9.153 registros** para 11.188 linhas físicas; `id` no formato `<n>-<n>` nos 9.153, sem repetição; datas de 2026-02-02 a 2026-11-23. `aprovacao`: `1` (8.886), `0` (213), vazio (54). `votosSim`, `votosNao`, `votosOutros`, `idOrgao`, `idEvento` e `ultimaApresentacaoProposicao_idProposicao` só com dígitos ASCII nos 9.153. **951 registros têm quebra de linha dentro de um campo**: 946 só em `ultimaApresentacaoProposicao_descricao` (até 3.426 caracteres), **4 só em `descricao`** e 1 nos dois (em `descricao`, 4 com CRLF e 1 com LF; chega a 575 caracteres). Linhas físicas por registro: 1 em 8.203, de 2 a 10 em 949, e **13 no maior**. Nenhum caractere de controle fora `\n`, `\r` e `\t`.
- **`votacoesVotos-2026.csv`:** 12 colunas (as da Rodada 2); **57.855 votos**, uma linha física por voto; **170 votações** com voto nominal (1,9% das 9.153), todas existentes em `votacoes`; 567 deputados distintos, `deputado_idLegislatura` = 57 em todas; nenhum voto repetido por (votação, deputado); `deputado_siglaPartido` nunca vazio (22 valores); nenhum caractere de controle. `voto`: `Sim` 36.051, `Não` 20.993, `Abstenção` 158, `Artigo 17` 102, `Obstrução` 85, **vazio 466 (todos na votação `2645346-18`)**. `dataHoraVoto` em `aaaa-mm-ddThh:mm:ss`.
- **Totais da fonte contra a contagem dos votos:** `votosSim` e `votosNao` batem em 169 das 170 votações nominais (não verifiquei qual diverge nem por quê).
- **Não verificado:** `votacoesVotos-2025` por dentro (só o tamanho, 58,2 MB, da Rodada 2); `Last-Modified` por mais de um dia; (o significado de `Artigo 17`, `Obstrução` e `aprovacao` foi conferido em 2026-11-26 na documentação oficial: ADR 0032, emenda 3); por que 2025 tem arquivo de votos 3 vezes maior que 2026 em 11 meses.

## Rodada 4: proposições e o "objeto" das votações (2026-11-26, Sessão 107)

Medido com `curl` (uma requisição por arquivo, `User-Agent` genérico) e análise em Python fora do repo, sobre os arquivos de 2026-11-26 (`Last-Modified` entre 04:34 e 07:23 GMT). **Nada foi integrado**; é insumo para a decisão do dono sobre o modelo.

**Arquivos (CSV, separador `;`, BOM, texto entre aspas, registro multilinha):**

| Conjunto | Tamanho (2026) | Linhas | Chave | Colunas relevantes |
|---|---|---|---|---|
| `proposicoes-2026` | 47,1 MB (2025: 90,2 MB) | 54.799 (2025: 107.589) | `id`, único | 31: `siglaTipo`, `numero`, `ano`, `ementa`, `ementaDetalhada`, `keywords`, `dataApresentacao`, `ultimoStatus_*` |
| `votacoesProposicoes-2026` | 3,6 MB | 7.160 | (`idVotacao`, `proposicao_id`), sem repetição | 12: `proposicao_titulo` (ex. "PL 11/2003"), `proposicao_ementa`, `proposicao_siglaTipo`, `_numero`, `_ano` |
| `votacoesObjetos-2026` | 17,2 MB | 39.416 | (`idVotacao`, `proposicao_id`), sem repetição | 12: as mesmas colunas de proposição |
| `proposicoesTramitacoes-2026` | 38,9 MB (2025: 51,7 MB) | não contado | `idTramitacao` | 14: `dataHora`, `sequencia`, `uriProposicao`, `siglaOrgao`, `descricaoTramitacao`, `despacho` (texto livre), `url` |

`proposicoesAutores-2026` (17,1 MB) e `proposicoesTemas-2026` (3,3 MB) existem; as colunas não foram lidas (autores são pessoas: ADR 0005).

**Cobertura das votações de 2026 (9.417 em `votacoes-2026`):**
- **O `0` do `ultimaApresentacaoProposicao_idProposicao` agora é 4.180 votações** (eram 4.101 de 9.153 na medição de 2026-11-24). **Todas** têm proposição em `votacoesProposicoes` (1.850) ou em `votacoesObjetos` (3.618); nenhuma ficou sem. A união dos dois arquivos cobre **as 9.417 votações**.
- `votacoesProposicoes` cobre 7.084 votações (4.749 proposições distintas, no máximo 3 por votação); `votacoesObjetos` cobre 8.842 (22.017 proposições distintas, **até 212 por votação**).
- Dos 4.340 ids distintos e diferentes de 0 em `ultimaApresentacaoProposicao_idProposicao`: 4.306 estão em `votacoesObjetos`, 3 em `votacoesProposicoes`, 3.612 em `proposicoes-2026`, **mais 579 só em `proposicoes-2025`** e 14 em nenhum dos quatro arquivos (anos anteriores não medidos). Ou seja, o arquivo anual de proposições **não basta**: 13% dos ids das votações de 2026 estão no arquivo de 2025.
- Os dois arquivos de votação trazem título, tipo, número, ano e ementa da proposição, então **o que se votou sai deles sem precisar de `proposicoes-YYYY`**.

**Qualidade e risco:**
- `ano` é `0` em 27.940 das 54.799 proposições de 2026 e em 59.259 das 107.589 de 2025: não serve de chave nem de filtro. `proposicoes-2026` traz `dataApresentacao` desde 2005-04-12 (o ano do arquivo não é o ano da apresentação).
- Texto livre, ADR 0005 e ADR 0031 (caracteres de controle em `descricao` recusam a carga): `ementa` chega a 5.259 caracteres em 2026 e **29.947 em 2025**; em `proposicoes-2026` há 528 ementas com quebra de linha e 67 caracteres de controle; em `votacoesProposicoes` o máximo é 993, com 37 quebras e 7 caracteres de controle; em `votacoesObjetos`, 5.259, com 1.355 ementas com quebra e 35 caracteres de controle (contagem de caracteres, não de linhas). `ementa` vazia: 1.398 em `proposicoes-2026`, 612 em `votacoesObjetos`. Ou seja, copiar o padrão de `votacoes-2026` (recusar controle) **pararia a carga**: a política do texto precisa de decisão.
- Tipos mais frequentes em `proposicoes-2026`: PRL 8.506, RPD 8.344, REQ 7.407, PL 5.455, PAR 3.785, RIC 3.068. A maioria não é lei.
- **Plebiscito, só por texto** ("plebiscito" na `ementa`, `ementaDetalhada` ou `keywords`, sem acento e sem caixa): 5 proposições em `proposicoes-2026` (2 PL, 2 REQ, 1 PDL), 5 em `proposicoes-2025`, 4 REQ em `votacoesObjetos`, 0 em `votacoesProposicoes`. Não há campo estruturado de tema por esse critério, e "consulta popular" não foi buscada.
- Tramitação: a API `/proposicoes/{id}/tramitacoes` responde (uma requisição de amostra, 200); o arquivo em massa existe (acima). `despacho` é texto livre e cita agentes públicos pelo nome: não avaliado contra o ADR 0005.

**Não medido:** o significado de `votacoesProposicoes` versus `votacoesObjetos` (qual é a proposição "principal" da votação; a documentação oficial não foi lida: só os ids batem, 4.306 contra 3); as 14 proposições fora dos quatro arquivos; anos anteriores a 2025; as colunas de autores e temas; tramitações (linhas, tamanho de `despacho`, caracteres de controle); estabilidade dos ids entre cargas; licença (segue sem declaração, ver a seção "Termos de uso e licença"). A procura de algo pronto antes de criar (`avaliar-dependencia`, passo 0) **não foi feita** nesta sessão.

**Decisões para o dono (recomendação minha, sem ADR ainda):**

| Decisão | Opção recomendada | Alternativa |
|---|---|---|
| Fonte do "objeto" da votação | `votacoesProposicoes` + `votacoesObjetos` (20,8 MB, 9.417/9.417 votações) | `proposicoes-YYYY` (47 a 90 MB por ano e não cobre o ano anterior) |
| Modelo | Uma tabela de proposições (id, título, tipo, número, ano, ementa) e uma ligação votação–proposição; o `0` vira "sem proposição" na leitura, sem gravar | Só um texto de ementa dentro da votação |
| Tramitações | Fora desta fatia (fatia própria, depois) | Junto, com mais 39 MB por ano |
| Política de texto livre (`ementa`) | Decidir antes de codar: normalizar quebra de linha para espaço (como `descricao`) e recusar ou descartar controle | Recusar a carga inteira, como em `descricao` |
| Plebiscito | Não é fatia própria: ~5 proposições por ano por texto; atender por busca de texto quando a busca cobrir proposições | Fatia dedicada (não recomendo) |

## Rodada 5: tramitações das proposições (2026-11-27, Sessão 113)

Medido com `curl` (uma requisição por arquivo, `User-Agent` genérico) e análise em Python fora do repo, sobre `proposicoesTramitacoes-2026` (38.524.001 bytes, `Last-Modified` 2026-11-27 05:32 GMT) e os dois arquivos de votações de 2026 da mesma data. **Nada foi integrado.**

| Fato | Valor |
|---|---|
| Linhas | 118.724 (todas de 2026 pela `dataHora`, sem data inválida) |
| Colunas (14, por nome) | `idTramitacao`, `dataHora`, `sequencia`, `uriProposicao`, `siglaTipo`, `numero`, `ano`, `siglaOrgao`, `uriOrgao`, `regime`, `descricaoTramitacao`, `codSituacao`, `despacho`, `url` |
| **`idTramitacao`** | **Não é chave**: 400 valores distintos em 118.724 linhas (o `1` aparece 11.093 vezes); é a posição dentro da proposição, e 285 dos 400 valores aparecem em mais de uma proposição |
| Proposições distintas | 46.295 (id extraído de `uriProposicao`, que sempre termina em `/proposicoes/<id>`) |
| Cobertura das proposições das votações | 9.869 das 26.754 ids dos dois arquivos de votações têm tramitação em 2026 (28.807 linhas); o resto está em anos anteriores (**não medido**) |
| (proposição, `sequencia`) repetido | 51 pares: 38 iguais em `dataHora`, `siglaOrgao` e `descricaoTramitacao` (19 só diferem em `codSituacao`, que não é ingerido), e **13 eventos diferentes com o mesmo número de sequência** (data, órgão ou descrição mudam) |
| `sequencia` vazia | 1 linha (proposição 2603645, `CSAUDE`, "Notificações"); as demais são numéricas, até 1.096 |
| Tamanhos | `siglaOrgao` até 10, `descricaoTramitacao` até 57 (112 valores distintos, 74 órgãos), `regime` até 36, `despacho` até 3.426 (3 vazios) |
| Caracteres de controle | nenhum nas colunas candidatas (`idTramitacao`, `dataHora`, `sequencia`, `siglaOrgao`, `descricaoTramitacao`) |

- **Consequência para o modelo:** a chave de uma tramitação não é o `idTramitacao` nem (proposição, `sequencia`) (recusar nos 13 conflitos e na linha vazia pararia a coleta todo dia). Decisão do dono em 2026-11-27: chave por (proposição, `sequencia`, `dataHora`, `siglaOrgao`, `descricaoTramitacao`), com `sequencia` nula quando vazia. **Por que `sequencia` entra na chave (medido):** sem ela a chave (proposição, `dataHora`, `siglaOrgao`, `descricaoTramitacao`) deixa 117.434 das 118.724 linhas e **perde 1.290** (1.021 chaves repetidas, 999 com `sequencia` diferente, até 21 linhas na mesma chave); com ela sobram 118.684 e se perdem só 40 (38 chaves repetidas, todas iguais na allowlist, no máximo 3 linhas).
- **Decisões do dono (2026-11-27):** `despacho` não é ingerido (ADR 0005); só 2026 nesta fatia.
- **Divergência a explicar:** a união dos ids de `proposicao_id` nos dois arquivos de 2026 deu 26.754 hoje; o ADR 0033 e a coleta real da Sessão 112 contaram 26.745. Pode ser arquivo mais novo (mudou entre 2026-11-26 e 27) ou outra contagem; **não verificado**.
- **Não medido:** anos anteriores a 2026 (cobertura das 16.885 proposições sem tramitação em 2026); o significado de `codSituacao` e `regime`; estabilidade do arquivo entre cargas; a API `/proposicoes/{id}/tramitacoes` como alternativa.

## Rodada 6: `deputados.csv` para a identidade dos deputados (2026-12-24, Sessão 292)

Uma leitura do arquivo público (`/arquivos/deputados/csv/deputados.csv`, 1.374.034 bytes, `sha256` `d5a08d8d280662da7c260020c8f8edf70eab52aa1f17725eed07fd2268dfb15f`), só contagens e formatos:
- 13 colunas (as da seção "Formatos") e **7.891 linhas** de dados, com 7.891 `uri` distintas; nenhum campo com quebra de linha.
- `uri`: todas com prefixo `https://dadosabertos.camara.leg.br/api/v2/deputados/` e sufixo só de dígitos (ids distintos, maior 238.160); não há coluna `id`.
- `nomeCivil`: preenchido em 7.891/7.891; de 8 a 63 caracteres; nenhum caractere de controle; nenhum espaço nas pontas.
- `dataNascimento`: `aaaa-mm-dd` em 7.007 linhas (884 vazias), todas datas válidas de calendário; menor ano 1753, maior 2001.
- `ufNascimento`: vazia em 965; 28 valores distintos de 2 letras maiúsculas; **6 linhas com 1 código de 2 letras fora das 27 UFs**; nenhum marcador nem minúscula.
- `idLegislaturaInicial`/`idLegislaturaFinal`: valores de 1 a 57; 649 linhas terminam na 57 (não são só os 513 em exercício).
- `cpf`: vazio em todas (coerente com a seção "Dados pessoais").
- **Allowlist do conjunto `camara/deputados-identidade` (ADR 0047):** `uri`, `nomeCivil`, `dataNascimento` e `ufNascimento`; os três últimos são internos. `cpf`, `nome`, legislaturas inicial e final, sexo, redes, website, falecimento e município ficam fora e são descartados na leitura.
- **Não medido:** outros dias (o arquivo é regenerado de madrugada), se o formato da data se mantém em arquivos antigos, se o código de UF fora das 27 é sempre o mesmo, e a coleta real pelo `ingest` (nesta sessão só código, testes e CI).

## Reproduzir as medições
Use um `User-Agent` genérico e espere alguns segundos entre as requisições.
```bash
B=https://dadosabertos.camara.leg.br/api/v2
curl -sS -D - -o /dev/null -H 'Accept: application/json' "$B/deputados?itens=100&pagina=1"   # X-Total-Count, Cache-Control, retry-after
curl -sS -I https://dadosabertos.camara.leg.br/arquivos/proposicoes/csv/proposicoes-2026.csv   # tamanho e Last-Modified
curl -sS "$B/api-docs" | python3 -c 'import json,sys;print(len(json.load(sys.stdin)["paths"]))'  # 78
```
O `itens=101` (504) não é para repetir sem necessidade.

## Estado da integração
Lista de deputados em exercício (`camara/deputados`, ADR 0021, 0022 e 0027): coletada de verdade em banco de **desenvolvimento** (execuções 5 a 7: a 5 falhou em `download`, a 6 gravou 513 linhas, a 7 deu "arquivo igual", 0 linhas) e normalizada em 2026-11-13 (Sessão 67): 513 deputados, todos em exercício, legislatura 57, partido vazio em 0; segunda normalização sem criar nada; chaves do bruto exatamente as 6 da allowlist; API interna com 200 e as chaves esperadas, e 404 para código inexistente. Nada em produção. Votações e votos da Câmara: ver os ADR 0031 e 0032. **Proposições das votações** (`camara/votacoes-proposicoes-2026` e `camara/votacoes-objetos-2026`, ADR 0033): modelo, normalização, catálogo (desabilitados) e admin integrados nas Sessões 108 e 109, **só com testes e CI**; coleta real e normalização com o dado real: não feitas; API e página: não. Detalhe do deputado: nada integrado. **Identidade dos deputados** (`camara/deputados-identidade`, ADR 0047, Sessão 292): conjunto, parser, normalização, campos internos de `Deputy` e retirada pela fonte (lápide, disjuntor e `apply_tombstones`) no código e em testes; sem coleta real nem normalização no banco do dono.

## Ainda não medido nesta rodada
Taxa máxima aceita sem bloqueio; comportamento de `429` ou bloqueio por IP; XML e ODS; despesas, discursos e votos por deputado (volumes e custo); consistência entre a API e os arquivos para o mesmo registro; estabilidade dos ids ao longo do tempo; completude histórica.
