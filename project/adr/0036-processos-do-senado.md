# 0036: Senado: cadastro dos processos citados pelas votações, por `idProcesso`

**Data:** 2026-11-28

**Estado:** rascunho para aprovação do dono. Nada aqui foi implementado.

## Contexto
A votação do Senado (ADR 0029) guarda `process_id` e `matter_id` sem ligação com nenhum cadastro, e o Senado não tem proposição no polis (a Câmara tem, ADR 0033). A Etapa 1 do PRD (§15) lista "Proposições e tramitações". A medição da Sessão 121 (`fontes/senado-processo-ids.md`, `-tramitacao.md`, `-regras.md`, PRs #370 a #372) mostrou:
- `GET /processo` exige ao menos um filtro, devolve uma lista sem paginação e aceita `idProcesso` repetido (43 ids numa requisição: 47 KB, 0,36 s).
- Por ano do número, 2026 liga só **33 das 90 votações (37%)** dos últimos 365 dias; 2025 e 2026 juntos ligam 68. Só os processos que as votações citam ligam 90 de 90 **por construção**: são **71** nessa janela.
- Tramitação só existe em `GET /processo/{id}`, uma requisição por processo (3,5 h a 10,7 h para a legislatura inteira).
- `id` e `codigoMateria` são 1:1 (28.355 processos lidos).
- O dicionário de dados é o OpenAPI do Senado (`/v3/api-docs`, versão 4.1.3.120, lido em 2026-11-28): o esquema `processo` tem 21 campos, **nenhum marcado como obrigatório**.

## Decisão
1. **Universo: só os processos citados pelas votações do Senado**, pedidos por `GET /processo?idProcesso=<id>&idProcesso=<id>...`, em **blocos de 20 ids**, em série (ADR 0008: pausa de 3 s, `User-Agent` fixo). Alternativas por ano ou por `tramitando` foram descartadas (abaixo). Os ids saem do **bruto** da última carga bem-sucedida de `senado/votacoes` (`RawRecord.values["idProcesso"]`, lido dentro de `apps.sources`), sem importar `apps.legislature`. Sem carga anterior ou sem ids, a coleta é **recusada** (`schema`), sem gravar nada.
2. **Conjunto `senado/processos`**, formato novo `json_senado_process` (aditivo no enum de `Dataset.format`; `json_senado_processos` passaria dos 20 caracteres da coluna), por decisão do dono no admin (`owner_decision`), **desabilitado ao nascer**, uma requisição por bloco por dia, **depois** da coleta das votações. A justificativa da licença é sua e não está neste texto.
3. **Allowlist de 10 colunas** (emenda de leitura no ADR 0005, abaixo): `id`, `codigoMateria`, `identificacao`, `ementa`, `tipoDocumento`, `dataApresentacao`, `situacaoAtual`, `dataSituacaoAtual`, `dataUltimaAtualizacao`, `urlDocumento`. **Fora, e por quê:** `autoria` e `apelido` (texto livre que pode citar pessoa; o ADR 0005 não os lista); `objetivo`, `tipoConteudo`, `casaIdentificadora`, `enteIdentificador`, `tramitando`, `dataDeliberacao`, `siglaTipoDeliberacao`, `normaGerada`, `ultimaInformacaoAtualizada`, `idDocumento` e `idItemDigital` (não listados no ADR 0005 e sem uso nesta fatia).
4. **Colunas opcionais** (`JsonListReader(optional_columns=...)`, #374, regra "ao menos um item da carga tem a coluna"): `situacaoAtual`, `dataSituacaoAtual`, `urlDocumento` e `dataUltimaAtualizacao`. Medido nos 28.355 processos lidos: ausentes em 2.910 (as duas primeiras), 483 (`urlDocumento`) e 19.565 (`dataUltimaAtualizacao`). **Não medido** para os 71 processos citados por votações. As outras 6 colunas são obrigatórias: `ementa` nunca vazia na medição.
5. **Valores:** `max_value_chars` próprio do formato, **20.000** (a `ementa` mede até 5.104; 4 vezes o maior, como o ADR 0033). `ementa`: quebra de linha, CR, TAB, U+2028 e U+2029 viram **um espaço**; outro caractere de controle recusa a linha. Datas: `dataApresentacao` e `dataSituacaoAtual` são `aaaa-mm-dd`; `dataUltimaAtualizacao` é data e hora com fração (`2024-09-13T13:53:20.195`, de 0 a 6 dígitos), **sem fuso**: a fonte não declara, e grava-se como horário de Brasília, **não verificado** (como o ADR 0034, decisão 7).
6. **Falha fechada** (ADR 0005, decisão 6): id repetido na resposta, item sem `id` inteiro, item fora dos ids pedidos, lista vazia para um bloco que tinha ids, ou qualquer linha rejeitada desfaz a carga. Ordem estável por `id`: o mesmo conteúdo dá o mesmo SHA-256.
7. **Modelo `SenateProcess`** (`legislature`, migração aditiva): `process_id` único, `matter_id`, identificação, ementa, tipo do documento, data de apresentação, situação (em branco se ausente), data da situação (nula), última atualização (nula), URL (em branco). **Sem chave** para `SenateVoting` (a ligação é por `process_id`, na leitura, como `CamaraVoting` ↔ proposição no ADR 0033). Upsert por `process_id`, uma transação, nunca apaga.
8. **Retirada pela fonte:** nunca apaga, como os ADR 0029, 0033 e 0034. A decisão 9 do ADR 0005 (lápide) **não é implementada aqui**: o processo não é dado pessoal e a tabela só cresce com o que as votações citam.
9. **Fora desta fatia:** tramitações (`GET /processo/{id}`), `autoria`, API interna e página, e qualquer ligação visível ao usuário.

## Alternativas
- **Por ano do número (`?ano=`):** descartada; 2026 liga 37% das votações e o ano é do número, não da apresentação.
- **`?tramitando=S` (10.951) ou `?tramitouLegislaturaAtual=S` (26.978, 22,9 MB):** descartadas para esta fatia; estouram o teto de 10.000 itens do leitor, trazem a maioria de processos nunca votados e o último tem latência medida não confiável. Voltam se a fatia de tramitações exigir.
- **Ids lidos de `SenateVoting`** (tabela normalizada): descartada; a coleta roda antes da normalização e quebraria a fronteira `sources` → `legislature` (`config/settings.py:92-94`).
- **Coluna opcional por lista simples (sem "ao menos um"):** descartada; deixaria passar calada a coluna que a fonte retirou de todos os itens, contra o ADR 0005, decisão 6.
- **Completar `null` na função de coleta:** descartada pelo mesmo motivo (esconde o sumiço de uma coluna).
- **`tipoConteudo` como "tipo":** descartada; o dicionário mostra `tipoConteudo` = "Norma Geral" (natureza) e `tipoDocumento` = "Projeto de Lei Ordinária" (o tipo da proposição).
- **Lápide para processos retirados:** descartada (decisão 8).

## Consequências
- O conjunto nasce **sem licença declarada** (`owner_decision`): a justificativa e o P-16 continuam seus; nada vai a público antes.
- **Dependência de ordem:** o conjunto de processos só vê votações já coletadas. Um processo de votação nova entra na carga seguinte. Não li como o agendador ordena dois conjuntos; é inferência.
- **Teto de URL não medido:** 43 ids (cerca de 817 caracteres) funcionaram; blocos de 20 deixam margem, mas o limite do servidor segue desconhecido.
- A votação já guarda ementa e identificação; o processo acrescenta tipo, situação, datas e URL.
- Reversível: desabilitar o conjunto. Duas migrações aditivas (`sources`: valor no enum; `legislature`: tabela nova).
- **Não validado por mim:** a coleta real (volumes, tempo, resposta de `idProcesso` repetido com 20 ids), a estabilidade dos ids de processo entre cargas, e a presença das colunas opcionais nos 71 processos.
