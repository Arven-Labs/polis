# 0048: Aviso de coluna nova na fonte

**Data:** 2026-12-26

**Estado:** aceito pelo dono em 2026-12-26 (Sessão 301).

## Contexto
A coleta ignora o que não está na allowlist (ADR 0005) e gravava os nomes em `IngestionRun.dropped_columns`, que nada lia. Uma fonte podia passar a publicar dado novo sem o dono saber.

## Decisão
1. **Estado no conjunto:** `Dataset.seen_dropped_columns` (nulo: sem linha de base) e `new_dropped_columns` (pendentes), migração `0019`.
2. **Quem registra:** só a carga que lê o arquivo e dá certo, na mesma transação. Carga pulada (arquivo igual) ou que falha não registra. Arquivo sem linhas é recusado como `schema` desde a Sessão 337 (P-55, Atualização abaixo), e num ZIP o item sem linhas não entrega nomes (P-54).
3. **Linha de base:** as colunas ignoradas da última carga anterior concluída e com linhas lidas; sem nenhuma, as da própria carga.
4. **"Nova":** nunca vista pelo conjunto. A comparação não é com a carga anterior, porque chave opcional de JSON some e volta. Nomes são comparados já cortados em 100 caracteres, que é o que o banco guarda.
5. **Webhook:** linha `NOTA <fonte>/<conjunto>: a fonte trouxe colunas que a coleta ignora: a, b`, em mensagem separada dos alertas, para uma recusa não segurar alerta. Até 10 nomes por conjunto a cada volta, depois ` e mais N`; os outros saem nas voltas seguintes. Cada nome passa por `safe_detail`.
6. **Admin:** coluna "colunas novas na fonte" e ação "Marcar colunas novas como vistas" (permissão de alterar).
7. **O que tira a pendência:** a entrega, a ação no admin, ou uma carga lida que encontre a coluna na allowlist. Sem `ALERT_WEBHOOK_URL`, só as duas últimas.

## Alternativas descartadas
- **Só no painel, comparando as duas últimas execuções:** a marca sumiria na carga seguinte.
- **Uma mensagem só com os alertas:** nomes vêm da fonte e podiam estourar o limite do webhook, segurando os alertas.
- **Marcar como vistas também as cortadas:** os nomes não apareceriam em lugar nenhum como novos.

## Consequências e limites
- **Aplique a migração `0019` antes de subir o código:** sem ela o `collect_due` falha inteiro.
- **Nota grande demais:** as notas de todos os conjuntos vão numa mensagem só. Se o webhook a recusar pelo tamanho, nenhuma sai e a tentativa se repete a cada minuto; a ação no admin destrava. O limite do webhook real não foi medido.
- **Rajada:** uma fonte que passe a publicar milhares de nomes gera uma mensagem por minuto e pode gastar a cota do webhook, que os alertas e o aviso do backup também usam. A ação no admin para a rajada. O dono escolheu só documentar.
- **Listas sem teto:** `seen` e `new` crescem com o que a fonte publicar (cada carga de ZIP ou JSON traz no máximo 100.000 caracteres de nomes distintos: ZIP desde a Sessão 308, JSON desde a Sessão 328, PR #1920, ADR 0039; o acumulado entre cargas segue sem teto).
- **Dado pessoal em nome de coluna:** se uma fonte usar nome ou CPF como chave, ele vai ao webhook (antes ficava só na execução). Hipótese; não visto em dado real.
- **A ação do admin** marca o que está no banco no momento do clique, não o que a página mostrou, e não grava registro do que marcou.
- **Base pela última carga:** chave opcional que faltou justamente nela sai uma vez como nova.
- **O que o aviso não vê:** `senado/senadores-identidade` monta a linha com chaves fixas; em `senado/informes`, todo nome fora do padrão vira `?_nome_invalido` e o segundo não avisa. Ali o nome novo leva `?` na frente, então pôr a coluna na allowlist não o tira da pendência.
- **Entre a allowlist e a carga seguinte** a coluna ainda aparece como nova.
- **Ordem das travas:** a carga trava o conjunto antes de apagar o bruto, a mesma ordem da normalização de identidade. O teste confere a ordem das consultas; o deadlock não foi reproduzido. A trava de linha em si não tem teste.
- ~~**Anterior a esta decisão, não corrigido:** nome com caractere NUL numa carga que falha ainda quebra o fechamento da execução.~~ Corrigido no PR #1740 (P-33), ver abaixo.

## Atualização (Sessão 302, 2026-12-26): NUL em nome de coluna
O PostgreSQL recusa NUL em texto. **Decisão do dono:** o NUL vira `?` no nome da coluna ignorada, nos dois usos (execução e estado do conjunto), em `_storable_names` (`apps/sources/ingestion.py`). Descartadas: recusar o arquivo como erro de esquema (o conjunto pararia por uma coluna que nem é usada) e limpar só na carga que falha (a carga boa seguiria terminando como `other`).

- **Muda a carga boa:** um arquivo com NUL no nome de uma coluna ignorada antes terminava `failed`/`other`; agora carrega.
- **O nome gravado difere do da fonte:** não ponha um nome com `?` na allowlist sem conferir o arquivo. Se o nome real tiver NUL, toda carga seguinte falha com `schema` (coluna ausente), e o nome real não pode ser cadastrado. Use "Marcar colunas novas como vistas" (por leitura, não testado).
- **Colisão:** `ex\0tra` e `ex?tra` viram um nome só; se `ex?tra` já foi vista, a outra não gera aviso.
- **Fora desta correção:** o ETag da resposta também escapava do `ingest` (P-34, corrigido na Sessão 303, abaixo).

## Atualização (Sessão 303, 2026-12-27): ETag que o banco recusa
**Decisão do dono:** o `ETag` (ADR 0007, decisão 4) com NUL ou acima do tamanho do campo é gravado vazio, em `_storable_etag` (`apps/sources/ingestion.py`). Descartadas: cortar em 200 (não resolve o NUL e guarda um valor que a fonte não mandou) e proteger o `_close` inteiro (pede decidir como registrar a falha de gravação).

- **Vazio passa a ter dois sentidos:** a fonte não mandou, ou mandou um valor que não cabe. Não há log que os separe. Nenhum código relê o campo.
- **Só o ETag:** o `_close` continua fora de `try` (P-35 no `PENDING.md`).

## Atualização (Sessão 320, 2026-12-29): carga que falha não grava nomes (P-53)
**Decisão do dono:** `IngestionRun.dropped_columns` só é gravado quando a carga não tem erro. Num arquivo corrompido ou com o cabeçalho colado na 1ª linha, um "nome de coluna" pode ser o valor de uma linha (ADR 0005, decisão 1). Descartado omitir só no erro de formato: o CSV sem CRC falha como `malformed_row` e continuava gravando.

- **Lista vazia numa execução que falhou** não diz se havia colunas fora da allowlist. Nenhum código lê o campo de execução que falhou; só o admin o mostra.
- **Não limpa o passado** e não alcança a carga que dá certo (P-54).

## Atualização (Sessão 321, 2026-12-29): a carga que dá certo (P-54)
**Decisão do dono:** os leitores de CSV recusam cabeçalho que ocupe mais de uma linha física (`schema`, `<item>: cabeçalho em mais de uma linha.`) e nomes de coluna de arquivo sem linhas não são registrados. Num ZIP a conta é por item (decisão da sessão, aprovada no plano). Antes de decidir, medido nos 8 conjuntos CSV do catálogo: os 64 arquivos (29 + 29 do TSE, 6 da Câmara) têm cabeçalho de uma linha e linhas de dados.

- **Coluna nova em arquivo ainda sem linhas** só é vista quando chegar a primeira; a linha de base e a limpeza da pendência pela allowlist (decisão 7) também esperam.
- **Fonte que passe a publicar cabeçalho multilinha** fica parada, com alerta, até o código mudar. Aspas que não fecham em 100 linhas saem com o texto do teto de registro (ADR 0039).
- **P-55:** a única linha engolida pelo cabeçalho (0 linhas) foi resolvida na Sessão 337; linhas coladas em padrão regular que viram nome de coluna foram mantidas como limite conhecido na Sessão 338 (Atualizações abaixo).

## Atualização (Sessão 337, 2026-12-31): carga sem linhas (P-55)
**Decisão do dono (por delegação, Sessão 337, PR #1984):** a carga cujo leitor chega a 0 linhas de dados (cabeçalho/layout válido e nenhuma linha) falha como `schema`, com o detalhe `a carga não tem linhas de dados.`. Erros anteriores de layout/JSON mantêm o detalhe do próprio leitor; `zip_csv_sum` (`_BRASIL` só com cabeçalho) mantém `o item _BRASIL.csv não tem linhas de dados.`. Em `senado/informes` com menos de 10 processos e 0 informes, a coleta grava `{"dados": []}` e a ingestão aplica esta mensagem; nos casos em que a coleta já recusava (sem a chave ou com 10 ou mais processos), a mensagem é a da coleta. Motivo: o CSV cujo cabeçalho engole a única linha (ou o arquivo só com cabeçalho) fechava `succeeded` com 0 linhas, e o painel mostrava "Em dia" (P-55(2); o mesmo risco apontado no ADR 0037 para informes).

- **Não muda:** carga pulada por arquivo igual continua `succeeded` com 0 linhas (ADR 0008, decisão 6); a normalização não lê carga de 0 linhas; nenhum texto de tela. Uma execução `succeeded` de 0 linhas antiga **sem nenhuma carga anterior com linhas do mesmo SHA** não faz a carga nova pular: o arquivo é relido e recusado; o pulo legítimo de arquivo igual continua quando existe carga anterior com linhas do mesmo SHA.
- **Consequência:** fonte que publique legitimamente um arquivo com 0 linhas (ex.: virada do ano) fica `failed`/`schema`, com alerta, até publicar linhas ou o dono rever a decisão. Os 64 CSV do catálogo medidos na Sessão 321 tinham linhas; os conjuntos JSON reais não foram remedidos com esta regra.
- **Limites:** a recusa acontece na ingestão, depois de o leitor terminar e o arquivo ser baixado; os leitores sozinhos continuam devolvendo zero linhas (`rows_read == 0`), e quem consome precisa olhar o contador (a ingestão agora olha). Em ZIP com vários itens, basta um item com linha para a carga passar; um item só com cabeçalho não recusa a carga inteira. A mensagem nova não cita fonte nem item.
- ~~**P-55(1) segue aberto:** linhas coladas em padrão regular ainda viram nome de coluna.~~ **Encerrado na Sessão 338 como limite conhecido** (Atualização abaixo).
- **Verificação:** vermelha `652ac3a` (`Tests`: 10 falharam, 4.643 passaram); verde `a78919a` e `9a23468` (6 workflows `success` cada); `security-auditor` e `adversarial-reviewer` em `a78919a` sem crítico/alto/médio (o auditor só listou como baixa o limite de item vazio em ZIP com vários itens, já documentado aqui; o adversarial apontou `SESSIONS.md` e ajustes de redação/docstrings/teste, aplicados em `9a23468`, delta só doc/comentário/teste); 4 mutações (base `9a23468`, PRs #1985–#1988, fechadas): m01 checagem nunca dispara (10 testes), m02 restrita a ZIP/CSV (2 JSON), m03 texto muda (9), m04 `_same_as_last_load` volta a pular execução antiga de 0 linhas (1); nenhuma sobrevivente, em `Tests` e `Compose`.

## Atualização (Sessão 338, 2026-12-31): P-55(1) mantido como limite conhecido
**Decisão do dono (por delegação, Sessão 338):** não filtrar nome de coluna pelo conteúdo. Um CSV quebrado na origem com linhas coladas em padrão regular (ex.: todas as linhas coladas de duas em duas) e corpo da mesma largura continua terminando `succeeded` e registrando o valor como nome de coluna ignorada, que pode ir ao aviso de coluna nova como qualquer coluna nova. Pela estrutura o arquivo é igual a uma coluna nova, e filtrar pelo conteúdo do nome arriscaria recusar uma coluna legítima. Descartado: filtrar pelo conteúdo. Nada no código mudou; a decisão encerra o P-55 (a parte (2), carga sem linhas, foi resolvida na Sessão 337).
