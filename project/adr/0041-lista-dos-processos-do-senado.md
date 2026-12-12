# 0041: Lista pública dos processos do Senado: só os que as votações citam, filtros por sigla e ano de apresentação

**Data:** 2026-12-07

**Estado:** plano aprovado pelo dono em 2026-12-07. A escolha dos filtros (sigla e ano de apresentação, sem número) é do dono; o resto era "assumido" no plano e foi aprovado com ele. Implementado no PR #848 (Sessão 175). Só localhost: nada é público (P-16).

## Contexto
O PR 1 da Etapa 1 entregou a lista das proposições da Câmara (ADR 0040). Falta o equivalente do Senado: hoje um processo só se alcança pelo detalhe de uma votação (`/senado/processos/<id>/`, ADR 0038). O que existe em `SenateProcess` é só o que uma votação do Senado coletada cita (ADR 0036, decisão 1; 71 processos na 1ª coleta): não é o universo dos processos do Senado (os 28.355 do ADR 0036 são a união das consultas medidas à fonte, "de todos os anos que as consultas alcançaram" em `fontes/senado-processo-ids.md`, e não o que o polis guarda).

Diferença para a Câmara: `SenateProcess` não tem colunas de sigla, número e ano. Tem `identificacao` (texto, como `PEC 1/2026`, até 60 caracteres), `tipoDocumento` (nome por extenso, como "Projeto de Lei Ordinária") e `dataApresentacao` (data obrigatória).

## Decisão
1. **Escopo:** `GET /internal/v1/senado/processos/` e a página `/senado/processos/`, no molde da lista da Câmara (ADR 0040) e da lista de votações (ADR 0032).
2. **A tela diz o que a NOSSA carga tem:** "Só os processos citados em votações do Senado que este site coletou; não é a lista de todos os processos do Senado." E a ordem: "Ordenados pela data de apresentação, não pela data da votação."
3. **Filtros (escolha do dono): `tipo` e `ano`, sem número.** Combinados por E. Valor fora do padrão é 400 e nada é consultado; parâmetro presente e vazio também é 400 na API; a página trata vazio como "sem filtro", tira só espaço, tabulação e quebra de linha das pontas (NBSP continua inválido) e não consulta a API com filtro inválido. Um parâmetro `numero` não é filtro: a API e a página o ignoram.
4. **`tipo` é a sigla no começo da identificação:** `identification__istartswith=f"{sigla} "`, sem diferença de caixa, com o espaço para `PL` não casar `PLC 7/2024`. Padrão da sigla: ASCII, começa por letra, depois letras, dígitos, **ponto** e hífen, até 10. O ponto é necessário: `R.S` (Recurso, SF) e `R.C` existem entre as 27 siglas medidas em `?ano=2026`. O Django escapa os curingas do LIKE de qualquer forma. **Medido** (`fontes/senado-processo-ids.md`, 3.467 itens de `?ano=2026`): 2.047 são `SIGLA N/AAAA`, 1.413 são `REQ N/AAAA - <ente>` e 7 `PL N/AAAA (Substitutivo-CD)`; todos começam pela sigla e um espaço. **Limite:** 40 processos em tramitação não seguem "SIGLA número/ano" (o registro cita só `MPV 2167-53/2001`, que começa por sigla e espaço; os outros 39 não foram vistos); **os 28.355 e o banco carregado não foram medidos**. Um processo sem sigla e espaço no começo não aparece no filtro de `tipo` (mas aparece sem filtro).
5. **`ano` é o da data de apresentação** (`presented_on__year`, coluna de data exata), não o ano escrito na identificação. Os dois podem divergir (o teste fixa um "PEC 9/2023" apresentado em 2024); a tela rotula "Ano de apresentação" e mostra a data de cada processo. **De 0001 a 9999:** `0000` é 400, porque o Django monta os limites do ano com `date(0, 1, 1)`, que não existe, e daria 500 (na Câmara o `year` é inteiro e `0000` é inofensivo). O 500 vem da leitura do Django, não de uma execução; o teste fixa só o 400 de `0000`.
6. **Ordem determinística:** data de apresentação e código do processo, do maior para o menor (`presented_on` é obrigatório, sem `nulls_last`).
7. **Item sem `ementa`** (ADR 0038, decisão 2): `codigo`, `identificacao`, `tipo` (o `tipoDocumento` por extenso) e `data_de_apresentacao`; a tela mostra os quatro (a data como "apresentado em dd/mm/aaaa"). A ementa pode citar pessoas e continua fora até lápide e varredura de dados pessoais. A lista também não mostra a situação do processo nem o total de resultados (a API só devolve `total_paginas`).
8. **50 por página** (`PROCESSES_PER_PAGE`), mesma regra de página das outras listas (`?pagina=` de 1 a 9999 canônico, senão 400). A atribuição é a da coleta mais recente **dos processos da página** (filtrados). Duas consultas, com ou sem filtro, fixadas por teste.
9. **Sem índice novo.** A tabela é pequena (71 linhas na 1ª coleta, e só cresce com as votações coletadas); **não medi o tempo**.
10. **Menu:** o layout ganha o link "Processos do Senado". Dois testes antigos de `votacoes-senado` que recusavam qualquer `/senado/processos/` na página passam a recusar só `/senado/processos/<código>`.
11. **Código do item no front** só entra como `href` se for inteiro de 1 a 999.999.999 (o padrão da rota do detalhe, ADR 0038, decisão 4).

## Alternativas
- **Os mesmos três filtros da Câmara, lidos do texto da identificação (`SIGLA N/ANO`):** descartada pelo dono; a regra inteira dependeria do formato do texto, que a medição de `?ano=2026` cobre (3.467 itens) e os 28.355 e o banco carregado não.
- **Só o ano de apresentação:** descartada pelo dono em favor de sigla e ano.
- **`tipo` por `tipoDocumento`:** descartada; é o nome por extenso, que ninguém digita, e não é a sigla que as pessoas conhecem.
- **Uma função genérica para as listas da Câmara e do Senado:** descartada; são dois usos e os filtros diferem (`iexact` na coluna contra `istartswith` no texto, `year` contra `presented_on__year`). Só o `_bad_request` e o `PROCESSES_PER_PAGE` no mesmo molde são reaproveitados: os padrões de `tipo` e de `ano` do Senado são próprios (a sigla aceita ponto, e o ano exclui `0000`).
- **Ementa na lista:** descartada (decisão 7).

## Consequências
- Quem procura um processo que nenhuma votação coletada citou não o acha aqui, e a tela diz isso.
- Filtrar por texto torna o formato da identificação um contrato: se o Senado mudar o formato, o filtro de `tipo` deixa de casar sem erro. Os testes usam as formas medidas em `?ano=2026`.
- A atribuição mostra um só conjunto (`processos`).
- Um processo cuja votação foi coletada mas cujo `senado/processos` ainda não rodou não aparece (a ordem é do agendador, ADR 0036, decisão 2).
- **Não verificado:** o formato da `identificacao` nos 28.355 processos e no banco carregado (uma consulta de uma linha, do dono; a medição existente cobre `?ano=2026` e só **conta** os 40 de `tramitando`, dos quais só `MPV 2167-53/2001` foi visto; também não foram conferidas as 184 siglas do cadastro `/processo/siglas` contra o limite de 10 caracteres e o conjunto `[A-Za-z0-9.-]`, e uma sigla antiga com `_` ou `/` daria 400 no filtro); o tempo da consulta com dado real (medido só com carga sintética de 28.355 linhas na Sessão 193: até 36 ms, sem alterar a view; ver P-27 (3)); a lista com dado real num navegador (a coleta em produção segue desabilitada, P-24); a resposta real da API contra o validador do front (o ponta a ponta não cobre a rota nova).
