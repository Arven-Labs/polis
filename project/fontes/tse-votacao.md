# TSE: votação por candidato, município e zona (`votacao_candidato_munzona_2026`)

Medição de 2026-12-01 para a Etapa 1 do PRD ("Candidaturas e resultados"). **Só agregados**: nomes de arquivo e de coluna, contagens, somas e contagem de valores de colunas de baixa cardinalidade que não são nome nem documento (o script pula `NM_*`, `NR_CPF`, `DS_EMAIL`, `NR_TITULO`, `NR_CANDIDATO` e `SQ_*`). Nenhum nome de pessoa foi impresso.

## Como foi medido
Uma única requisição ao CDN (`User-Agent` do coletor, ADR 0008), num job descartável do GitHub Actions (PR rascunho #617, fechado sem mesclar; run `46667019926`, SHA `627a8fb`). Script em Python puro (`zipfile` e `csv`, `;` e latin-1), uma passada por CSV. Não é a coleta do polis: não passou por `PoliteClient` nem gravou nada.

URL: `https://cdn.tse.jus.br/estatistica/sead/odsele/votacao_candidato_munzona/votacao_candidato_munzona_2026.zip` (200, `application/zip`).

## O arquivo (medido)
- **456.861.015 bytes** (435,7 MiB), `Last-Modified` 2026-12-01 12:10:11 GMT. Download no runner: 15 s.
- **30 itens:** 29 CSVs mais `leiame.pdf` (125.558 bytes, **não lido**). Os 29 CSVs: um por UF (27, com `DF`), `_BR.csv` (presidente, abrangência federal) e `_BRASIL.csv`.
- **6.383.455.738 bytes descomprimidos nos CSVs** (soma dos 29; o `_BRASIL.csv` repete os outros 28, então só ele tem metade disso, cerca de 3,2 GB; o `SP` sozinho tem 884 MB). Razão de compressão do ZIP: ~14.
- **Colunas: 50, com o mesmo cabeçalho nos 29 arquivos** (conferido no log: 29 cabeçalhos impressos, 1 distinto): as do `consulta_cand` até `NM_COLIGACAO` e `DS_COMPOSICAO_COLIGACAO`, mais `CD_MUNICIPIO`, `NM_MUNICIPIO`, `NR_ZONA`, `CD_SITUACAO_JULGAMENTO`, `DS_SITUACAO_JULGAMENTO`, `CD_SITUACAO_CASSACAO`, `DS_SITUACAO_CASSACAO`, `CD_SITUACAO_DCONST_DIPLOMA`, `DS_SITUACAO_DCONST_DIPLOMA`, `ST_VOTO_EM_TRANSITO`, **`QT_VOTOS_NOMINAIS`**, `NM_TIPO_DESTINACAO_VOTOS`, **`QT_VOTOS_NOMINAIS_VALIDOS`**, `CD_SIT_TOT_TURNO` e `DS_SIT_TOT_TURNO`. Sem `NR_CPF_CANDIDATO`, `DS_EMAIL`, data de nascimento nem título eleitoral (têm 50 colunas, mas não as mesmas do `consulta_cand`).
- **Todos os valores são texto**, como no `consulta_cand`. `DT_GERACAO` = `01/12/2026` e `HH_GERACAO` = `08:31:46` em todas as linhas (horário de Brasília: suposição).

## Granularidade e volume (medido)
- **Uma linha por candidato × município × zona** (× turno). Chave `SQ_CANDIDATO`+`NR_TURNO`+`CD_MUNICIPIO`+`NR_ZONA`, e as duas variantes com `SG_UF` e `CD_CARGO`: **0 repetições em todos os 29 arquivos**.
- **`_BRASIL.csv`: 6.742.678 linhas** e **18.573** `SQ_CANDIDATO` distintos. Para comparar: o `consulta_cand_2026` tem 20.989 distintos (**cerca de 2.400 candidaturas não têm linha de votos**; o motivo, por exemplo candidatura indeferida ou desistência, **não foi medido**).
- **O `_BRASIL.csv` é exatamente a soma dos outros 28:** as 27 UFs (6.654.590 linhas) mais o `_BR.csv` (88.088) dão 6.742.678, e `QT_VOTOS_NOMINAIS` (544.472.363 + 243.383.061 = 787.855.424) e `QT_VOTOS_NOMINAIS_VALIDOS` (543.096.191 + 243.383.061 = 786.479.252) também batem. Ou seja, ler o `_BRASIL` **e** os outros duplica cada voto (o mesmo desenho do `consulta_cand`, onde cada candidatura vinha duas vezes).
- **Turnos:** `NR_TURNO` 1 = 6.729.068 linhas, 2 = 13.610. `CD_ELEICAO`: 6259 (estaduais, 1º) 6.653.564; 6257 (presidente, 1º) 75.504; 6258 (presidente, 2º) 12.584; 6260 (estaduais, 2º) 1.026. Datas: 04/10/2026 e 25/10/2026.
- **Cargos (linhas):** Deputado Estadual 3.763.637; Deputado Federal 2.763.331; Presidente 88.088; Senador 74.238; Governador 45.499; Deputado Distrital 7.885.
- **Por UF (linhas):** `SP` 1.887.517, `MG` 1.521.212, `RS` 519.912, `BA` 514.800 … `AP` 504; `ZZ` (exterior) 2.604.
- **Maior `QT_VOTOS_NOMINAIS` numa linha:** 122.538 (presidente, `_BRASIL`).

## Marcadores e campos (medido no `_BRASIL`)
- `CD_SITUACAO_CANDIDATURA` = `-3` e `DS_SITUACAO_CANDIDATURA` = `#NE` em **todas** as linhas (igual ao `consulta_cand`); `CD_DETALHE_SITUACAO_CAND` também `-3`/`#NE`.
- `CD_SITUACAO_JULGAMENTO`: `DEFERIDO` 6.530.862; `INDEFERIDO EM PRAZO RECURSAL OU COM RECURSO` 157.283; `INDEFERIDO` 33.681; `DEFERIDO COM RECURSO` 18.920; `PENDENTE DE JULGAMENTO` 1.153; `PEDIDO NÃO CONHECIDO…` 779.
- `CD_SIT_TOT_TURNO` **sempre preenchido neste arquivo** (no `consulta_cand`, 2.138 linhas com `-1`/`#NULO`): `SUPLENTE` 4.302.515; `NÃO ELEITO` 1.871.859; `ELEITO POR QP` 452.475; `ELEITO POR MÉDIA` 77.609; `ELEITO` 24.610; **`2º TURNO` 13.610**. Hipótese: o valor `2º TURNO` é o estado do 1º turno de quem foi ao 2º; não conferido.
- `ST_VOTO_EM_TRANSITO` = `N` em todas as linhas. `CASSACAO` e `DCONST_DIPLOMA`: `-1`/`#NULO` em todas.
- `QT_VOTOS_NOMINAIS_VALIDOS` ≤ `QT_VOTOS_NOMINAIS`: no total 786.479.252 de 787.855.424 (diferença de 1.376.172, 0,17%). **Não medido na Sessão 148; medido na Sessão 150 (seção "Destinação dos votos nas 27 UFs e no `_BR`", abaixo)** o que a diferença é (hipótese: votos nominais anulados `sub judice`; `NM_TIPO_DESTINACAO_VOTOS` provavelmente a explica, mas seus valores não foram contados porque o script pula colunas `NM_*`).
- `SG_FEDERACAO` tem 3 formas do tipo `13-PT/65-PC do B/43-PV` (6.483 + 354 + 140 linhas) ao lado de `PT/PC do B/PV`: inconsistência de texto do TSE, que importa se a federação for guardada daqui.

## O que isso muda no desenho
1. **Volume.** O pipeline atual grava 1 `RawRecord` por linha (42.034 para o `consulta_cand`, 3,3 MB). Aqui seriam **6,74 milhões de linhas** só lendo o `_BRASIL` (ou o mesmo número lendo as UFs mais o `_BR`), cerca de **160 vezes** mais. O tempo de ler e gravar 3,2 GB descomprimidos dentro do `LOAD_TIMEOUT` de 20 min (#503) **não foi medido** no coletor real (o job de medição só leu, sem gravar no banco: 3 min 39 s para os 29 CSVs, do 14:24:59 ao 14:28:38 UTC).
2. **Soma por candidato.** Para "total por candidato e turno" basta somar `QT_VOTOS_NOMINAIS` (ou `_VALIDOS`) por `SQ_CANDIDATO`+`NR_TURNO`, lendo **uma** das duas formas (`_BRASIL`, ou as UFs mais o `_BR`), nunca as duas. Resultado esperado: até ~18.600 linhas, nem o dobro das 21.017 candidaturas.
3. **Ligação com `Candidacy`.** `SQ_CANDIDATO`+turno existe nos dois arquivos; **não verificado** que o `SQ_CANDIDATO` do `votacao_...` é o mesmo do `consulta_cand_2026` (só medi que a contagem de distintos é menor).

## `leiame.pdf` e a diferença entre votos nominais e válidos (2026-12-01, depois da medição do CI)
Lidos por `Range` (1 `HEAD` e 6 `GET` parciais, 114.302 bytes, para o PDF; o mesmo para os itens `AC` e `AP`, 146.678 e 7.915 bytes), sem baixar o ZIP. O PDF tem 6 páginas e foi lido com `pypdf`.

- **O que o PDF diz** (só o que escreve): `QT_VOTOS_NOMINAIS` = "quantidade de votos nominais totalizados"; `QT_VOTOS_NOMINAIS_VALIDOS` = "quantidade de votos nominais válidos totalizados"; `NM_TIPO_DESTINACAO_VOTOS` = "nome do tipo da destinação dos votos". **Não explica a diferença.** Diz também: campos `#NULO` ou `-1` = em branco, `#NE` ou `-3` = não registrado naquele ano; `SG_UF` pode ser `BR` (nacional), `VT` (voto em trânsito) ou `ZZ` (exterior); `SQ_CANDIDATO` é "gerado internamente pelos sistemas eleitorais **para cada eleição**" (não é o número de urna); e que "alguns arquivos podem estar em branco ou com mensagem de erro" por indisponibilidade temporária (o coletor tem de recusar item vazio ou com texto de erro). Os três nomes de arquivo do leiaute são `<UF>`, `BR` e `BRASIL`; o PDF não diz que o `_BRASIL` é a soma dos outros (isso é a medição acima).
- **[Superado pela seção "Destinação dos votos nas 27 UFs e no `_BR`", abaixo: são 4 valores, e não 2.]** **O que os dados mostram (medido só em `AC` e `AP`, 2 de 27 UFs; as outras 25 não foram contadas):** `NM_TIPO_DESTINACAO_VOTOS` tem dois valores, **`Válido`** e **`Anulado sub judice`**. Nas linhas `Válido`, nominais = válidos. Nas linhas `Anulado sub judice`, **`QT_VOTOS_NOMINAIS_VALIDOS` é 0** e os nominais guardam os votos. Em `AC` são 138 linhas (92 de Deputado Estadual, 23 de Deputado Federal, 23 de Senador), 154.531 votos nominais no total (3.160 + 6.127 + 145.244), **todas com `DS_SITUACAO_JULGAMENTO` = `INDEFERIDO EM PRAZO RECURSAL OU COM RECURSO`**; em `AP` nenhuma. Das 138 linhas sub judice, 82 têm nominais diferentes de válidos: o resto tem os dois em 0 (não verificado por quê).
- **[Superada: vale para 91,8% dos votos; ver a seção abaixo.]** **Leitura (hipótese, 2 UFs):** `QT_VOTOS_NOMINAIS` = votos que o candidato recebeu, inclusive os anulados porque a candidatura está `sub judice`; `QT_VOTOS_NOMINAIS_VALIDOS` = só os que contam. Um candidato indeferido com recurso tem nominais > 0 e válidos = 0. **Por candidato (medido em `AC` e `AP`):** nenhum candidato+turno mistura `Válido` e `Anulado sub judice` (`AC`: 319 só `Válido` e 6 só `Anulado sub judice`, de 325; `AP`: 14 só `Válido`). Fora dessas 2 UFs não foi conferido.

## Destinação dos votos nas 27 UFs e no `_BR` (Sessão 150, 2026-12-01)
Medido pelo CI (PR #672 rascunho, fechado sem mesclar; run `46716107254`, SHA `29dae91`; script `scripts/medir_votos_destinacao.py`, só agregados; 1 requisição, 16 s de download): os 28 itens (27 UFs e o `_BR`; o `_BRASIL.csv` não foi lido, repete os outros), 6.742.678 linhas, nenhuma descartada.

| `NM_TIPO_DESTINACAO_VOTOS` | Linhas | Votos nominais | Votos válidos | Parte da diferença (1.376.172) |
|---|---|---|---|---|
| `Válido` | 6.549.618 | 786.479.252 | 786.479.252 | 0 |
| `Anulado sub judice` | 159.196 | 1.263.835 | 0 | 91,8% |
| `Anulado` | 33.776 | 95.453 | 0 | 6,9% |
| `Válido (legenda)` (só em `MS`) | 88 | 16.884 | 0 | 1,2% |

- **Confirmado:** em `Válido`, nominais = válidos; nas outras três, válidos = 0 (zero violações das duas regras); a diferença total (1.376.172) é a da Sessão 148. **Nenhum** dos 18.587 candidato+turno mistura destinações. 26 dos 28 itens têm diferença fora de `Válido` (só `AP` e `BR` não têm).
- **Caiu:** a hipótese "a diferença é só `Anulado sub judice`" vale para 91,8% dos votos. `Anulado` (10 UFs) e `Válido (legenda)` (só `MS`) existem, e o `leiame.pdf` não explica nenhum dos dois. O que cada um significa **não foi medido**: o texto da página não afirma causa (decisão do dono de 2026-12-01, ADR 0039 Atualização da Sessão 150).
- **Guardado desde a Sessão 153 (2026-12-02, PR #712):** `CandidacyVotes.destination` guarda o rótulo (sem espaço nas pontas); `NM_TIPO_DESTINACAO_VOTOS` entrou na allowlist; o leitor de soma recusa a carga inteira se um candidato+turno misturar destinações (nenhum mistura neste dia, medido em 1 só arquivo gerado). API e página não leem o campo. Antes disso a destinação não era gravada.

## Casamento de ids com o `consulta_cand_2026` (Sessão 152, 2026-12-01)
Medido pelo CI (PR #702 rascunho, fechado sem mesclar; run `46753573825`, SHA `7ae6c6d`; script `scripts/medir_ids_votos.py`, só contagens; 2 requisições em série com pausa de 3 s: `consulta_cand` 1 s, votação 13 s). O `consulta_cand` foi lido como o produto o lê (os 29 CSVs) e a votação só pelo `_BRASIL.csv`. **Os totais de linhas bateram com o registro:** 42.034 (21.017 chaves distintas) e 6.742.678 (18.587 chaves distintas); `DT_GERACAO` é `dd/mm/aaaa` nos dois.

| Chave `(CD_ELEICAO, NR_TURNO, SQ_CANDIDATO)` | Contagem |
|---|---|
| Nas duas fontes | 18.587 (todas as dos votos) |
| Só nos votos (voto sem candidatura) | **0** |
| Só na consulta (candidatura sem linha de votos) | **2.430** |
| SQ nos dois arquivos | 18.573; só na consulta 2.416; só nos votos 0 |
| SQ nos dois com conjunto `(código, turno)` diferente | **0** (nenhum caso de sobreposição parcial) |

- **Confirmado:** o `SQ_CANDIDATO` e o `CD_ELEICAO` do bruto de votos são os do `consulta-cand`, neste dia. Não há id que ligaria o voto errado.
- **Sem linha de votos (2.430), por `DS_SIT_TOT_TURNO` do `consulta_cand`:** `#NULO` 1.340 (as 1.340 do arquivo), `NÃO ELEITO` 940, `ELEITO` 136 (de 218 `ELEITO` no arquivo), `2º TURNO` 14. `DS_SITUACAO_CANDIDATURA` vale `#NE` nas 21.017: não serve de pista. **A causa foi medida na Sessão 154 (seção abaixo): 938 são vice e suplente, e os 136 `ELEITO` são todos deles; 1.492 titulares seguem sem causa.**
- **Não medido aqui:** `HH_GERACAO`; se o resultado se repete em outro dia (o arquivo é diário, "Diária" segundo o CKAN).

## Candidaturas sem linha de votos, por cargo (Sessão 154, 2026-12-02)
Medido pelo CI (PR #726 rascunho, fechado sem mesclar; run `46880943575`, tentativa 2, SHA `e73e7e0`; script `scripts/medir_sem_votos.py`, só contagens por `DS_CARGO`, `DS_SIT_TOT_TURNO`, `SG_UF`). Mesmos totais da Sessão 152 (21.017 e 18.587 chaves; 2.430 sem linha de votos; 0 só nos votos). A 1ª tentativa estourou o prazo de 8 min no download da votação (`exit 124`, o CDN do TSE; na Sessão 152 levou 13 s, na tentativa 2 levou 57 s); o script não chegou a rodar.

- **O arquivo de votos só tem 6 cargos:** Presidente, Governador, Senador, Deputado Federal, Estadual e Distrital. O `consulta_cand` tem também 1º suplente (349), 2º suplente (350), vice-governador (223) e vice-presidente (16): **todas as 938 candidaturas desses 4 cargos estão sem linha de votos** (os votos são da chapa do titular). Isso explica os **136 `ELEITO`** (54 + 54 + 27 + 1) e os **14 `2º TURNO`** (12 + 2).
- **Titulares sem linha de votos: 1.492 de 20.079 (7,4%):** Deputado Estadual 807 (703 `#NULO`, 104 `NÃO ELEITO`), Federal 627 (496 e 131), Distrital 18 (15 e 3), Senador 19 (11 e 8), Governador 19 (10 e 9), Presidente 2 (1 e 1). Por `DS_SIT_TOT_TURNO`: 1.236 `#NULO` e 256 `NÃO ELEITO`. **A causa não foi medida.** Hipótese minha, não medida: `#NULO` é candidatura que não chegou a ser apurada (renúncia, cancelamento, indeferimento) e `NÃO ELEITO` sem linha é candidato sem nenhum voto registrado; falta contar linhas de votos zerados no arquivo.
- **Defeito do script (a saída do log tem uma seção errada):** a seção "Explicação pelo cargo" comparou `DEPUTADO ESTADUAL` (consulta) com `Deputado Estadual` (votos, caixa diferente) e contou as 2.430 como "cargo que o arquivo não tem". Os números acima saem só da tabela `DS_CARGO × DS_SIT_TOT_TURNO`, que está certa; a soma bate (938 + 1.492 = 2.430).
- **Não medido:** se vale em outro dia (o arquivo é diário).
- **Decidido pelo dono em 2026-12-02 (Sessão 155, ADR 0039):** vice e suplente levam uma nota factual na página; os 1.492 titulares sem linha de votos não levavam nada (causa não medida; **substituído na Sessão 160**: levam uma nota factual só quando a coleta de votos foi feita, ADR 0039). **Grafia lida no log do run `46880943575`** (bytes): `1º SUPLENTE`, `2º SUPLENTE`, `VICE-GOVERNADOR`, `VICE-PRESIDENTE`, com `º` = U+00BA e um espaço só; o código compara nesses nomes.

## O que distingue os titulares sem linha de votos (2026-12-05)
Medido pelo CI (PR #785, fechado sem mesclar; script `scripts/medir_discriminantes_sem_votos.py` e workflow `medir-sem-votos-2.yml`, só agregados). Nenhum `NM_*`, CPF, e-mail, título nem número de urna foi lido; `SQ_CANDIDATO` foi lido só como chave (com `CD_ELEICAO` e `NR_TURNO`) e nunca impresso; `NR_CNPJ_CANDIDATO` foi lido, e só a contagem de valores distintos foi impressa. Três runs, um commit de medição cada (o 2º e o 3º só acrescentaram tabelas e corrigiram o lint do script, que reprovou o `ruff` no 1º):

| Run | SHA | Download `consulta_cand` / votação | Passo "Mede" |
|---|---|---|---|
| `47561250288` | `1b54d65` | 5 s / 11 s | 1 min 35 s |
| `47561742605` | `ef53285` | 1 s / 13 s | 1 min 56 s |
| `47562053280` | `4ee0d7d` | tentativa 1: 7 s / **`exit 124` aos 8 min** (CDN); tentativa 2: 0 s / 17 s | tentativa 2: 1 min 16 s |

**O dado de hoje não é o do registro anterior.** `consulta_cand_2026.zip`: 3.662.982 bytes, `Last-Modified` 2026-12-05 19:35:42 GMT, **51 colunas** (o `tse.md` lista 50; a que não está na lista é `NR_CNPJ_CANDIDATO`, 20.044 valores distintos entre os titulares; não foi impressa nem investigada). `votacao_candidato_munzona_2026.zip`: 457.266.271 bytes, `Last-Modified` 2026-12-05 16:12:04 GMT; o `_BRASIL.csv` tem **6.726.319 linhas e 18.566 chaves** (em 2026-12-01 eram 6.742.678 e 18.587). O `consulta_cand` segue com 42.034 linhas e 21.017 chaves, sem nenhuma chave repetida com valores diferentes.

**Controles (impressos pelo script, iguais nos 3 runs):**

| Controle | Hoje | Registro anterior |
|---|---|---|
| Titulares (os 6 cargos que o arquivo de votos tem) | 20.079 | 20.079 |
| Titulares sem linha de votos | **1.513** | 1.492 |
| Vice e suplente (4 cargos sem linha no arquivo de votos), todos sem linha | 938 | 938 |
| Sem linha de votos no total | 2.451 (1.513 + 938) | 2.430 (1.492 + 938) |
| Chaves só nos votos | 0 | 0 |
| Sem linha no `_BRASIL` mas com a chave, ou só o `SQ`, em **qualquer** dos 29 CSVs (UFs, `_BR`, `_BRASIL`) | 0 e 0 | não medido |
| Chaves em algum CSV de votos fora do `_BRASIL` | 0 | não medido |
| Titulares com votos cujo `DS_CARGO` difere entre as fontes | 0 | não medido |
| Titulares **com** linha e soma de `QT_VOTOS_NOMINAIS` = 0 | **7** | não medido |

Os 21 a mais (1.513 contra 1.492) batem com as 21 chaves a menos nos votos e com os `NÃO ELEITO` sem linha (277 hoje; 256 em 2026-12-02). O ADR 0039 (seção "Atualização (Sessão 158, 2026-12-05): 1ª coleta real na VM (P-25)", item "O que mudou no arquivo") mediu o mesmo em 2026-12-05 às 14:06 UTC: `NÃO ELEITO` sem linha de Deputado Estadual 104 → 112 e de Deputado Federal 131 → 144, os demais cargos iguais e os `#NULO` (703 e 496) iguais. Os números de hoje reproduzem isso (Estadual 112, Federal 144, `#NULO` 509 + 194 = 703 e 405 + 91 = 496). Que são **as mesmas** 21 candidaturas que saíram do arquivo é **inferência pela aritmética**: a identidade delas não foi conferida por chave. O texto das duas fontes foi normalizado (espaços colapsados, caixa alta) antes de comparar; em cada uma das 12 tabelas a soma das categorias deu o total (20.079) e os sem linha (1.513), e o script aborta se não bater.

**Colunas.** O cabeçalho tem 51: **17 puladas por regra do script** (nem lidas; sensíveis, nomes, datas e horas): `DT_GERACAO`, `HH_GERACAO`, `NM_TIPO_ELEICAO`, `DT_ELEICAO`, `NM_UE`, `NR_CANDIDATO`, `NM_CANDIDATO`, `NM_URNA_CANDIDATO`, `NM_SOCIAL_CANDIDATO`, `NR_CPF_CANDIDATO`, `DS_EMAIL`, `NM_PARTIDO`, `NM_FEDERACAO`, `SQ_COLIGACAO`, `NM_COLIGACAO`, `DT_NASCIMENTO` e `NR_TITULO_ELEITORAL_CANDIDATO`; **3 da chave**, `CD_ELEICAO`, `NR_TURNO` e `SQ_CANDIDATO`, que só ligam as fontes (as duas primeiras nem foram tabuladas); e **31 medidas**. `DT_NASCIMENTO` (idade) e `NR_CANDIDATO` ficaram de fora e **não foram cruzadas**. Das 31 medidas, 4 são constantes (`ANO_ELEICAO`, `CD_TIPO_ELEICAO`, `CD_SITUACAO_CANDIDATURA`, `DS_SITUACAO_CANDIDATURA`), 4 têm mais de 60 valores (`NR_CNPJ_CANDIDATO`, `DS_COMPOSICAO_COLIGACAO` com 126, `CD_OCUPACAO` e `DS_OCUPACAO` com 211) e 11 repetem a partição de outra (`CD_X` e `DS_X`, `SG_UF` e `SG_UE`, `NR_PARTIDO` e `SG_PARTIDO`...). Restam 12 tabelas (11 colunas além de `DS_SIT_TOT_TURNO`). Base: 1.513 / 20.079 = 7,5%.

**O que separa (medido):**

| Corte | n | Sem linha de votos |
|---|---|---|
| `DS_SIT_TOT_TURNO` = `#NULO` | 1.236 | **1.236 (100%)** |
| `ELEITO` (82), `ELEITO POR MÉDIA` (276), `ELEITO POR QP` (1.264), `SUPLENTE` (10.971) e `2º TURNO` (14) | 12.607 | **0** |
| `NÃO ELEITO` | 6.236 | 277 (4,4%) |
| `SG_UF` = `AP` | 299 | 285 (95,3%) |
| `SG_UF` diferente de `AP` | 19.780 | 1.228 (6,2%) |

Conferência: 1.236 + 6.236 + 12.607 = 20.079, e 1.236 + 277 + 0 = 1.513. As contagens por situação vêm das células da cruzada abaixo, somadas à mão (por `CD_SIT_TOT_TURNO` o script imprimiu os mesmos 1.236, 6.236, 82, 276, 1.264 e 10.971; o `2º TURNO` com 14 saiu como "outros valores com menos de 30").

**Cruzada fina `AP` × `DS_SIT_TOT_TURNO` × cargo (agregada à mão a partir da saída do script, soma n = 20.079 e sem linha = 1.513; as células por situação e cargo são as do script, e os totais por linha da tabela, 14, 951, 6.225 e 12.604, são somas minhas):**

| Grupo | Situação | Cargo | n | Sem linha |
|---|---|---|---|---|
| AP | `#NULO` | Deputado Estadual | 194 | 194 |
| AP | `#NULO` | Deputado Federal | 91 | 91 |
| AP | `ELEITO` / `NÃO ELEITO` | Governador e Senador (14 candidaturas) | 14 | 0 |
| demais UFs | `#NULO` | Estadual 509, Federal 405, Distrital 15, Governador 10, Senador 11, Presidente 1 | 951 | 951 |
| demais UFs | `NÃO ELEITO` | Estadual 2.468, Federal 3.122, Distrital 216, Governador 160, Senador 247, Presidente 12 | 6.225 | 277 (Estadual 112, Federal 144, Distrital 3, Governador 9, Senador 8, Presidente 1) |
| demais UFs | `ELEITO*`, `SUPLENTE`, `2º TURNO` | todos | 12.604 | 0 |

- **`#NULO` e a falta de linha coincidem por completo** (1.236 de 1.236, e nenhum `ELEITO`, `SUPLENTE` ou `2º TURNO` sem linha). Isto descreve o `consulta_cand` e o arquivo de votos **juntos**: o TSE não registra situação final para a candidatura e o arquivo de votos não traz a linha. **Não é causa**: não se sabe por que o `#NULO` existe.
- **Amapá:** os 285 deputados (estaduais e federais) do `AP` são todos `#NULO` e todos sem linha; os 14 de governador e senador do `AP` têm linha. O `_AP.csv` tem 252 linhas. A seção "`leiame.pdf` e a diferença entre votos nominais e válidos" (2026-12-01, acima) diz, do `AP`, "14 só `Válido`" (candidato+turno); é o mesmo número destes 14 (inferência pela igualdade do número, não conferido por chave): a falta dos deputados do `AP` já existiria naquele dia. Os 285 são 23% dos `#NULO` e 19% dos 1.513.
- **Os 277 `NÃO ELEITO` sem linha** estão todos fora do `AP` (os do `AP` são só governador e senador, com linha). O 3º run repetiu as tabelas (11 colunas com 2 a 60 valores entre os `NÃO ELEITO`) só para os 6.236 `NÃO ELEITO` (base 4,4%): **nenhuma coluna ISOLA os 277** (nenhum valor tem todos os sem linha, nem taxa perto de 100%). Critério de sinalização do script: valor com n ≥ 30 e taxa ≥ 2x ou ≤ 0,5x a base (4,4%); valores com n < 30 vão agrupados em "outros"; **o script não tem teste de significância**. As 4 colunas com mais de 60 valores (ocupação, `DS_COMPOSICAO_COLIGACAO`, `NR_CNPJ_CANDIDATO`) não foram cruzadas. O que aparece:
  - **Partidos:** `36` (32 de 222, 14,4%) e `10` (12 de 62, 19,4%) têm 3 a 4 vezes a base e, numa binomial ingênua (que ignora o agrupamento por UF e cargo), **não parecem acaso** (números do revisor, não recalculei: p ≈ 6e-9 e 2e-5). Outros sinalizados: `29` (13 de 95), `22` (10 de 88) e `44` (5 de 31); `80` e `16` têm 0 de 120 e de 76.
  - **`NR_FEDERACAO` 104:** 8 de 50 (16%).
  - **UF (`SG_UF`):** de 1,1% (`MT` e `AM`) a 8,4% (`RS`, 19 de 225); `SP` tem 50 de 606 (8,3%, p ≈ 3e-5 pelo revisor, mesma binomial ingênua) e **nem foi sinalizado** pelo critério de 2x (o limite é 8,9%). Em `SG_UF_NASCIMENTO` foram sinalizados `RS` (26 de 261, 10,0%) e `PB` (15 de 157, 9,6%).
  - **Gênero, cor, estado civil e grau de instrução:** de 2,6% (`CD_COR_RACA` 04: 1 de 39) a 6,8%.
  - **Causa não medida.** Taxa alta em um partido ou UF descreve onde estão os 277, não por que não têm linha.
- **`#NULO` fora do `AP` (951):** a 1ª tabela mostra partidos com taxa alta sobre os 1.513 (`35`: 22,1%; `27`: 17,2%; `36`: 15,5%; `18`: 15,2%; `29`: 18,0%), mas essa tabela mistura `#NULO` e `NÃO ELEITO`, e o `#NULO` já é 100% sem linha; não foi feita a tabela só dos `#NULO` fora do `AP` contra os demais (o `#NULO` não tem o que variar dentro de si). Sem leitura de causa.

**`leiame.pdf` do ZIP de votos** (125.558 bytes; o runner **não** tinha `pdftotext`, o workflow instalou `poppler-utils`; texto de 16.780 bytes e 260 linhas): só foram lidas as linhas que casam com `ausência`, `sem voto`, `apenas`, `zerad`, `não apurad`, `não há`, `somente`, `exclu`, `inclus`, `critério` (1 linha de contexto; a expressão do `grep` do workflow é `aus.ncia|sem voto|apenas|zerad|n.o apurad|n.o h. |somente|exclu|inclus|crit.rio`); **o texto inteiro não foi relido nesta medição**. Nenhuma fala de candidatura sem linha de votos, votos zerados, "não apurado" ou critério de inclusão de linha. As linhas que casaram são outras coisas: codificação e separador (`inclusive os campos numéricos`), a regra do 2º turno (`apenas os dois candidatos mais votados`) e "Aplicável somente para os registros das eleições até 2022" nas colunas `CD/DS_SITUACAO_CANDIDATURA` e `CD/DS_DETALHE_SITUACAO_CAND` (o que combina com o `#NE` em todas as linhas de 2026 e, por isso, tira essas colunas da conta). O PDF só define `#NULO` como campo em branco (seção "`leiame.pdf` e a diferença...", acima, lido inteiro com `pypdf` em 2026-12-01); o `grep` de hoje não procurou `NULO` e não achou critério de inclusão de linha.

**Veredito.**
- **Medido:** nenhum titular `ELEITO`, `ELEITO POR QP`, `ELEITO POR MÉDIA`, `SUPLENTE` ou `2º TURNO` está sem linha; todos os `#NULO` estão. A parte `#NULO` (1.236, 81,7% dos 1.513) é separada **exatamente** por `DS_SIT_TOT_TURNO` do `consulta_cand`, e 285 delas são os deputados do `AP`. A parte `NÃO ELEITO` (277, 18,3%) **não é isolada por nenhuma das 11 colunas de baixa cardinalidade** do `consulta_cand` (este "nenhuma" vale só para elas: ficaram de fora as 17 puladas por regra, as 3 da chave, as 4 com mais de 60 valores, `DT_NASCIMENTO` e `NR_CANDIDATO`, listadas acima). É um resultado "nenhum discriminante achado", e não uma causa.
- **Hipótese anterior "sem nenhum voto": não decidida.** Contra: 7 titulares **têm** linha com soma de `QT_VOTOS_NOMINAIS` = 0 (o ADR 0039, seção "Atualização (Sessão 158, 2026-12-05): 1ª coleta real na VM (P-25)", já registrava 6.726.319 linhas, 18.566 chaves, 1.513 sem linha e esses 7, e escreveu que a hipótese "não se sustenta: eles nem aparecem no arquivo", e que "o TSE não publica quem teve zero voto" não é a regra inteira). A favor de um filtro de pouco voto, a mesma seção do ADR (item "O que mudou no arquivo"): os 21 deputados `NÃO ELEITO` que saíram do arquivo em 4 dias levaram só 4.024 votos nominais (cerca de 190 cada; "quase tudo linhas zeradas, hipótese pela aritmética"). A identidade dos 21 não foi conferida e a causa (filtro de pouco voto, correção de cadastro, outra) não foi medida.
- **Hipótese anterior "`#NULO` é candidatura não apurada":** os dados são **compatíveis** (100% sem linha), mas nenhuma coluna diz o que o `#NULO` significa, e o PDF só o define como campo em branco. Continua hipótese.
- **Não medido:** a causa do `#NULO` (renúncia? indeferimento? o dado do `consulta_cand` não traz a situação da candidatura, `#NE` em todas as linhas); por que os deputados do `AP` não têm votos no arquivo; quais são os 277 `NÃO ELEITO` (e se coincidem com os 256 de 2026-12-02 mais 21); se o resultado se repete em outro dia (`Last-Modified` de hoje: `consulta_cand` 19:35:42 GMT e votação 16:12:04 GMT; o instante de geração está em `HH_GERACAO`, que o script pula, e o ADR 0039 registra `source_generated_at` 2026-12-05 11:31:38 UTC para a votação; o de votos mudou desde 2026-12-01 e o `consulta_cand` manteve 42.034 linhas); a coluna `NR_CNPJ_CANDIDATO`.

## Leitura completa do ZIP de votos com conflito (Sessão 228, 2026-12-17)
Medido na VM (fora do CI; somente agregados, sem gravar dado de linha nem `SQ_CANDIDATO`), com os leitores do produto (`ZipCsvSumReader` e `ZipCsvReader`), sem banco e sem `safe_detail`. Fecha o limite "tempo e memória de uma leitura completa de um ZIP real com conflito" do P-26 (ADR 0039, Atualização da Sessão 158).

- **Arquivo medido:** `votacao_candidato_munzona_2026.zip`, 446.934.737 bytes (426,2 MiB), `Last-Modified` 2026-12-17 20:08:20 GMT, SHA-256 `fedebc87b7ce3917720b22026739afaa10db90ad8853c0b790fd3449a6336d79`; 30 itens; `_BRASIL.csv` com 3.100.029.923 bytes descomprimidos (soma dos 30 itens: 6.200.209.542). Download no host da VM: 8,8 s. O arquivo é diário e mudou de novo: **6.554.295 linhas e 17.986 chaves** (em 2026-12-05 eram 6.726.319 e 18.566).
- **Método:** `python3 -I` em 3 execuções por cenário, cada uma em processo novo, `ZipCsvSumReader` com as 8 colunas da allowlist do catálogo; tempo de parede e RSS pico (`ru_maxrss`). Cenário de conflito: um monkeypatch só no processo de medição troca `CD_ELEICAO` por `0` e `NM_TIPO_DESTINACAO_VOTOS` por `X` na primeira linha que o `ZipCsvReader._rows` entrega; a 2ª linha da mesma chave traz os valores reais e o leitor de produto dispara os dois conflitos. O ZIP em disco **não** foi reescrito; os valores alterados nunca foram impressos.
- **Controle (ZIP intacto):** sucesso em 3 de 3; `rows_read` = linhas somadas = 6.554.295, 0 linhas rejeitadas, 17.986 chaves emitidas; tempos **42,774 s, 40,238 s, 39,951 s** (mediana 40,238 s); RSS pico **27,0, 26,9 e 27,0 MiB**.
- **Conflito (1 chave em conflito nas duas colunas):** leu o arquivo inteiro em 3 de 3 (`rows_read` = 6.554.295, 0 rejeitadas) e levantou ao fim `CD_ELEICAO diferente em 1 (candidato, turno); NM_TIPO_DESTINACAO_VOTOS diferente em 1 (candidato, turno).`; tempos **41,051 s, 40,451 s, 41,121 s** (mediana 41,051 s); RSS pico **26,9 MiB** nas 3. Sem diferença prática para o controle: o caminho de conflito não muda o tempo nem o pico (os conjuntos de conflito são subconjunto das chaves de `totals`).
- **Limites:** n = 3 com o arquivo de um dia só; VM de 7,8 GB de RAM, não a VPS; o conflito foi injetado em memória (não é um ZIP regravado com conflito); mede o leitor isolado, não a ingestão completa nem o normalizador (a Sessão 158 mediu a coleta real com banco em 2 min 29 s para 6.726.319 linhas); RSS do processo só do leitor, não do Django/`gunicorn`; `LOAD_TIMEOUT` de 20 min fica longe dos ~41 s; o script e o ZIP foram apagados do scratchpad no fim.

## Ainda não medido
O que `Anulado` e `Válido (legenda)` significam (a destinação nas 27 UFs foi medida na Sessão 150, acima); a causa de os 1.236 `#NULO` e de 277 `NÃO ELEITO` (números de 2026-12-05; eram 1.236 e 256) de titular não terem linha de votos (as outras 938 sem linha são vice e suplente, Sessão 154, acima; a seção de 2026-12-05 mostra que `#NULO` coincide com a falta de linha e que nenhuma coluna do `consulta_cand` isola os `NÃO ELEITO`); se o total por candidato bate com o resultado oficial publicado pelo TSE (conferir ao menos presidente e um governador); por que o arquivo de votos mudou (6.742.678 → 6.726.319 linhas entre 2026-12-01 e 2026-12-05; "Diária" segundo o CKAN, então muda de novo); uso de memória e tempo do coletor com 3,2 GB; o `Last-Modified` do `consulta_cand_2026` do mesmo dia; licença do conjunto `resultados-2026` no CKAN (`votacao-candidato-munzona`?: o nome do conjunto no CKAN não foi consultado; o `tse.md` só afirma `cc-by` para 14 de 16 conjuntos de 2026).
