# Senado: dado pessoal nas ementas de `/processo` (medição, 2026-12-05)

Responde **em parte** ao P-24: o conjunto `senado/processos` guarda a `ementa` (texto de até 5.104 caracteres medido em 2026-11-28, ver [`senado-processo-ids.md`](senado-processo-ids.md)). Antes de qualquer exibição pública, o dono quis saber se as ementas trazem CPF, e-mail ou telefone. A medição de 2026-11-28 nunca varreu dado pessoal na `ementa`; esta varre CPF, e-mail e telefone. O item (g) do P-24 em `project/PENDING.md` (conferido em `origin/main`) registra que **a ementa cita pessoas** (por nome, que esta medição não mede) e que a varredura é só uma das condições antes de qualquer exibição **pública**: **o "0" daqui não libera exibição pública**.

Rótulos como em [`README.md`](README.md): **medido** (com o comando) e **não verificado**. Datas em UTC.

> **O que esta medição NÃO diz.**
> 1. **NOME de pessoa NÃO foi medido por esta medição.** Regex não decide se um trecho é nome. Nada aqui afirma que as ementas não citam pessoas pelo nome. (Medido depois, por leitura de amostra: ver a seção "Nome de pessoa" no fim; **cerca de 12 % das ementas citam pessoa física pelo nome**.)
> 2. **`cpf_*` e `telefone` são PISOS, não totais.** Só contam os formatos que o script reconhece (lista em "O que o script reconhece"). Não cobertos, entre outros: CPF com hífen entre os dois primeiros grupos (`529-982-247-25`) e telefone fixo com DDD sem parênteses e sem `+55` (`11 3333-4444`, que colide com intervalo de anos).
> 3. **`cpf_solto_valido` e `numero11_dv_invalido` carregam falso positivo**: um número qualquer de 11 dígitos passa no dígito verificador por acaso em cerca de 1 de 99 (1%). O esperado de "passou por acaso" é `numero11_dv_invalido / 99`.
> 4. **O campo `autoria` não foi medido**: só `ementa`.

## Como foi medido

- **Run do Actions:** [47562293266](https://github.com/masterlxz/polis/actions/runs/47562293266), workflow `Medir dado pessoal nas ementas do Senado (descartável)`, passo `Mede` de 2026-12-05 19:54:54 a 19:57:26 UTC. Conclusão `success`.
- **SHA do código medido (M):** `d40b4d61ea5d61c15867f8326fa9a41eefaba86a` (o `headSha` do run), em cima de `822b72e`. O script e o workflow **não estão neste PR**: existiram só no commit `d40b4d6` do PR descartável #786 ("NÃO MESCLAR"; **fechado, branch apagada**; a ref `refs/pull/786/head` o preserva, conferido com `git ls-remote`). Para ler o script: `git fetch origin pull/786/head` e depois `git show d40b4d6:scripts/medir_ementas_dados_pessoais.py`.
- **O que o run de fato testou:** o `actions/checkout` fez checkout do **merge `1466fe1`** (`d40b4d6` sobre `cc029da`, a `main` da época), não de `d40b4d6` sozinho (linha `HEAD is now at 1466fe1 Merge d40b4d6... into cc029da...` do log). O resultado não muda, porque o script só existe em M.
- **CI do #786 (verificado):** o job `Tests` (run [47562292974](https://github.com/masterlxz/polis/actions/runs/47562292974)) falhou no passo `Formatação` (`ruff format --check .`), só no arquivo do script (`except (urllib.error.URLError, http.client.HTTPException, OSError):`, que o `ruff` quer sem parênteses); o passo `Testes` ficou `skipped`. Isso **não afeta a medição**: o workflow de medição é outro (o run acima) e o script não está neste PR.
- **Requisições:** 7 `GET` em série a `https://legis.senado.leg.br/dadosabertos/processo?...`, pausa de 3 s antes de cada uma, `User-Agent: polis-coletor (+https://github.com/masterlxz/polis)` e `Accept: application/json`, sem nova tentativa (ADR 0008, decisões 4 e 5). Todas `200`; nenhum `429`, `503` nem `403`. Nenhuma resposta foi gravada em artefato nem em disco.
- **Saída:** o script só imprime `rotulo=inteiro`, por uma única função (`emitir`) que recusa rótulo fora de uma lista fixa e valor que não seja inteiro. Nenhum valor, trecho, id de processo nem corpo de resposta é impresso. **Conferido no log completo** (262 linhas): as 84 linhas do passo `Mede` que não são do runner são todas `rotulo=inteiro`; `grep` por `@` achou só `actions/checkout@v7`; nenhuma sequência com forma de CPF ou de telefone. Se algum dia um log destes vazar valor: `gh run delete <id> -R masterlxz/polis`.

### A união é uma reconstrução PARCIAL das listagens

7 listagens, deduplicadas por `id`: `?ano=2026`, `?ano=2025`, `?tramitando=S`, `?tramitouLegislaturaAtual=S`, `?dataInicioApresentacao=2026-01-01&dataFimApresentacao=2026-12-05`, `?numdias=7` e `?numdias=30`. É a união de [`senado-processo-ids.md`](senado-processo-ids.md) **sem** os 43 ids buscados por `?idProcesso=` (dependem de `/votacao`). A união de 2026-11-28 (28.355) incluía esses 43 ids, que esta união não lista; a comparação limpa é **28.312 × 28.590 (+278)**. A causa da diferença é **hipótese** (o Senado atualiza `/processo` todo dia; não medi).

| Listagem | Itens | Ids novos na união | Bytes |
|---|---|---|---|
| `ano=2026` | 3.576 | 3.576 | 3.227.281 |
| `ano=2025` | 5.005 | 5.005 | 4.188.816 |
| `tramitando=S` | 10.981 | 7.261 | 9.242.223 |
| `tramitouLegislaturaAtual=S` | 27.149 | 12.667 | 23.069.658 |
| `dataInicio/FimApresentacao` (2026) | 4.305 | 0 | 3.862.122 |
| `numdias=7` | 1.634 | 54 | 1.478.767 |
| `numdias=30` | 2.951 | 27 | 2.703.569 |
| **Soma** | **55.601** | **28.590** | |

Conferência: 3.576 + 5.005 + 7.261 + 12.667 + 0 + 54 + 27 = **28.590**; itens lidos 55.601 = 28.590 distintos + 0 sem `id` + 27.011 repetidos.

## Resultado

**Ementas distintas varridas (por `id`): 28.590**, todas com `ementa` presente (0 ausentes) e todas analisadas (`ementas_longas` = **0**: nenhuma passou de 20.000 caracteres, limite acima do qual a ementa não passaria pelas regex). Textos distintos (SHA-256 do texto): 27.369.

Fixtures antes de tocar a rede: **45 de 45 ok** (valores fictícios; o CPF de teste `529.982.247-25` é válido por cálculo e é um valor de exemplo, sem relação com pessoa; negativos como `Lei nº 14.133/2021`, `PL 1234/2026`, `Decreto 10.024, de 2019`, número de processo, datas e intervalos de anos).

### Por classe

| Classe | Ementas com ao menos 1 | Ocorrências | Pessoal? |
|---|---|---|---|
| `cpf_fmt_valido` (`000.000.000-00`, DV válido) | **0** | 0 | sim |
| `cpf_solto_valido` (11 dígitos em outra forma, DV válido) | **0** | 0 | sim (limite superior) |
| `email` | **0** | 0 | sim |
| `telefone` (BR com DDD) | **0** | 0 | sim |
| `cnpj_valido` (formatado, DV válido) | 0 | 0 | não (informativo) |
| `cpf_fmt_dv_invalido` (forma de CPF, DV inválido) | 0 | 0 | não (informativo) |
| `numero11_dv_invalido` (11 dígitos, DV inválido) | 1 | 1 | **indeterminado** (o 1 caso pode ser telefone colado de 11 dígitos ou CPF digitado errado; a origem é desconhecida por desenho) |
| `cpf_palavra` (a palavra "CPF" seguida de dígito) | 0 | 0 | controle |

### Partição das 28.590 ementas pelo casamento das 4 regex

| Combinação (`cpf_fmt`, `cpf_solto`, `email`, `telefone`) | Ementas |
|---|---|
| `0000` (nenhum casamento) | 28.590 |
| as outras 15 combinações | 0 cada |
| com casamento em alguma das 4 regex | 0 |
| sem casamento das 4 regex | 28.590 |

Somas conferidas pelo próprio script (`soma_ok=1`, `cobertura_ok=1`): as 16 combinações somam 28.590 = ementas analisadas; `com_algum + sem_nenhum` = 28.590; `ids_distintos` = varridas + ausentes (28.590 + 0); `itens_lidos` = distintos + sem `id` + repetidos; para cada classe, ementas <= ocorrências e ementas <= total.

### Leitura (e por que "0" não é prova de ausência)

- **Zero nas 4 classes pessoais é suspeito até ler a tabela bruta, e a tabela bruta é esta.** O script marcou `suspeito=1` em todas (0 ou todas as ementas). O que torna o zero crível: (a) as fixtures casam cada forma esperada (45 de 45); (b) o controle independente `cpf_palavra_ementas` também deu **0**: nenhuma das 28.590 ementas tem a palavra "CPF" seguida de dígito (até 25 não-dígitos entre os dois). Se fosse maior que a soma dos `cpf_*`, as regex estariam subcontando; é 0 = 0, então não há divergência a explicar; (c) a regex de 11 dígitos achou **1** número (`numero11_dv_invalido`), então ela casa algo no dado real.
- **Limite do controle:** o `cpf_palavra = 0` sustenta **só o CPF**. Para **e-mail e telefone** a única evidência é a fixture escrita junto das regex (circular), sem controle com dado real: um formato que as fixtures não previram passa batido.
- **Falso positivo esperado de `cpf_solto_valido`:** `numero11_dv_invalido / 99` = 1 / 99, cerca de 0,01. Observado: 0. Coerente.
- **Isto é um piso para os formatos cobertos.** Vale: "em 28.590 ementas, nenhuma casou CPF formatado ou em outra forma de separador (ver "O que o script reconhece") com DV válido, e-mail ou telefone nas 3 formas medidas". **Não vale** concluir "as ementas não têm dado pessoal".

## O que o script reconhece

Texto normalizado antes de casar: `\s+` vira um espaço (cobre `\n`, `\r`, TAB, NBSP) e os hífens tipográficos U+2010 a U+2014 e o sinal de menos U+2212 viram `-`.

- **CPF formatado** `ddd.ddd.ddd-dd`, com DV válido (e dígitos não todos iguais).
- **CPF em outra forma**: 11 dígitos com `[.\s]?` entre o 1º e o 2º grupo, `[.\s]?` entre o 2º e o 3º e `[-.\s]?` antes dos dois últimos. São **36 combinações de separador** (3 × 3 × 4; a canônica, `.` `.` `-`, é contada à parte), das quais as fixtures exercitam **5** (`52998224725`, `529982247-25`, `529.982.24725`, `529 982 247 25`, `529.982.247 25`); o código é o mesmo para todas. Exige DV válido, sem dígito, ponto, vírgula, barra ou hífen colado antes (e sem dígito, ou ponto, vírgula, barra ou hífen seguido de dígito, depois).
- **E-mail**: `local@dominio.tld`, TLD de 2 letras ou mais.
- **Telefone BR com DDD**, em 3 formas: `(DDD) número` (com ou sem `+55`); `+55 DDD número` (com ou sem máscara); `DDD 9NNNN-NNNN`.
- **CNPJ** formatado com DV válido (só informativo, não é dado pessoal).
- Ementa acima de 20.000 caracteres não passa pelas regex e é contada em `ementas_longas`; aqui foram **0** (a maior medida em 2026-11-28 tinha 5.104).

## Não verificado

- **Nome de pessoa** (ver destaque no topo).
- **Formatos não cobertos** pelas regex (piso). Conferidos contra as regex do script em `d40b4d6` (por leitura, **não** por execução):
  - CPF: `529-982-247-25`; `529.982.247/25`; `529.982.247 - 25`; com `-`, `/`, `,` ou `.` **colado antes** do número (o lookbehind recusa; para a forma canônica só o `.` ou um dígito colado antes recusa, para as outras formas também `-`, `/` e `,`), caso em que só o `cpf_palavra` o vê; com letras ou quebrado em duas palavras.
  - Telefone: celular com o 9 separado (`(61) 9 9999-9999`, `61 9 9999-9999`); número colado sem separador (`61999999999` cai em `cpf_solto_valido` se o DV passar por acaso, senão em `numero11_dv_invalido`; `6133334444`, de 10 dígitos, não casa em nada); `(061) 99999-9999`; sem DDD (`3333-4444`, `99999-9999`); fixo com DDD sem parênteses e sem `+55` (`11 3333-4444`, que colide com intervalo de anos); separado por espaços em lugares incomuns.
  - E-mail: sem TLD (`fulano@senado`); com o `@` por extenso ou ofuscado ("arroba").
  - Qualquer dado pessoal sem forma fixa (endereço, RG, título de eleitor, número de processo com nome da parte).
- **Ementas fora da união**: não varri `?ano=` de 1988 a 2024 nem processos que não tramitaram na legislatura atual; os 43 ids de `?idProcesso=` ficaram de fora (ver a seção "A união é uma reconstrução PARCIAL").
- **`autoria`** (até 12.010 caracteres, ver [`senado-processo-ids.md`](senado-processo-ids.md), pergunta 4) e os outros campos de texto de `/processo`, e o detalhe `/processo/{id}`: não medidos aqui.
- **Estabilidade no tempo**: uma data só (2026-12-05); o Senado atualiza `/processo` todo dia.
- **Ementas acima de 20.000 caracteres**: o limite é do script; hoje o valor é 0, então o limite não afetou o resultado, mas o texto delas não seria varrido se existissem.
- **O que é o 1 número de 11 dígitos** que não passou no DV: por desenho, não se imprime. Não sei o que é (a medição não guarda nem imprime o valor nem o `id`).

## Nome de pessoa (medição de 2026-12-08, Sessão 180)

A seção acima não mediu nome. Esta mede **por leitura de amostra**, porque regex não decide o que é nome. Rótulos: **medido** e **não verificado**. Nenhum nome, id ou ementa real foi copiado para este arquivo; os dados baixados foram apagados.

- **Universo (medido):** as mesmas 7 listagens de `/processo` desta medição, baixadas na VM em 2026-12-08 (UA do polis, 3 s entre requisições, sem retentativa; todas `200`), união por `id` com `ementa` texto: **28.601** ementas distintas (28.590 em 2026-12-05; a diferença de +11 é do dia, causa não investigada). Não é a carga do banco: é o recorte parcial de sempre (sem os 43 ids de `?idProcesso=`, sem anos anteriores a 2025 fora da legislatura atual).
- **Amostra (medido):** duas amostras aleatórias simples de 100 (sementes `20261208` e `20261209`, `random.Random(semente).sample`), lidas por mim, uma ementa de cada vez. Uma ementa caiu nas duas (repetida), então **199 distintas**. A 1ª amostra foi lida com as ementas **cortadas em 420 caracteres** e a 2ª em 700 (cerca de 12 ementas da 1ª passavam do corte, de tipos variados, e a cauda delas não foi lida; na 2ª, poucas passavam): isso só pode **subcontar**.
- **Critério do "sim":** a ementa cita **uma pessoa física pelo nome** (convidado, ministro ou indicado, homenageado, destinatário de voto). **Não contam**: nome de lei (`Lei Maria da Penha`, 1 ementa), entidade com nome de pessoa (`Centro Social <nome>`, `Escola ... <nome histórico>`, 2), organização (1), cargo sem nome. Quem classificou: um leitor só (eu); sem segundo leitor.
- **Resultado (medido):** **24 de 199** ementas citam pessoa física pelo nome: **12,1 %**, intervalo de Wilson de 95 % **8,2 % a 17,3 %**. Aplicado às 28.601 ementas, **cerca de 3.450 (2.350 a 4.950)**. Soma por tipo conferida: agente público (ministro, ministra ou indicado a embaixador) 9; convidado ou ex-dirigente de empresa, particular 7; homenageado (denominação de obra) 3; voto de aplauso 2; voto de pesar (pessoa falecida) 2; voto de repúdio a pessoa nomeada 1; **9 + 7 + 3 + 2 + 2 + 1 = 24**.
- **A heurística como piso (medido, mesmo dia):** marca a ementa que tem título (`Dr.`, `Dra.`, `Ministro`, `Senador`, `Padre`, `Pastor`... seguido de palavra capitalizada, depois de tirar nomes de instituição e de estado) ou gatilho (`em homenagem a`, `denomina`, `Medalha`, `Prêmio`, `Diploma`): **1.790 de 28.601 (6,3 %)**. Na amostra, marcou **13 dos 25** sim (contando a repetida), isto é, recall ≈ 50 %, e **14 das 15** marcadas eram sim (a que não era é uma organização). Então a regex dá um piso de ~6 % e **perde cerca de metade**: ela não pega `Senhor X` nem `Sr. X` sem título seguinte, `convidado X` nem `voto de pesar ... Sr. X`. Fixtures do script: 6 de 6 (escritas junto das regex; circular). A marca "sequência de palavras capitalizadas" marcou 19.618 (69 %) e foi descartada como inútil.
- **Leitura:** quase todos os nomes são de agentes públicos em função (ministros, indicados) ou de convidados de audiência; os nomes que **não** são de agente público no exercício são convidados particulares, ex-dirigentes de empresa, homenageados e pessoas falecidas (voto de pesar). Isso é o que o P-16 precisa pesar: a ementa dos requerimentos e dos votos cita pessoas, e **nada na tabela as retira**.
- **Não verificado:** classificação por um leitor; as 12 ementas cortadas na 1ª amostra; ementas fora do recorte (anos antigos, os 43 ids de votações); `autoria` e `/processo/{id}`; se a proporção muda entre tipos de proposição (votos de pesar e requerimentos são provavelmente mais densos que projetos de lei; a amostra não é grande para estratificar); se o banco do dono, que guarda só os processos citados pelas votações (68 a 71), tem outra proporção; nome de pessoa no `situacaoAtual`; **dado sensível dentro do nome** (um voto de repúdio ou de pesar liga a pessoa a um fato; a medição não mede isso).
- **Como refazer:** os scripts ficaram fora do repo, no scratchpad da sessão; a semente e o critério acima reproduzem a amostra se a listagem for a mesma, mas o Senado muda `/processo` todo dia (a repetição com as mesmas sementes pode devolver ementas diferentes).
