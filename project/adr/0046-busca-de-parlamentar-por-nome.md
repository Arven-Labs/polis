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

Job `pagina` do workflow `Carga da busca`, run 51212142571 (commit `73d079c`), dado sintético, runner de 4 vCPU que divide gerador, front, API (gunicorn, 2 workers) e banco; sem Caddy nem TLS; sem o atalho por identificação. Carga aberta, 3 repetições de 60 s. p95 por repetição, em ms; "5 s" é o prazo do front, com a página em 500.

| Cenário | 300 mil pessoas | 3 milhões |
|---|---|---|
| A: 10/s, seção vazia | 75, 74, 72 | 437, 418, 431 |
| B: 10/s, 594 parlamentares | 78, 77, 76 | 451, 460, 509 |
| C: 20/s, 594 | 96, 97, 94 | 5 s, 100% de falha |
| C: 30/s, 594 | 5 s, 75 a 80% de falha | 5 s, 100% de falha |
| D controle: 10/s, só consultas de 2 letras, seção vazia | 221, 208, 228 | 5 s, 100% de falha |
| D: 10/s, só consultas de 2 letras, 594 | 452, 618, 966 | 5 s, 100% de falha |

O que isso mostra, neste runner:
- **A seção custa pouco a 10/s** com as consultas comuns (B contra A): de 3 a 4 ms de p95 a 300 mil e de 15 a 78 ms a 3 milhões.
- **Consulta curta é o que mais pesa na seção a 300 mil** (D contra o controle): o p95 vai a 2 a 4 vezes, sem passar de 1 s.
- **A 3 milhões, 10/s de consultas de 2 letras derrubam a página mesmo sem parlamentar nenhum listado.** Página em 500 é falha da busca de pessoas (as outras duas chamadas são capturadas, `web/app/busca/page.js`), então a causa não é esta rota. O tempo de uma consulta dessas sozinha não foi medido.
- **A capacidade a 3 milhões fica entre 10 e 20 buscas/s** com as consultas comuns.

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
