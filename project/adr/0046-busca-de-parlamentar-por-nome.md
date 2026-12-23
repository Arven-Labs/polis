# 0046: Busca de parlamentar em exercício pelo nome (API interna): em Python, por começo de palavra, sem corte

**Data:** 2026-12-22

**Estado:** plano aprovado pelo dono em 2026-12-22 (Sessão 279, a API; Sessão 280, a tela, no fim deste arquivo). Nada é público (P-16).

## Contexto
As listas (ADRs 0044 e 0045) filtram por UF e partido, mas não há como achar um parlamentar pelo nome (P-30).

## Decisão
1. `GET /internal/v1/busca/parlamentares/?q=`: duas listas, `deputados` e `senadores`, com os itens das listas, e a atribuição de cada casa (a da coleta mais recente dos achados; `null` se a casa vem vazia).
2. **Só em exercício** (escolha do dono), como nas listas.
3. **Cada palavra da consulta é começo de alguma palavra do nome**, sem acento e sem caixa; sem tolerância a erro de digitação (escolha do dono). "ana" acha "Anastácia", não "Mariana".
4. **Sem corte** (escolha do dono): devolve todos os que casam. Com ordem alfabética, um corte esconderia o nome procurado.
5. **Apóstrofo** (`'`, U+2019, U+2018, U+02BC): o nome vale dos dois jeitos, então `davila`, `d'avila` e `avila` acham "D'Ávila" (escolha do dono).
6. `q` ausente ou repetido, ou com menos de 2 letras ou dígitos: 200 vazio, sem consultar o banco (como o ADR 0042). `q` é cortado em 100 caracteres **antes** de normalizar. Sem teto de palavras. Outros parâmetros são ignorados.
7. **Comparação em Python**, sobre os em exercício (hoje 594): duas consultas, nenhum texto do usuário no SQL, sem migração.

## Alternativas e desvios
- **Substitui** o "com a função de busca de `elections`" do ADR 0044: aquela regra é o par do índice de pessoas (ADR 0016), e mudá-la por causa de um nome de parlamentar dessincronizaria o índice.
- **Desvia do ADR 0012** (busca no PostgreSQL): são centenas de linhas, sem índice que compense.
- Descartados: SQL com `f_busca_normaliza`; `?nome=` nas duas listas (duas chamadas, e o 0044 a descartou); módulo de tokenização compartilhado.

## Nomes reais (medido em 2026-12-22)
`GET /api/v2/deputados?itens=1000` (513) e `/dadosabertos/senador/lista/atual` (81), só contagem de caracteres depois de tirar os acentos, fora de letra, dígito e espaço: ponto (18), hífen (1) e **nenhum apóstrofo** nem `ø`, `ß` ou `Ł`. Maior nome: 35 caracteres, 6 palavras. A regra do apóstrofo não muda nada hoje. A medição não foi versionada.

## Limites
- Ponto e hífen separam palavras: "jr" não acha "J.R. Silva"; "analu" não acha "Ana-Luiza".
- "d'avila" não acha um "Davila" sem apóstrofo. Grafias como `´`, crase ou o apóstrofo de largura total não juntam.
- `ø`, `Ł` e caracteres invisíveis partem a palavra; `ß` vira `ss`.
- Palavras repetidas não exigem palavras distintas: `a a` acha todo nome com uma palavra começada por "a".
- A resposta não distingue "consulta curta demais" de "ninguém achado".
- Sem limite de taxa e sem corte: aceitável só enquanto a rota é interna (P-30).
- **Não verificado:** o tempo da rota sozinha (a página inteira foi medida na Sessão 283); a busca contra dado real (a coleta de produção está desabilitada, P-24).

## Atualização (Sessão 283): a página medida sob concorrência

Job `pagina` do workflow `Carga da busca`, dado sintético, runner de 4 vCPU que divide gerador, front, API (gunicorn, 2 workers) e banco; sem Caddy nem TLS; sem o atalho por identificação. Carga aberta, 3 repetições de 60 s. p95 em ms, da menor à maior repetição; "5 s" é o prazo do front, com a página em 500.

A tabela junta cinco runs com o que é medido igual (entre os commits mudaram a impressão do gerador, a trava do semeador, o `if` do passo de logs e texto): 51212142571 (`73d079c`), 51217214908 (`6e9ed29`), 51217242137 (`b66997d`), 51217662343 (`e5dda4c`) e 51225295339 (`86e6de2`). **Os números variam muito entre runs.** A causa não foi medida; a hipótese é o hardware do runner (todos imprimem `nproc: 4` e a mesma imagem). O run 51210847797 fica fora: o método era outro. Todo push no PR roda o job de novo; os runs posteriores a esses cinco não entram aqui.

| 300 mil pessoas | runs 51212142571 e 51225295339 | os outros três runs |
|---|---|---|
| A: 10/s, seção vazia | 69 a 75 | 44 a 64 |
| B: 10/s, 594 parlamentares | 73 a 78 | 47 a 68 |
| C: 20/s, 594 | 86 a 97 | 46 a 72 |
| C: 30/s, 594 | 68 a 80% de falha | sem falha, p95 de 52 a 559 |
| D controle: 10/s, só consultas de 2 letras, seção vazia | 195 a 228 | 82 a 147 |
| D: 10/s, só consultas de 2 letras, 594 | 332 a 966 | 86 a 170 |

| 3 milhões | os outros quatro runs | run 51217214908 (mais lento) |
|---|---|---|
| A: 10/s, seção vazia | 415 a 510 | 35 a 46% de falha |
| B: 10/s, 594 parlamentares | 451 a 575 | 83 a 94% de falha |
| C: 20/s e 30/s, 594 | 5 s, 100% de falha | 5 s, 100% de falha |
| D controle e D: 10/s, só consultas de 2 letras | 5 s, 100% de falha | 5 s, 100% de falha |

O que se repetiu nos cinco runs:
- **A 3 milhões, 20/s derrubam a página** (100% de falha), medido só com os 594: não houve 20/s sem parlamentares.
- **A 3 milhões, 10/s de consultas de 2 letras derrubam a página mesmo sem parlamentar nenhum listado** (o controle de D cai igual). A página em 500 mostra que a chamada que estourou o prazo foi a de pessoas. A consulta SQL isolada não foi medida.
- A 300 mil e 10/s (A, B, D controle e D) e a 20/s, nenhuma rodada falhou.

O que depende do run:
- **10/s de consultas comuns a 3 milhões:** sem falha em quatro runs; no mais lento, falha com a seção vazia e mais ainda com os 594. Não há folga a 10/s.
- **O custo da seção (B contra A, por repetição):** a mediana sobe de 4 a 12 ms a 300 mil (16 a 35%) e de 15 a 53 ms a 3 milhões, nos runs sem falha. **Perto da saturação o custo não é pequeno:** no run lento a falha passa de 35 a 46% para 83 a 94%. Na classe `prefixo`, que chama a rota, o p95 muda de -4 a 28 ms a 300 mil e sobe de 20 a 153 ms a 3 milhões.
- **30/s a 300 mil:** falhou em dois runs (com 1 a 8 páginas degradadas por rodada); nos outros três não houve falha.
- **Consultas curtas na seção a 300 mil (D contra o controle):** de 1,7 a 4 vezes o p95 em dois runs; de 1,01 a 1,16 nos outros três.
- **Uma página `?q=ma`, sozinha** (pelos horários das premissas no log): 668 a 787 ms a 3 milhões em quatro runs e 1,1 a 1,2 s no lento; 96 a 193 ms a 300 mil. Com 2 workers, isso não sustenta 10/s dessas consultas a 3 milhões.

Passar aqui não aprova o ADR 0010: o volume é menor que o alvo e o ambiente não é o de produção. O limite de taxa segue por decidir (P-30).

## Atualização (Sessão 280): a tela

Decisões do dono em 2026-12-22:
- A seção fica **dentro de `/busca/`**, entre o atalho por identificação (ADR 0042) e as pessoas. Sem tela nem link novo no menu (o 7º link já quebrou o topo no tema claro).
- Com **UF ou partido válidos** a seção some e a rota não é chamada: ela não filtra por eles.
- Rótulo do campo: `Nome ou identificação (ex.: PL 1234/2024)`.
- Com a seção na tela, a lista de pessoas conta **candidaturas** ("3 candidaturas", "Nenhuma candidatura encontrada com esse nome."). Com filtro e sem ninguém, também "candidatura": "pessoa" negaria um parlamentar que o filtro escondeu.
- A busca de pessoas corta em 20 sem avisar; com exatamente 20 o título diz `(a lista mostra no máximo 20)`.
- Falha da rota vira nota e o resto da página responde, como no atalho.
- "Antes de publicar, medir o tempo e decidir limite de taxa" vale para **abrir ao público**, não para esta tela.

**Limites da tela:**
- ~~Com filtro, a seção some **sem aviso**.~~ **Sessão 282 (decisão do dono):** com busca e UF ou partido válidos, uma nota no lugar da seção diz "Os parlamentares em exercício só aparecem na busca sem UF e partido." A frase não afirma que há algum: a rota não é chamada. Em tela larga a nota vai para a margem, como as outras (`globals.css`); não vista num navegador.
- Sem nome e com filtro, "UF e partido só refinam a busca" continua sem dizer que os parlamentares saem.
- Uma rota **lenta** (não só em erro) atrasa toda busca sem filtro em até 5 s. A produção tem 2 workers síncronos (`Dockerfile.prod`), e a fila pode estourar o prazo da busca de pessoas, que derruba a página (inferência). ~~Antes de abrir ao público, medir a **página `/busca/` com concorrência**, não só a rota.~~ **Medida na Sessão 283** (acima), com a rota saudável; a rota **lenta** em si não foi forçada.
- Com a rota em falha e sem pessoas, "Nenhuma pessoa encontrada" continua abaixo da nota de falha.
- A tela não foi vista num navegador; o `ponta-a-ponta` confere o HTML com dado sintético.

## Atualização (Sessão 284): a SQL da consulta curta

Job `carga` do workflow `Carga da busca` (run 51425579179, commit `3c22fca`), Postgres 18 em
serviço do runner de 4 vCPU, dados sintéticos do `semear.py`. `EXPLAIN` roda duas vezes e a
tabela traz o plano da segunda (cache quente); `buscar()` também roda duas vezes e o tempo
impresso é o da segunda. Só para decidir se a reserva por trigramas seria chamada, o script roda
mais uma vez o caminho por tokens (como `search.buscar`); nas consultas curtas, a reserva só é
explicada quando é esse o caso. `buscar()` mede o caminho Python + Django + SQL;
`EXPLAIN (ANALYZE, BUFFERS)` mede só a SQL do caminho por tokens. O run medido rodou `VACUUM
(ANALYZE)` no banco inteiro e ainda explicava a reserva nas três amostras sem o gate; o commit
`f02014c` passou a limitar o `VACUUM` a `elections_person, elections_candidacy` e a aplicar o gate
também às amostras (o caminho das consultas curtas não mudou). As quatro consultas retornaram 20
resultados e **nenhuma chamou a reserva por trigramas** (`20 exatos >= 5`, o
`MINIMO_DE_RESULTADOS`).

| curta | pessoas | linhas do GIN | `buscar()` ms | EXPLAIN ms | plano ms | ordenação | buffers (hit/read) | temp (read/written) |
|---|---|---|---|---|---|---|---|---|
| `ma` | 300 mil | 36.114 | 86,6 | 84,3 | 0,27 | quicksort, 1.919 kB | 4.661 / 0 | — |
| `an` | 300 mil | 16.127 | 46,8 | 43,0 | 0,27 | quicksort, 725 kB | 4.578 / 0 | — |
| `si` | 300 mil | 13.270 | 38,2 | 37,9 | 0,29 | quicksort, 640 kB | 4.510 / 0 | — |
| `ro` | 300 mil | 20.748 | 52,8 | 52,5 | 0,26 | quicksort, 1.064 kB | 4.623 / 0 | — |
| `ma` | 3 milhões | 362.742 | 1.213,4 | 1.249,4 | 0,30 | external merge (6,6; 6,5 e 9,3 MB) | 387 / 41.986 | 1.424 / 2.805 |
| `an` | 3 milhões | 161.939 | 633,2 | 623,1 | 0,32 | external merge (3,1; 4,0 e 2,9 MB) | 397 / 41.122 | 947 / 1.253 |
| `si` | 3 milhões | 131.148 | 532,9 | 528,8 | 0,30 | líder external merge 2,9 MB; workers quicksort 3,8 e 4,0 MB | 387 / 40.290 | 258 / 359 |
| `ro` | 3 milhões | 207.351 | 759,2 | 787,5 | 0,31 | external merge (3,9; 3,7 e 5,2 MB) | 384 / 41.702 | 1.242 / 1.608 |

"ordenação" traz o `Sort Method` do nó líder e, quando houver, os dois workers depois dele; as
linhas de 300 mil trazem só o do líder.

- **O planejador não é o custo** (0,26 a 0,32 ms). A busca no índice GIN é barata: 2,9 a 4,6 ms a
  300 mil e 31,6 a 56,5 ms a 3 milhões (a 3 milhões, 51 a 144 blocos lidos).
- **O custo é a varredura e a ordenação de todas as linhas que casam o prefixo:** o `Bitmap Heap
  Scan` paralelo devolve 131.148 a 362.742 linhas a 3 milhões (13.270 a 36.114 a 300 mil), e o
  `LIMIT 20` não permite parar antes: o `ORDER BY` (no `Sort Key` do plano: primeiro critério
  `btrim(regexp_replace(f_busca_normaliza(p.public_name), ' +', ' ', 'g')) = 'ma'` DESC; depois
  `length(p.public_name)` e `p.id`) ordena todas elas. A 3 milhões isso lê 40.290 a 41.986 blocos
  (`shared read`, ~330 MB), a maior parte no heap de `elections_person` (só no `ma`, o `Heap
  Blocks: exact` dos três processos soma ~41,8 mil), e derrama a ordenação em disco (2,9 a 9,3 MB
  por nó); a 300 mil tudo cabe na memória do banco (4.510 a 4.661 blocos, todos `shared hit`, e
  quicksort de 0,6 a 1,9 MB).
- **O tempo de `buscar()` acompanha o da SQL:** a diferença entre as duas medições é de 0,3 a
  3,8 ms a 300 mil e de ~4 a 36 ms a 3 milhões (com sinal invertido em `ma` e `ro`, pela variação
  do run); o Python/Django não é o custo. Os 668 ms a 1,2 s da página `?q=ma` sozinha em outros
  runs (Atualização da Sessão 283, acima) são consistentes com isso, mas a página não foi
  decomposta neste run: o que está medido aqui é que `buscar('ma')` sozinho já leva ~1,2 s a 3
  milhões.
- **Limites:** execução sequencial (não sob carga; a página sob concorrência está na Sessão 283),
  um run, runner de 4 vCPU, dados sintéticos, `EXPLAIN (ANALYZE)` da segunda chamada. `VACUUM
  (ANALYZE)` só rodou antes (como no job `pagina`); o efeito dele isolado não foi medido. A rota
  HTTP sozinha (gunicorn/JSON) e as consultas curtas com filtro não foram medidas.
- **O que fazer com a consulta curta** (mínimo de letras, teto ou outra ordenação, índice) **é
  decisão do dono**; o P-30 segue aberto.

## Atualização (Sessão 285): alternativas para a consulta curta

Job `carga` do workflow `Carga da busca` (run 51444167559, commit `31e558c`), Postgres 18 do
runner, dados sintéticos, `VACUUM (ANALYZE) elections_person, elections_candidacy` antes de medir,
2ª chamada (cache quente), `EXPLAIN (ANALYZE, BUFFERS)` e `buscar()` como na Sessão 284. É um
run mais rápido que o da Sessão 284 a 3 milhões (as mesmas 2 letras deram 339,0 a 776,5 ms no
`EXPLAIN` aqui — 356,5 a 779,5 ms em `buscar()` —, contra 528,8 a 1.249,4 ms no `EXPLAIN` lá):
as comparações valem dentro deste run. As consultas curtas e os
prefixos de 3 e 4 letras retornaram 20 resultados e nenhuma chamou a reserva por trigramas
(`20 exatos >= 5`); das três amostras, só `erro` a 3 milhões chamou a reserva (como na Sessão
284).

**Prefixos de 3 e 4 letras (consulta atual, ordem preservada; planejador de 0,24 a 0,30 ms):**

| consulta | letras | 300 mil: GIN / `buscar()` ms / EXPLAIN ms / ordenação | 3 milhões: GIN / `buscar()` ms / EXPLAIN ms / buffers (hit/read) / ordenação |
|---|---|---|---|
| `ma` | 2 | 36.114 / 87,5 / 87,7 / quicksort 1.084 kB | 362.742 / 779,5 / 776,5 / 401/41.992 / external merge 6,8 MB |
| `an` | 2 | 16.127 / 50,2 / 45,3 / quicksort 529 kB | 161.939 / 391,3 / 392,2 / 420/41.119 / external merge 3,1 MB |
| `si` | 2 | 13.270 / 39,3 / 39,2 / quicksort 470 kB | 131.148 / 356,5 / 339,0 / 403/40.294 / quicksort 4,0 MB |
| `ro` | 2 | 20.748 / 55,1 / 54,5 / quicksort 607 kB | 207.351 / 479,1 / 484,4 / 407/41.699 / external merge 3,9 MB |
| `mar` | 3 | 28.344 / 70,3 / 68,7 / quicksort 1.286 kB | 283.210 / 629,0 / 640,7 / 407/41.899 / external merge 5,5 MB |
| `sil` | 3 | 4.245 / 18,8 / 17,5 / quicksort 277 kB | 41.880 / 149,3 / 155,7 / 410/26.603 / quicksort 1,9 MB |
| `ant` | 3 | 8.411 / 28,5 / 27,8 / quicksort 498 kB | 84.196 / 251,7 / 236,4 / 424/36.415 / quicksort 2,7 MB |
| `rod` | 3 | 8.349 / 28,4 / 27,3 / quicksort 505 kB | 83.644 / 237,8 / 236,2 / 405/36.329 / quicksort 2,8 MB |
| `mari` | 4 | 8.600 / 28,3 / 27,5 / quicksort 501 kB | 84.907 / 236,2 / 236,4 / 404/36.689 / quicksort 2,7 MB |
| `silv` | 4 | 3.754 / 17,5 / 16,3 / quicksort 261 kB | 37.405 / 133,5 / 133,9 / 415/24.865 / quicksort 1,3 MB |
| `anto` | 4 | 8.411 / 28,0 / 27,5 / quicksort 496 kB | 84.196 / 235,8 / 242,1 / 424/36.415 / quicksort 2,8 MB |
| `rodr` | 4 | 7.952 / 27,0 / 26,4 / quicksort 493 kB | 79.150 / 226,2 / 234,3 / 417/35.681 / quicksort 2,6 MB |

"ordenação" traz o `Sort Method` do nó líder. A 3 milhões, em `ma`, `an` e `ro` os dois workers
também fazem `external merge`; em `si` o líder e o worker 0 fazem `quicksort` (4,0 e 3,9 MB) e o
worker 1 faz `external merge` (2,8 MB; `temp read=250 written=352`). A 300 mil todos ordenam em
memória.

**Variantes só de medição das curtas (mudam o resultado; não foram para o produto):**

| variante | 300 mil: EXPLAIN ms / buffers | 3 milhões: EXPLAIN ms / buffers |
|---|---|---|
| `ma` sem `ORDER BY` (20 arbitrários) | 0,094 / hit 124 | 0,098 / hit 124 |
| `an` sem `ORDER BY` | 0,136 / hit 128 | 0,113 / hit 125 |
| `si` sem `ORDER BY` | 0,114 / hit 127 | 0,169 / hit 132 |
| `ro` sem `ORDER BY` | 0,101 / hit 125 | 0,124 / hit 124 |
| `ma` corte de 5.000 antes de ordenar | 23,7 / hit 716 | 22,6 / hit 87, read 710 |
| `an` corte de 5.000 | 22,5 / hit 1.399 | 47,3 / hit 1.442 |
| `si` corte de 5.000 | 22,6 / hit 1.644 | 46,5 / hit 1.698 |
| `ro` corte de 5.000 | 22,8 / hit 1.134 | 26,0 / hit 98, read 1.104 |

- **Aumentar o mínimo para 3 ou 4 letras reduz, mas não resolve.** A 3 milhões, em `buscar()`, 3
  letras ainda custam 149,3 ms (`sil`) a 629,0 ms (`mar`, 283.210 linhas, só ~19% mais rápido
  que `ma`; 155,7 a 640,7 ms no `EXPLAIN`); 4 letras custam 133,5 a 236,2 ms (133,9 a 242,1 ms no
  `EXPLAIN`). Os de 3 letras leem 26,6 a 41,9 mil blocos e ordenam 41,9 a 283,2 mil linhas; os de
  4 letras, 25 a 37 mil blocos e 37 a 85 mil linhas: o custo continua sendo a leitura do heap e a
  ordenação de dezenas de milhares de linhas. A 300 mil, 3 e 4 letras ficam em `buscar()` de 17,5
  a 70,3 ms (2 letras, 39,3 a 87,5 ms; `EXPLAIN` de 16,3 a 68,7 ms).
- **Sem o `ORDER BY`, o custo some** (0,09 a 0,17 ms nos dois volumes): o planejador escolhe
  `Seq Scan` e o `LIMIT 20` para depois de achar 20 linhas que casam (ex.: em `ma`, 154 linhas
  lidas). **Muda o resultado:** os 20 vêm na ordem física, sem "nome exato primeiro" nem "mais
  curto primeiro", e o ganho depende de o prefixo casar muitas linhas; um prefixo de 2 letras raro
  não foi medido e pode obrigar a seq scan da tabela inteira (ou cair na reserva de trigramas).
- **Cortar 5.000 candidatos antes de ordenar** fica em 22,6 a 47,3 ms a 3 milhões (22,5 a 23,7 ms
  a 300 mil). Do total, ~17 a 25 ms são a avaliação da chave de ordenação nas 5.000 linhas (em
  `ro`, 24,8 ms de 26,0 ms; a 300 mil, ~18 a 19 ms); a varredura varia (seq scan ou GIN conforme a
  consulta). O `ORDER BY` final para 20 usa `top-N heapsort` de 27 a 28 kB e o join lateral só
  roda 20 vezes. **Muda o resultado:** é uma amostra arbitrária de 5.000 entre 131 mil e 363 mil,
  então pode perder nomes curtos e o nome exato; a qualidade não foi medida.
- **Limites:** só consultas sem filtro (com UF ou partido o custo e a reserva são outros),
  execução sequencial, dado sintético, um run de runner variável, plano da 2ª chamada. As
  variantes não foram testadas com consultas raras de 2 letras nem quanto ao resultado que
  devolvem. A decisão segue com o dono; o P-30 continua aberto.

  Uma variante anterior do corte (commit `d919c24`, run 51442700043) fazia o join lateral nas
  5.000 linhas e dava 40 a 61 ms a 3 milhões; o commit `31e558c` passou a ordenar as 5.000 antes
  do join, como na consulta real, e é o que a tabela acima mostra.

## Atualização (Sessão 286): decisão do dono sobre a consulta curta

Em 2026-12-23 o dono escolheu **aceitar o limite e adiar**: a consulta curta da busca de pessoas
(`/internal/v1/busca/`, `apps/elections/search.py`) segue como está — mínimo de 2 letras úteis,
`ORDER BY` com `LIMIT 20` e reserva por trigramas —, sem mudança de código. A decisão volta no
teste de carga antes de abrir ao público (ADR 0010), junto com o limite de taxa (P-30). As
opções medidas nas Sessões 284 e 285 não foram adotadas agora: mínimo de 3 ou 4 letras (a 3
milhões, 3 letras ainda custam 149,3–629,0 ms; 4 letras quebram nomes de 3 letras), corte de
5.000 antes de ordenar (22,6–47,3 ms, amostra arbitrária que pode perder o nome exato e o mais
curto) e sem `ORDER BY` (0,098–0,169 ms, resultado arbitrário e caso raro não medido).

## Atualização (Sessão 287): decisão do dono sobre o limite de taxa

Em 2026-12-23 o dono escolheu **adiar para o teste de carga** o limite de taxa da `/busca/`
(P-30): nada em código agora; mecanismo e número saem do teste de carga antes de abrir ao
público (ADR 0010), junto do ADR de abertura (domínio/HSTS), como já tinha ficado a consulta
curta (Sessão 286). Opções apresentadas e não adotadas agora: limite por IP no front (Next.js;
um processo Node só, `web/Dockerfile:21`, estado em memória, número não medido) e limite na
borda no Caddy com imagem própria (`mholt/caddy-ratelimit`; a `caddy:2.10.2-alpine` padrão não
traz `rate_limit` — módulo de terceiros que exige `xcaddy` —, e seria dependência nova +
mudança em Compose/CI). A produção segue fechada em `127.0.0.1:8443`
(`compose.prod.yaml:194`) e `/internal/*` é 404 no Caddy (`Caddyfile:17-19`). Nenhuma opção por
IP cobre tráfego distribuído nem a falta de folga medida a 3 milhões (Sessão 283); isso fica
para o teste de carga. A tela sob 429 não é tratada hoje: só o atalho e os parlamentares
capturam `ErroDaApi` (`web/app/busca/page.js:241-246`).
