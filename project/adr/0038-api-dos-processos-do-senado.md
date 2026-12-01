# 0038: API interna dos processos do Senado: uma rota por processo, 404 só para processo conhecido

**Data:** 2026-11-29

**Estado:** aceito pelo dono em 2026-11-29 (PR #521, mesclado). As decisões 1 a 3 são do dono; o resto era proposta minha, no molde do ADR 0035. Implementado no PR #522 (Sessão 135m).

## Contexto
Os ADRs 0036 (processos) e 0037 (informes) puseram "API interna e página" fora da fatia. Hoje o banco de desenvolvimento do dono tem dado real (Sessão 124: 71 processos; Sessão 134: 1.441 informes de 71 processos), um admin de leitura (Sessões 125 e 133) e nada que o front possa ler. A Câmara já tem o caminho completo (ADR 0035). Os informes não têm chave para o processo: a ligação é por `process_id`, na leitura (ADR 0037, decisão 7). Nada é público enquanto o P-16 estiver aberto.

## Decisão
1. **Escopo (dono):** só a API. A página e o link a partir da votação ficam para uma fatia seguinte.
2. **A ementa sai (dono)**, como no admin. Ela pode citar pessoas (ADR 0036) e a tabela nunca apaga; a rota é interna (ADR 0015, decisão 2) e não é a API pública do ADR 0013. **Antes de qualquer exibição pública:** lápide ou retirada manual, e varredura de CPF, e-mail e telefone (ADR 0036, "Consequências").
3. **`urlDocumento` só com host `legis.senado.gov.br` (dono):** fora disso a chave sai `null`. Compara-se o `hostname` já separado (`urlsplit`), com esquema `https`; `endswith` ou `in` na string aceitaria `legis.senado.gov.br.evil.com`. Medido: nos 71 processos coletados todos os hosts são esse (ADR 0036). Um host novo vira decisão do dono.
4. **Rota:** `GET /internal/v1/senado/processos/<id>/`, com `<id>` em ASCII `[1-9][0-9]{0,8}` (o `process_id` é `PositiveIntegerField`; o mesmo padrão do código do senador e da votação, ADR 0030). Acima de `2147483647` é 404 **sem consultar o banco**. Só `GET` (os outros métodos dão 405).
5. **404 só para processo que o polis conhece:** sem linha em `SenateProcess`, a resposta é 404 **mesmo havendo informes** (a rota decide o que existe, como no ADR 0035, decisão 2). Processo conhecido **sem** informe é 200 com `informes: []`.
6. **Resposta:** `{"processo": {codigo, codigo_da_materia, identificacao, tipo, ementa, data_de_apresentacao, situacao, data_da_situacao, ultima_atualizacao_na_fonte, endereco_do_documento}, "informes": [{codigo, data_hora, ente, colegiado, situacao}], "atribuicao_do_processo", "atribuicao_dos_informes"}`. Texto vazio sai `null` (`situacao`, `ementa`, `colegiado`, `situacao` do informe e a URL recusada). Nada de id interno nem da execução; **nunca `descricao`** (ADR 0037, decisão 2).
7. **Datas:** `data_hora` e `ultima_atualizacao_na_fonte` em ISO 8601 **com `-03:00`**, convertidas para `America/Sao_Paulo`. A fonte não declara o fuso: o `-03:00` é palpite (ADR 0034 e 0037), e informes vão até 2009, com horário de verão até 2019 (hora repetida e hora inexistente nunca verificadas). `data_de_apresentacao` e `data_da_situacao` são datas (`aaaa-mm-dd`).
8. **Ordem dos informes, em Python:** `data_hora` crescente, depois `codigo`. O banco ordenaria pela collation, que varia (ADR 0032, decisão 2).
9. **Atribuições:** `atribuicao_do_processo` é a da execução que viu o processo por último; `atribuicao_dos_informes` é a da coleta mais recente entre os informes, **nula só quando `informes` é `[]`** (mesma regra do ADR 0035, decisão 6).
10. **Consultas:** 200 com informes, **2** (processo com a execução, e informes com a execução, ambas por `select_related`); 404 por processo desconhecido, 1; 404 por formato do id ou int32, 0. Fixadas por teste.
11. **Sem paginação, condicionada a uma medição:** só entra assim se o máximo de informes por processo for pequeno. **Medido em 2026-11-29 no banco de desenvolvimento do dono: 71 processos, 1.441 informes, máximo 90 (processo 9127383), mediana 14, p99 90** (os três maiores: 90, 70 e 68). Sem paginação; se um dia o máximo passar de algumas centenas, este ADR ganha uma emenda. **Tamanho medido no pior caso (2026-11-29, PC do dono, depois do #522): 12.022 bytes** para o processo 9127383, com 90 informes (a estimativa era cerca de 10 KB).
12. **Fora desta fatia** (**atualização, Sessão 136: a página `/senado/processos/<id>/` e o link a partir da votação com `tem_processo` foram feitos depois, nos PRs #542, #540 e #544; só localhost, nada público, P-16; a regra de tela para `00:00` foi assumida por mim no plano e **confirmada pelo dono ao fim da Sessão 136 (2026-11-29)**: a hora aparece, e a página avisa que o fuso não foi verificado**): página, link a partir da votação (`tem_processo`, no molde do `total_tramitacoes` do ADR 0035, decisão 8), lista de processos, `descricao`, movimentações, situações, regra de tela para `00:00`.

## Alternativas
- **API e página juntas:** descartada pelo dono; mais de 7 etapas e mexe no front.
- **Ementa fora da API:** descartada pelo dono; a página futura perderia o texto que explica o processo.
- **URL como veio, ou sem URL:** descartadas pelo dono; a primeira deixa a página validar o link, a segunda tira um dado já medido e seguro.
- **`processo: null` quando só há informes:** descartada; é mais código na API e na página para um caso que nenhum link alcança (mesmo argumento do ADR 0035).
- **Ordenar no banco:** descartada (collation).
- **Expor `ingestion_run` ou o `id` interno:** descartada; a atribuição já diz de onde veio o dado.

## Consequências
- O contrato público interno ganha uma rota e um formato; mudá-lo depois custa a API e a página. Sem migração; reversível (tirar a rota).
- A ementa e a URL passam a ser lidas pelo front: o limite "nada público antes do P-16" continua valendo e vira condição da página.
- O estado do processo só aparece em parte dos informes (63% ficam sem `siglaSituacaoIniciada`, ADR 0037): a página deve dizer isso.
- **Não validado por mim:** o plano das duas consultas com dado real (a medição é de contagem, não de `EXPLAIN`); a rota lida por um cliente real (só `curl`, no PC do dono, em 2026-11-29: 200, 404 e 404).

## Adendo (2026-12-01): votações do processo

As decisões acima ficam como foram escritas (era o contrato de 2026-11-29). O que mudou depois, com o PR que mudou. Onde houver conflito com as decisões 6, 9, 10 e 11, vale este adendo.

- **Decisão 6, resposta (#574):** ganhou `"votacoes": [{codigo, data, identificacao, resultado, secreta}]` e `"atribuicao_das_votacoes"`. `codigo` é o código da votação na sessão (`session_voting_code`), `data` é `aaaa-mm-dd`, `resultado` e `secreta` vêm da fonte. **Sem `ementa` da votação e sem votos.** Ordem: `-voted_on`, depois `-session_voting_code` (a mais recente primeiro; ao contrário dos informes, que vão do mais antigo ao mais novo). Sem votação, `votacoes: []`. O topo da resposta da decisão 6 passa de 4 para 6 chaves (`processo`, `informes`, `votacoes` e as três atribuições).
- **Decisão 9, atribuições:** `atribuicao_das_votacoes` é a da coleta mais recente entre as votações listadas, **nula só quando `votacoes` é `[]`** (mesma regra dos informes).
- **Decisão 10, consultas:** o 200 passa a custar **3** (processo, informes e votações, cada uma com a execução por `select_related`); o 404 não mudou. Fixado por teste.
- **Decisão 11, sem teto de votações, medido:** a junção é por `process_id`, sem chave estrangeira (ADR 0029, decisão 5), e `SenateVoting.process_id` não tem índice. **Medido em 2026-12-01 no banco de desenvolvimento do PC do dono (Sessão 143): 90 votações, todas com processo, 71 processos, máximo 6 por processo (processo 9127383), depois 4, 3 e 3.** Sem teto e sem paginação. Se a coleta crescer ordens de grandeza, repetir a medição e emendar este ADR; o índice é migração (AGENTS.md §4) e só entra com dor medida. A cota de "no máximo 20" de 2026-11-28 era limite aritmético, e o medido é 6.
- **Decisão 12, página:** a tabela "Votações" de `/senado/processos/<id>/` (#582) tem as colunas Data, Votação (link para `/senado/votacoes/<codigo>/`), Código (#591), Resultado (curto, sem a nota de que o polis o infere pelo placar, que fica só no detalhe da votação) e Secreta; a seção some sem votações. Código fora de `[1-9][0-9]{0,8}` sai sem link, porque a rota daria 404 (a coleta aceita até int32). O validador do front (`web/lib/api.js`) exige `votacoes`, e as 3 datas do processo (apresentação, situação e a da votação) são recusadas se não existirem no calendário (#594).
- **Alternativas descartadas:** teto ou paginação de votações (a medição acima não pede); o código no texto do link, no lugar de coluna própria (descartada pelo dono: mexe no texto da fonte e duplica o que a fonte já trouxer).
- **Consequência de deploy:** a **API (#574) tem de subir antes do web (#582)**; um rollback só da API faz `/senado/processos/<id>/` dar 500, porque o validador exige `votacoes`. **Não verificado:** a ordem em que cada um foi para o ar.
- **Não validado por mim:** o `EXPLAIN` do filtro por `process_id` sem índice (a medição é de contagem; o scan é em ~90 linhas); a nota do resultado inferido (A→Aprovada, R→Rejeitada) na tabela do processo, que é decisão do dono e nenhum teste fixa a ausência; nada visto no navegador (só localhost, P-16).
