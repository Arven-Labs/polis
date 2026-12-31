# 0005: Minimização de dados pessoais (P-12)

**Data:** 2026-11-05

## Contexto
O PRD §11 exige minimização de dados pessoais e política de retenção, e o §4 põe a privacidade como princípio. A medição das três fontes do primeiro corte (`project/fontes/`) mostrou o risco concreto: o CSV aberto de candidatos do TSE de 2026 traz o CPF completo e válido de cada candidato e o título de eleitor, com o **mesmo esquema** de 2024, onde a coluna do CPF era uma constante. Quem só valida o esquema não percebe a mudança.

O PRD §9.1 ("preservar o dado original quando permitido") e o §4 (verificabilidade) puxam no sentido oposto da minimização quando o original contém CPF. Este ADR resolve essa tensão. Ele **refina a leitura** do §9.1 (preservar o original *filtrado*, com hash e URL de origem) e não altera o PRD. A interpretação jurídica (LGPD, nome social, dado sensível) continua no P-16 e não está validada.

## Decisão

1. **Lista de permissão de colunas por fonte (allowlist).** Cada fonte declara as colunas que ingere. O que não está na lista é descartado **na leitura** e nunca chega ao banco. Vale para fontes futuras: nenhuma fonte entra sem allowlist declarada no cadastro de fontes (PRD §8.1).
2. **Ligação de pessoas entre fontes** por ids de origem (`id` da Câmara, `CodigoParlamentar` do Senado, `SQ_CANDIDATO` do TSE) mais atributos públicos (nome, data de nascimento, UF de nascimento), com revisão humana nos casos ambíguos (homônimos, PRD §6.1). **Sem CPF e sem título de eleitor, nem em hash.** A ligação é uma afirmação com evidência, pode ser desfeita e nunca apaga as origens (PRD §9.3 e §9.4).
3. **Fora da Etapa 1:** bens de candidatos, prestação de contas, doações e fornecedores (carregam CPF/CNPJ de terceiros e valores). Entram na Etapa 3, com nova rodada do P-12 e validação do P-16.
4. **Atributos demográficos do TSE** (cor/raça, gênero, estado civil, grau de instrução, ocupação) não são ingeridos na Etapa 1. Entram, um a um, quando uma funcionalidade concreta pedir e o P-16 validar.
5. **Camada bruta filtrada:** guarda só as colunas da allowlist, mais o SHA-256 do arquivo original, a URL, a data de geração e o `ETag`.
6. **Mudança na fonte:** leitura por **nome de coluna**, nunca por posição. Coluna permitida que sumiu ou mudou de formato: **falha fechada** (a carga daquele arquivo para, nada é gravado, alerta). Coluna nova fora da allowlist: ignorada, com alerta. Cada fonte tem testes de contrato com arquivos de exemplo pequenos.
7. **Data de nascimento:** guardada completa, só para uso interno (ligação e revisão); exposta no máximo como **ano de nascimento**, na interface e na API pública (PRD §14).
8. **Nome:** a interface e a API exibem o nome público (parlamentar ou de urna); o **nome social prevalece** sobre o civil; o **nome civil é só interno** e nunca é exposto nem vai para logs.
9. **Retirada pela fonte:** falha técnica (5xx, arquivo ausente, download cortado) **nunca apaga**. Registro ausente de um arquivo **íntegro** (hash e contagem batendo, esquema válido) vira "retirado pela fonte": some da interface e da API pública na mesma carga, os campos pessoais são apagados do banco e da camada bruta filtrada, e fica uma **lápide** (id de origem, fonte, data da retirada). Após restaurar um backup, as lápides são reaplicadas antes de qualquer exposição pública.
10. **Pedidos de correção ou remoção:** dado que vem de uma fonte é encaminhado à fonte, e o polis segue o que ela fizer (decisão 9). Dado produzido pelo polis (ligações, análises) é corrigido ou removido pelo polis, com registro do que mudou e por quê. Pedidos com base na LGPD passam por validação jurídica (P-16) antes de qualquer resposta. Prazo de resposta: não fixado aqui.
11. **Retenção da camada bruta filtrada:** as últimas **3 cargas por arquivo** (valor inicial, ajustável sem mudar a regra). A história de alterações vive no modelo normalizado, com origem e data (PRD §4).

Pressupostos: os campos internos (data completa, nome civil) só são acessíveis ao administrador (PRD §11, "controle de acesso administrativo"). Nada disso vai a público antes da validação do P-16 (PRD §11, último parágrafo).

### Allowlist inicial

Ponto de partida para revisão. Cada coluna é conferida contra o dicionário de dados da fonte na implementação.

| Fonte | Entra | Interno (nunca exposto) | Fora |
|---|---|---|---|
| **TSE** `consulta_cand` | Tipo, ano, turno e código da eleição; cargo; UF e unidade eleitoral; `SQ_CANDIDATO`, `NR_CANDIDATO`, `NM_URNA_CANDIDATO`, `NM_SOCIAL_CANDIDATO`; partido, federação e coligação; situação da candidatura e resultado; `DT_GERACAO`, `HH_GERACAO` | `NM_CANDIDATO` (nome civil; assumido, não confirmado no dicionário de dados), `DT_NASCIMENTO`, `SG_UF_NASCIMENTO` | `NR_CPF_CANDIDATO`, `NR_TITULO_ELEITORAL_CANDIDATO`, `DS_EMAIL`, gênero, grau de instrução, estado civil, cor/raça, ocupação, `CD_SITUACAO_CANDIDATURA` (0% preenchida na amostra), fotos |
| **Câmara** (API e `deputados.csv`) | `id`, `uri`, `nome`, partido, UF, legislaturas inicial e final; proposições (`id`, tipo, número, ano, ementa, data); votações (`id`, datas, órgão, objeto, descrição, aprovação); votos individuais: `idVotacao`, `dataHoraVoto`, `voto`, `deputado_id`, `deputado_siglaPartido` (partido no momento do voto) | `nomeCivil`, `dataNascimento`, `ufNascimento` | **`cpf` (vem vazio no CSV em massa, mas preenchido e válido no detalhe `/deputados/{id}` da API; descartar na leitura nos dois canais)**, `email`, `sexo`/`siglaSexo`, `escolaridade`, redes sociais e site, município de nascimento, data de falecimento, gabinete, `urlFoto`; nos votos, `deputado_nome`, `deputado_uri`, `deputado_uriPartido`, `deputado_siglaUf`, `deputado_urlFoto` |
| **Senado** (ver emenda de 2026-11-28) | Processo (`id`, `codigoMateria`, identificação, ementa, datas, situação, tipo, URL); votação (`identificacao`, `ementa`, `sigla`, `numero`, `ano`, `idProcesso`, `codigoMateria`, `codigoSessaoVotacao`, `dataSessao`, `resultadoVotacao`); senadores: `CodigoParlamentar`, `NomeParlamentar`, `SiglaPartidoParlamentar`, `UfParlamentar`, mandato (códigos, legislaturas, exercícios, titular e suplentes por código), filiações (partido e datas), comissões (código, sigla, nome, participação, datas); votos individuais: `codigoParlamentar`, `siglaVotoParlamentar`, `siglaPartidoParlamentar` | `NomeCompletoParlamentar`, `DataNascimento`, `UfNaturalidade` | `EmailParlamentar`, telefones, `EnderecoParlamentar`, `Naturalidade` (município), `SexoParlamentar`/`sexoParlamentar`, `FormaTratamento`, fotos e URLs particulares, serviços; nos votos, `nomeParlamentar`, `siglaUFParlamentar`; `totalVotosSim`/`Nao`/`Abstencao` (vêm nulos nas votações nominais; calcular a partir dos votos) |

### Revisão da allowlist (Sessão 7, 2026-11-05)

Depois de medir os endpoints de senadores e os votos individuais (`fontes/senado.md` e `fontes/camara.md`, "Rodada 2"), a tabela acima foi corrigida. **As 11 decisões não mudaram.** O que mudou:
- **CPF da Câmara:** a versão anterior dizia "`cpf` (vem vazio)", medido só no CSV em massa. O detalhe `/deputados/{id}` da API devolve o CPF preenchido e válido (um deputado). A coluna continua fora da allowlist e é descartada na leitura nos dois canais; o ponto reforça a decisão 1 (descarte na leitura) e a 6 (leitura por nome de coluna): o mesmo dado muda de tratamento conforme o canal.
- **Votos individuais** entram na Etapa 1 (ato público). Cada linha de voto carrega só o id do parlamentar, o voto, a data e o partido no momento do voto. Nome, UF, foto e sexo ficam na tabela de pessoas, e a ligação é feita pelo id. Isso evita repetir dado pessoal em milhões de linhas.
- **Totais de votação do Senado:** `totalVotosSim`, `Nao` e `Abstencao` vêm nulos nas votações nominais; os totais devem ser calculados a partir dos votos individuais.
- **Valores de voto:** o Senado usa `Sim`, `Não`, `AP`, `LS`, `P-NRV`, `NCom` e `Presidente (art. 51 RISF)`; a Câmara, pelo menos `Sim`, `Não` e `Artigo 17`. O significado das siglas ainda não foi verificado; o conector deve guardar o valor original e mapeá-lo para um conjunto próprio só depois de verificado.
- **Senadores:** `DataNascimento`, `UfNaturalidade` e `NomeCompletoParlamentar` ficam como internos (decisões 2, 7 e 8). Endereço, e-mail e telefones parecem institucionais (n=1) e não são necessários, então ficam fora.

### Emenda de leitura (2026-11-25, ADR 0031)
Na linha da Câmara, **entram** `deputado_idLegislatura` nos votos (metade da chave de `Deputy`, com `deputado_id`; não é dado pessoal) e os totais `votosSim`, `votosNao` e `votosOutros` nas votações (contagens). Nada que já estava fora passa a entrar. As 11 decisões não mudam.

### Emenda de leitura (2026-11-28, ADR 0036)
A linha **Senado** do processo ("`id`, `codigoMateria`, identificação, ementa, datas, situação, tipo, URL") fica lida, contra o dicionário do Senado (OpenAPI 4.1.3.120), como estas 10 colunas de `/processo`: `id`, `codigoMateria`, `identificacao`, `ementa`, `tipoDocumento` ("tipo"), `dataApresentacao`, `situacaoAtual`, `dataSituacaoAtual`, `dataUltimaAtualizacao` ("datas") e `urlDocumento`. **Não entram** `autoria`, `apelido` e as demais colunas do esquema. Nada que já estava fora passa a entrar. As 11 decisões não mudam.

### Emenda à decisão 6 (2026-12-27, P-37, ADR 0039)
Coluna nova fora da allowlist segue ignorada, com alerta, **até um teto**: nos leitores de ZIP e no `JsonListReader` (JSON), se os nomes distintos dessas colunas passam de 100.000 caracteres, a carga do arquivo falha fechada, sem gravar nada (proteção de memória contra fonte hostil). E o nome só é registrado se a carga der certo e o arquivo tiver linhas, porque num cabeçalho quebrado ele pode ser um valor (ADR 0048, P-53 e P-54).

Ainda não medido: o CPF no detalhe para mais de um deputado; os votos nominais da Câmara pela API (travaram em 504); a lista completa de valores de `voto`; discursos e apartes.

### Emenda de leitura (2026-11-28, ADR 0029)
**Ampliação da allowlist dos votos do Senado, com decisão do dono em 2026-11-28 de manter esta emenda.** A linha **Senado** da tabela acima põe, nos votos individuais, `nomeParlamentar` e `siglaUFParlamentar` em "Fora" e manda calcular `totalVotosSim`/`Nao`/`Abstencao` a partir dos votos; a "Revisão da allowlist (Sessão 7)" justifica que nome e UF ficam na tabela de pessoas e a ligação é feita pelo id, o que "evita repetir dado pessoal em milhões de linhas". **O ADR 0029 (2026-11-13, decisões 3, 5 e 6) ampliou a allowlist** e é o que está no código: o conjunto `senado/votacoes` tem 19 colunas e **inclui** `nomeParlamentar`, `siglaUFParlamentar` e os três totais, que passam de "Fora" para "Entra" (`apps/sources/catalog.py`, entrada `"slug": "votacoes"`, `allowed_columns`). O custo foi aceito no ADR 0029 ("Chave estrangeira do voto para `Senator`", em "Alternativas": "3 campos duplicados por voto"): o voto guarda nome, partido e UF do momento do voto, sem chave para `Senator`, e isso contraria o motivo da Revisão da Sessão 7. Os totais são gravados como a fonte manda (nulos nas abertas, ADR 0029, decisão 6); o "calcular a partir dos votos" não foi abandonado, mudou de lugar: a `contagem_por_sigla` é calculada pelo polis na leitura, sem gravar nada (ADR 0030, decisão 3). `votacaoSecreta` é só uma coluna a mais que a tabela não lista; não contradiz nada. Vale o ADR 0029 para esse conjunto (a lista de senadores já guarda nome e UF, ADR 0028, decisão 2). O resto da linha (sexo, `descricaoVotoParlamentar`, nome civil e demais itens de "Fora" e "Interno") não muda. As 11 decisões não mudam.

### Ampliação da allowlist (2026-11-29, ADR 0037)
Os informes legislativos dos processos do Senado (`GET /processo/{id}`, `autuacoes[].informesLegislativos[]`) entram com **5 campos por informe**, decisão do dono em 2026-11-29: `id`, `data`, `colegiado.sigla`, `enteAdministrativo.sigla` e `siglaSituacaoIniciada`, mais o `id` do processo pedido. Não é emenda de leitura: a linha **Senado** da tabela acima não lista tramitação nem informe, então são campos novos de uma entidade nova. **Ficam fora** `descricao` (texto livre com menções a senadores e a convidados de audiência; decisão do dono, como o `despacho` da Câmara no ADR 0034), `documentosAssociados` e a `autoria` dentro dele, `colegiado.nome`, `enteAdministrativo.nome`, `idSituacaoIniciada`, `movimentacoes`, `situacoes` e `despachos`. As três siglas são **hipótese** de dado institucional (34, 16 e 22 valores distintos medidos, nenhum listado): a leitura as limita a um formato e a um tamanho medidos (ADR 0037, decisões 6 e 13), para texto livre falhar fechado.

## Alternativas
- **Ingerir tudo e esconder o que for sensível só na exibição:** descartado. Uma coluna nova ou uma que muda de conteúdo (o CPF do TSE) já estaria no banco, e cada tela teria de lembrar de escondê-la. Lista de permissão falha para o lado seguro; lista de bloqueio falha para o lado inseguro.
- **Camada bruta intacta (com CPF):** descartada. Guardaria o que a decisão 1 manda descartar. Custo aceito da alternativa escolhida: se uma coluna entrar na allowlist depois, é preciso baixar de novo da fonte.
- **Nenhuma camada bruta:** descartada. Impede reprocessar e auditar cargas recentes.
- **CPF ou título como chave de ligação, mesmo em hash:** descartado. O CPF tem cerca de 10⁹ valores possíveis, e um hash sem segredo é reversível por força bruta; com HMAC o risco cai, mas passa a existir uma chave a proteger e o dado continua pessoal pela LGPD.
- **Não guardar a data de nascimento:** descartado por piorar demais a ligação entre fontes.
- **Expor a data de nascimento completa ou o nome civil:** descartado (minimização; risco ao exibir o nome civil de quem usa nome social).
- **Reter registros retirados pela fonte:** descartado. Manteria um dado que a fonte decidiu retirar, talvez por ordem judicial ou pedido de remoção.
- **Corrigir dados de fonte no polis:** descartado. Quebraria a rastreabilidade (PRD §4).

## Consequências
- A ligação entre fontes fica menos automática e depende de revisão humana nos ambíguos.
- Uma coluna adicionada à allowlist depois exige nova carga da fonte (a fonte pode ter mudado nesse meio-tempo).
- Perde-se o histórico dos registros retirados pela fonte.
- O conector precisa de leitura por nome de coluna, validação de formato, testes de contrato por fonte, detecção de arquivo íntegro e uma tabela de lápides reaplicada após restauração de backup.
- Nenhuma fonte entra sem allowlist declarada no cadastro de fontes.
- **Não substitui o P-16:** a interpretação jurídica (LGPD, nome social, dado sensível, prazo de resposta a pedidos) continua em aberto. Vale reconferir o CPF do TSE de 2026, que é uma medição de um único dia.
- Habilita desenhar o schema (P-02, P-05) sabendo quais colunas existem.

## Atualização (Sessão 313, 2026-12-28): log do banco de produção (P-42, PR #1836)

- O PostgreSQL de `compose.prod.yaml` sobe com `log_min_error_statement=panic` e `log_error_verbosity=terse`: o erro registrado não leva o comando nem `DETAIL` e `CONTEXT`, que carregavam os valores das linhas (decisão 8). Um passo do CI prova com um valor-isca.
- **Limites:** a mensagem principal de alguns erros ainda cita um valor; um `PANIC` ainda registra o comando (não provocado); ~~o banco de desenvolvimento continua gravando tudo (P-44)~~ (fechado na Sessão 336, PR #1980: o banco de desenvolvimento também sobe com as duas opções; ver Atualização abaixo); o erro que chega ao cliente continua completo nos comandos sem tratamento próprio (`propose_person_links` passou a mostrar só a classe na Sessão 314, P-45; `apply_tombstones`, na Sessão 318, P-46).

## Atualização (Sessão 336, 2026-12-30): log do banco de desenvolvimento (P-44, PR #1980)

- O PostgreSQL de `compose.yaml` sobe com as mesmas opções do de produção (P-42): `command: postgres -c log_min_error_statement=panic -c log_error_verbosity=terse` (`compose.yaml:10-20`). O erro registrado não leva o comando (`STATEMENT`) nem `DETAIL` e `CONTEXT`; a mensagem principal continua (e às vezes cita um valor). O `Ponta a ponta`, que usa `compose.yaml`, também sobe o `db` assim.
- Um passo novo no job `compose` de `.github/workflows/compose.yml` prova com o valor-isca `ISCA-NAO-VAZAR` os três erros (jsonb com NUL, chave duplicada e conexão derrubada), com controle de que os três chegaram ao log: vermelha `0a807a8` (a isca apareceu em `CONTEXT`, `DETAIL` e `STATEMENT`), verde `fda381b` (6 workflows). Mutações: sem `panic`, sem `terse` e `panic`→`fatal` derrubam o passo novo do job `compose`.
- **Limites:** a mensagem principal de alguns erros ainda cita um valor; um `PANIC` ainda registra o comando (não provocado); o passo depende dos literais das mensagens do PostgreSQL 18 (tag `postgres:18` não fixada por digest, exposição anterior do P-42); o primeiro `up` no PC do dono recria o contêiner `db` (volume `pgdata` preservado; não medido localmente); o log do `web`/Django em desenvolvimento não foi conferido (fora do escopo).
