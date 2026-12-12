# 0042: Atalho de busca por identificação: `PL 1234/2024` acha proposições da Câmara e processos do Senado

**Data:** 2026-12-12

**Estado:** decisões 1 a 6 aprovadas pelo dono em 2026-12-12 (escolha "A: atalho" entre atalho, busca por ementa e partidos; zero à esquerda e NBSP aceitos; campo `truncado`); a 7 (atribuição por fonte, `only`) segue o molde das listas e a aprovação do plano, sem pergunta própria. API no PR #929 (Sessão 194); a tela é o PR seguinte. Só localhost: nada é público (P-16).

## Contexto
O PRD §15 pede "Busca inicial" na Etapa 1, e `/busca/` só acha pessoas pelo nome de urna (ADR 0016). O ADR 0040 descartou "estender `/busca/` já com proposições" por misturar pessoas e proposições num contrato que devolve só pessoas, e deixou para depois. O título de uma proposição (`PL 1234/2024`) e a identificação de um processo do Senado (`PEC 1/2026`) são só sigla, número e ano, e as listas (ADR 0040 e 0041) já filtram pelos três campos: o atalho é para quem digita a identificação em vez de preencher os filtros. Busca por texto da ementa não é feita aqui (a ementa cita pessoas e a varredura de CPF, e-mail e telefone é do P-16 e do P-24).

## Decisão
1. **Rota nova** `GET /internal/v1/busca/proposicoes/?q=<texto>`, fora de `/internal/v1/busca/`, para não mexer no contrato de pessoas.
2. **Só a forma `SIGLA NÚMERO` ou `SIGLA NÚMERO/ANO`:** sigla `[A-Za-z][A-Za-z0-9.-]{0,9}`, espaço comum, número de 1 a 9 dígitos ASCII, espaços opcionais ao redor da `/`, ano de 4 dígitos. O NBSP (copiado de um site) vira espaço comum antes, em qualquer posição, e tab ou espaço nas pontas é aceito; o zero à esquerda é aceito e normalizado (`PL 01234/2024` é `PL 1234/2024`; `PL 0/0000` vira número 0 e ano 0, e o Senado recebe o ano como texto cru). Qualquer outro caractere (tab no meio, quebra de linha, outros espaços Unicode, dígito ou letra de largura total) não casa.
3. **Texto fora da forma é 200 com as listas vazias e nenhuma consulta, nunca 400.** Diverge da regra das listas ("valor fora do padrão é 400", ADR 0040 decisão 4 e ADR 0041): esta rota também recebe a consulta de uma busca de nome, e 400 viraria erro de tela para uma busca normal. Custo: a resposta não distingue "forma não reconhecida" de "a nossa carga não tem"; a tela diz a forma aceita.
4. **Câmara:** `type_acronym__iexact`, `number` e, se vier, `year`; ordem ano (sem ano por último) e id da Câmara, do maior para o menor. **Senado:** a identificação começa por `SIGLA NÚMERO/` (e `ANO` se vier), sem diferença de caixa; ordem data de apresentação e código, do maior para o menor. A barra impede `PL 1` de casar `PL 12/2024`; a sigla é inteira porque o número vem depois dela.
5. **O ano do Senado aqui é o do TEXTO da identificação**, não o da data de apresentação (que é o do filtro `ano` da lista, ADR 0041). Isso torna o formato da identificação um contrato também aqui, o que o ADR 0041 evitou para os filtros da lista (alternativa descartada lá); a medição do formato cobre só `?ano=2026` (3.467 itens), e o banco carregado não foi medido.
6. **Até 20 por fonte; `proposicoes_truncado` e `processos_truncado` dizem se havia mais** (consulta-se 21 e corta-se em 20). `REQ N/AAAA - <ente>` tem um item por ente, então um número pode passar de 20. Sem paginação.
7. **Sem ementa**, só as chaves das listas; atribuição por fonte (`atribuicao_das_proposicoes`, `atribuicao_dos_processos`, nula sem resultado), a da coleta mais recente entre os itens MOSTRADOS da fonte (depois do corte em 20). `only` com as colunas da resposta e da atribuição; no máximo 2 consultas, nenhuma se o texto não tem a forma.
8. **Tela (`/busca/`, PR 2).** O front só chama a rota quando a consulta parece `SIGLA`, espaço e dígito (`pareceIdentificacao`, mais frouxo que o regex da API de propósito: a API decide; um falso positivo custa uma chamada que volta vazia, como `PL<tab>100`, que o front aceita e a API não). A seção "Proposições e processos" vem antes das pessoas. **Decisões do dono:** (a) a falha do atalho (`ErroDaApi`: 500, tempo, formato, 404) NÃO derruba a busca de pessoas: a página sai com as pessoas e uma nota (sem pessoas, a nota diz para tentar de novo, e a mensagem antiga "Nenhuma pessoa encontrada. Digite pelo menos 2 letras…" continua abaixo, limite conhecido); erro que não é `ErroDaApi` e falha da busca de pessoas continuam 500; (b) se o atalho voltou vazio e há pessoas ("Maria 2"), a seção some; sem pessoas, ela fica com a mensagem de ausência e as formas aceitas. O texto de ausência diz "nos dados coletados", não "não existe": a API devolve vazio também para forma que não reconhece (`MPV 2167-53/2001`, número de 10 dígitos).

## Alternativas
- **Unificar com `/busca/` (pessoas e proposições num resultado):** descartada (ADR 0040), muda o contrato de pessoas.
- **400 para texto fora da forma:** descartada (decisão 3).
- **Busca por texto da ementa:** fora de escopo (P-16, P-24), exige migração e índice.
- **Número canônico, sem zero à esquerda (como os filtros das listas):** descartada pelo dono; quem digita ou cola espera achar.

## Consequências
- **Não acha** os ~40 processos "tramitando" sem `SIGLA N/ANO` no começo (só `MPV 2167-53/2001` foi visto, ADR 0041), nem `MPV 2167-53/2001` por `MPV 2167`: a identificação com sufixo depois do número e antes da barra não casa. As siglas `RELA*` do Senado ficam fora (asterisco). Não medido no banco real do dono.
- Sem índice: `UPPER(coluna)` e `LIKE` fazem varredura; com ~30 mil proposições são milissegundos (ADR 0040, Sessão 191), mas o custo cresce com as linhas, e a rota não tem limite de taxa (a proteção é do front ou do Caddy, que hoje bloqueia `/internal/*`).
- Nome com número ("Silva 2") chama a rota à toa e, se a rota estiver lenta, a página espera a mais lenta das duas chamadas (até o tempo limite de 5 s do front). Sem limite de taxa na rota.
- O formulário e o título ainda dizem "Buscar pessoas"/"Nome de urna": quem não sabe do atalho só o descobre ao digitar a forma. Não mudado aqui (testes existentes fixam o h1).
- Proposição da Câmara sem `year` (votacoesObjetos) não casa por `PL 100/2024`; se o título dessas linhas traz o ano, a busca com ano não as acha. Não medido.
- Ao mudar a regra, atualizar este ADR e o texto da tela no mesmo PR.
