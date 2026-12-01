# 0039: TSE: votos por candidato e turno, somados na leitura do `votacao_candidato_munzona`

**Data:** 2026-12-01

**Estado:** rascunho (proposta, Sessão 148). O dono escolheu a **opção A** (somar antes de gravar) em 2026-12-01 e pediu este ADR, e **aprovou os tetos da decisão 5 (600 MiB e 5 GiB) no mesmo dia**; o resto (qual número exibir, forma da linha somada) é proposta minha, a aprovar. **Atualização (Sessões 149 e 150):** implementado nas fatias 1 (#655, mesclado) e 2 (PR #673); a decisão 8 foi substituída (ver a Atualização da Sessão 150, no fim). Segue rascunho até o dono promovê-lo.

## Contexto
A Etapa 1 do PRD pede "Candidaturas e resultados". Hoje a `Candidacy` só tem a situação final (`result_name`); não há voto no modelo. A fonte é o ZIP `votacao_candidato_munzona_2026` do TSE, medido em 2026-12-01 (`project/fontes/tse-votacao.md`, run `46667019926`):

- 456.861.015 bytes (435,7 MiB); 29 CSVs de 50 colunas; **6.742.678 linhas** (candidato × município × zona), 6,38 GB descomprimidos nos CSVs.
- O `_BRASIL.csv` é **exatamente** as 27 UFs mais o `_BR.csv` (linhas e as duas somas de votos batem): ler todos os itens duplica cada voto.
- 18.573 `SQ_CANDIDATO` distintos; a chave `SQ_CANDIDATO`+`NR_TURNO`+`CD_MUNICIPIO`+`NR_ZONA` não repete em nenhum arquivo.

O coletor atual não aguenta isso sem mudança (lido em `apps/sources/zip_csv.py` e `ingestion.py`):
1. `MAX_DOWNLOAD_BYTES` é 256 MiB (decisão do dono de 2026-11-25), e o próprio comentário do código diz que o ZIP de votação "exige um teto por conjunto ou nova decisão". O ZIP tem 435,7 MiB.
2. `MAX_UNCOMPRESSED_BYTES` é 2 GiB sobre a **soma** dos CSVs do ZIP; aqui são 6,38 GB.
3. `ZipCsvReader` lê **todos** os itens e `_store` grava 1 `RawRecord` por linha: seriam ~13,5 milhões de linhas (UFs, `_BR` e `_BRASIL`), cada voto duas vezes, contra 42.034 do `consulta_cand`.

Decisão do dono (2026-12-01): a página mostra só o **total por candidato e turno**, não por município.

## Decisão (proposta)
1. **Leitor próprio de soma**, novo formato de conjunto (`zip_csv_sum`, nome a confirmar). Lê **um só item** do ZIP, o `votacao_candidato_munzona_2026_BRASIL.csv`, em fluxo, e soma por `SQ_CANDIDATO`+`NR_TURNO`: `QT_VOTOS_NOMINAIS`, `QT_VOTOS_NOMINAIS_VALIDOS` e o número de linhas lidas. Grava **1 `RawRecord` por candidato e turno** (~18,6 mil linhas). Memória: um dicionário de ~18,6 mil chaves.
2. **Allowlist de colunas** como no ADR 0005: só `SQ_CANDIDATO`, `NR_TURNO`, `CD_ELEICAO`, `QT_VOTOS_NOMINAIS`, `QT_VOTOS_NOMINAIS_VALIDOS`, `DT_GERACAO` e `HH_GERACAO`. Nenhum nome, partido ou documento passa a ser lido da fonte nova.
3. **Rastreabilidade** (PRD §4): cada linha somada leva o `IngestionRun` (que guarda o SHA-256 do ZIP) e `DT_GERACAO`/`HH_GERACAO` do arquivo; a contagem de linhas somadas por candidato fica na linha, para auditar a soma.
4. **Falha fechada**: ZIP sem o item `_BRASIL`, coluna da allowlist ausente ou repetida, valor de voto não inteiro ou negativo, linha com número de colunas errado, ou `SQ_CANDIDATO` com mais de um `CD_ELEICAO` no mesmo turno recusam a carga inteira (`schema`), sem gravar nada.
5. **Tetos por conjunto** (hoje valem para qualquer `zip_csv`): download de até **600 MiB** (1,35x o medido) e descomprimido **declarado do item `_BRASIL`** de até **5 GiB** (1,5x o ~3,2 GB estimado; o tamanho exato do `_BRASIL` não foi impresso na medição, só a soma dos 29). **Aprovados pelo dono em 2026-12-01** (os números são 1,35x e 1,5x do medido, não um limite medido: o tamanho exato do `_BRASIL` e o tempo no coletor real seguem a medir).
6. **Verificação cruzada que a medição já provou** vira teste de contrato do conjunto: as 27 UFs mais o `_BR` somam o `_BRASIL`. A carga **não** lê os outros itens (seria o dobro do trabalho); a conferência roda uma vez por medição, não a cada coleta.
7. **Conjunto desabilitado** no catálogo, como os outros; habilitar é decisão do dono (ADR 0008). Em produção nada muda.
8. **[SUBSTITUÍDA na Sessão 150: texto neutro, sem causa; ver a Atualização no fim.]** **O número exibido** (**aprovado pelo dono em 2026-12-01**, a recomendação "nominais + nota"). O `leiame.pdf` não explica a diferença; a medição de `AC` e `AP` (`fontes/tse-votacao.md`, 2 de 27 UFs) mostra que `QT_VOTOS_NOMINAIS_VALIDOS` é 0 nas linhas `Anulado sub judice` (candidatura indeferida com recurso), que têm votos em `QT_VOTOS_NOMINAIS`. Guardar **os dois totais**. Na página, mostrar os **votos nominais** (o que o candidato recebeu) e, só quando válidos < nominais, a nota "N votos anulados sub judice (candidatura indeferida com recurso)". Descartado: mostrar só os válidos (um indeferido com 145 mil votos apareceria com 0 e sem explicação). A hipótese vale para 2 UFs: antes de exibir, conferir as 25 restantes. **Mistura no mesmo candidato (medido em `AC` e `AP`):** nenhum candidato+turno mistura as duas destinações (`AC`: 319 só `Válido` e 6 só `Anulado sub judice`; `AP`: 14 só `Válido`); fora dessas 2 UFs não foi conferido.

## Alternativas
- **B. Gravar o bruto inteiro (6,74 milhões de `RawRecord`)** e somar na normalização. Mantém o molde atual, mas o banco ganha ~160x mais linhas só para guardar o que você já decidiu não mostrar (votos por município), o `LOAD_TIMEOUT` de 20 min (#503) nunca foi testado com 3,2 GB, e ainda exigiria os mesmos dois tetos novos. Descartada.
- **C. Pré-agregar fora do coletor** (um passo separado). Mesmo resultado que A com mais uma peça para manter. Descartada.
- **Ler as 27 UFs mais o `_BR` em vez do `_BRASIL`.** Dá a mesma soma (provado) e evita um item de 3,2 GB, mas são 28 itens e a coleta precisaria juntá-los; o `_BRASIL` é um item só. Descartada, a menos que o tempo de leitura do `_BRASIL` no coletor real se mostre inaceitável (não medido).
- **Guardar votos por município.** Descartada pelo dono em 2026-12-01 (volume e fora do escopo). Se voltar, este ADR é substituído, não emendado.

## Consequências
- **Custa:** leitor novo (fora do molde "uma linha bruta por linha do arquivo"), dois tetos por conjunto no coletor, e o bruto por município **não** fica guardado (para ver um município é preciso baixar o ZIP de novo).
- **Habilita:** modelo de votos por candidatura (fatia seguinte), exibido na página da pessoa, com ~18,6 mil linhas em vez de 6,7 milhões.
- **Ainda não validado** (a diferença nominais × válidos foi medida nas 27 UFs na Sessão 150: ver a Atualização no fim): a diferença `QT_VOTOS_NOMINAIS` × `_VALIDOS` fora de `AC` e `AP` (o `leiame.pdf` foi lido e não a explica); ~2.400 candidaturas do `consulta_cand` sem linha de votos (motivo não medido); se o `SQ_CANDIDATO` é o mesmo nos dois arquivos; se o total bate com o resultado oficial; tempo e disco do coletor real com um ZIP de 436 MiB e 3,2 GB lidos em fluxo (a medição no CI levou 3 min 39 s lendo os 29 itens, com trabalho extra por linha, sem gravar). O arquivo é diário: o total de um candidato pode mudar entre coletas.
- **Aviso sem saída:** candidatura sem linha de votos não mostra "0 votos": a página omite a linha.

## Atualização (Sessão 149, 2026-12-01): fatia 1 implementada (PR #655, aguardando merge)
Não muda a decisão acima; registra o que o código fez e o que não coube nela.
- **Modelo:** `elections.CandidacyVotes`, 1 por `Candidacy` (`OneToOne`, `CASCADE`), com `nominal_votes`, `valid_votes`, `rows_summed`, execução de origem e `source_generated_at` próprios (a `Candidacy` tem uma execução só, a do `consulta-cand`). O banco recusa válidos > nominais e 0 linhas somadas.
- **Ligação:** por `CD_ELEICAO` + `NR_TURNO` + `SQ_CANDIDATO` com a `Candidacy`. O turno é redundante na chave (o código da eleição já muda de turno: 6257 e 6258), e a mutação que o tirou só caiu por um caso artificial de teste.
- **Voto sem candidatura (órfão):** pulado e contado (uma candidatura retirada travaria a carga para sempre), e o log do agendador mostra `sem candidatura N`. **Exceção, acrescentada pela revisão:** a carga em que NENHUMA linha liga é recusada (`NoneLinkedError`), porque é o sinal de `CD_ELEICAO` ou SQ divergentes entre os arquivos. Sem nenhuma candidatura normalizada, `NormalizationWaiting`. Chave repetida no bruto, linha inválida ou coluna ausente recusam a carga inteira.
- **Agendador:** `normalize_latest` reprocessa a carga mais recente a cada coleta (sem a guarda "já normalizada"): o upsert é idempotente, e a candidatura nova ou reintegrada recebe os votos sem esperar o TSE mudar o arquivo.
- **Retirada:** o `CASCADE` apaga os votos junto com a candidatura (`retirement.py`); candidatura ausente da carga de votos mantém os votos antigos. O bruto de votos não é apagado pela retirada.
- **Ainda não validado:** a coleta real (nada foi habilitado), o formato real de `DT_GERACAO` e se o `SQ_CANDIDATO` **e o `CD_ELEICAO`** coincidem nos dois arquivos com dado real (só provado em teste; a recusa de "nenhuma liga" cobre o desencontro total, não a sobreposição parcial).

## Atualização (Sessão 150, 2026-12-01): fatia 2 (API e página) e a decisão 8 substituída
- **A decisão 8 (nota "N votos anulados sub judice") está substituída.** A medição das 27 UFs e do `_BR` (`project/fontes/tse-votacao.md`, PR #672) mostrou três destinações não válidas: `Anulado sub judice` (91,8% da diferença), `Anulado` (6,9%) e `Válido (legenda)` (1,2%, só `MS`); o `leiame.pdf` não explica as duas últimas. Afirmar "sub judice" seria falso para parte dos casos. **Decisão do dono (2026-12-01):** texto neutro, sem causa. Descartado, por ora: guardar a destinação (coluna nova, migração, leitor que recusa mistura), que fica como possível fatia 1.5.
- **API** (`GET /internal/v1/pessoas/<ciclo>-<sq>/`): cada candidatura ganha `votos`, `null` (a fonte não trouxe linha dela: a página omite, nunca "0 votos") ou `{"nominais", "validos", "atribuicao"}`. A atribuição dos votos é própria (outro conjunto, carga e licença, montada da `ingestion_run` e do `source_generated_at` dos votos). `rows_summed` não sai. **Ordem de implantação:** API antes do front: o front novo recusa (500) a resposta sem a chave `votos`.
- **Página:** "Votos nominais (no nome do candidato)" com separador de milhar; só quando válidos < nominais, "Votos nominais fora do total de válidos" (a diferença; não diz "não contados como válidos" porque `Válido (legenda)` tem "Válido" no nome) e a frase "Este site ainda não mostra por que esses votos não foram contados." (não "a fonte não informa": o TSE publica a destinação, e quem não a guarda é o polis); dois blocos de origem, "Origem da candidatura" e "Origem dos votos" (por decisão do dono, depois da revisão, para a licença da candidatura não parecer cobrir os votos). O front valida `votos`: valor fora do formato recusa a resposta inteira.
- **Ainda não validado:** a coleta real (conjunto desabilitado), `SQ_CANDIDATO` e `CD_ELEICAO` coincidindo nos dois arquivos com dado real, e o que `Anulado` e `Válido (legenda)` significam. O ADR continua rascunho até o dono promovê-lo.

## Atualização (Sessão 152, 2026-12-01): a retirada pela fonte apaga também o bruto de votos (PR #703)
- **Substitui** duas frases da Atualização da Sessão 149: "O bruto de votos não é apagado pela retirada" e a do agendador, "a candidatura reintegrada recebe os votos sem esperar o TSE mudar o arquivo" (ver o limite 1, abaixo).
- **Decisão do dono (2026-12-01):** "apagar também". `retirement.erase` (chamado por `apply` e por `apply_tombstones`) apaga, na mesma transação, as linhas brutas do conjunto de votos da mesma fonte, em todas as cargas retidas. A chave é `(CD_ELEICAO, NR_TURNO, SQ_CANDIDATO)`, **sem ano** (o bruto de votos não tem `ANO_ELEICAO`); a leniência de `int()` é a de `_raw_key`. O terceiro valor devolvido por `erase` (linhas brutas) soma os dois conjuntos. Chave de lápide malformada é ignorada (no consulta-cand ela já era inerte).
- **Limites conhecidos, aceitos pelo dono em 2026-12-01 (documentar, sem código):**
  1. **Reintegrada sem votos até o ZIP de votos mudar.** Com o hash igual ao da última execução `succeeded`, a coleta não grava nada (`ingestion.py`, `_same_as_last_load`), e o `normalize_latest` só relê a carga que já perdeu a linha. Se o TSE publica o ZIP todo dia (o CKAN diz "diária") não foi medido. A página omite os votos, nunca mostra "0".
  2. **Coleta de votos posterior pode regravar a linha de quem foi retirado** (se o ZIP de votos ainda a trouxer), e nada a apaga de novo até outra retirada ou até o `apply_tombstones`. A linha tem só ids e totais; o dano é de consistência com o ADR 0005, decisão 9. Não medido se o TSE republica votos de candidatura retirada.
  3. **Corrida entre coleta de votos e retirada, sem trava** (o ADR 0026 já admite normalizações simultâneas sem trava): se a coleta confirmar depois da varredura, a linha fica.
  4. **Conjunto de votos fixo em 2026** (`VOTES_DATASET_SLUG`, duplicado de `votes_normalization.DATASET_SLUG`, sem teste que prenda os dois) e chave sem ano: ao chegar outro ciclo (`consulta-cand-2028`), revisar. Hoje não colide, porque o `CD_ELEICAO` difere entre ciclos (não medido para o TSE reusar código).
- **Efeito do disjuntor:** `--aceitar-retiradas` agora também apaga o bruto de votos, que só volta quando o ZIP de votos mudar (limite 1).
- **Não verificado:** o disjuntor segurando também a camada de votos (sem teste); o tempo da varredura (~18,6 mil linhas por carga retida; "custo não medido").
