# 0040: Lista pública das proposições da Câmara: só as que as votações citam, filtros por tipo, ano e número

**Data:** 2026-12-07

**Estado:** plano aprovado pelo dono em 2026-12-07 (as decisões abaixo eram "assumidas" no plano e foram aprovadas com ele). Implementado no PR #832 (Sessão 174). Só localhost: nada é público (P-16).

## Contexto
O PRD §15 pede "Proposições e tramitações" na Etapa 1. Hoje uma proposição da Câmara só se alcança pelo detalhe de uma votação (`/camara/proposicoes/<id>/`, ADR 0035); não há lista nem filtro. `/busca/` só acha pessoas. O que existe em `CamaraProposition` é só o que uma votação coletada cita (ADR 0033, que mediu 26.745 proposições em 2026-11-26; o ADR 0034 e a carga real de 2026-11-27 trazem 26.754, porque o arquivo cresceu): não é o universo das proposições da Câmara.

## Decisão
1. **Escopo:** `GET /internal/v1/camara/proposicoes/` e a página `/camara/proposicoes/`, no molde da lista de votações (ADR 0032). O Senado (processos) fica para o PR seguinte, com o mesmo molde.
2. **A tela diz o que a NOSSA carga tem:** "Só as proposições citadas em votações da Câmara que este site coletou; não é a lista de todas as proposições da Câmara." Não promete o universo. Se um dia as proposições forem coletadas por outro caminho, o texto muda no mesmo PR.
3. **Ordem determinística:** ano (sem ano por último, `nulls_last`), número e id da Câmara, do maior para o menor. `year` é nulo em parte das linhas (`votacoesObjetos`, ADR 0033).
4. **Filtros** `tipo` (sigla inteira, sem diferença de caixa; ASCII, começa por letra e depois letras, dígitos e hífen, até 10, o tamanho da coluna; **o conjunto real de siglas não foi medido** e o padrão é largo de propósito, para não recusar uma sigla como `SBT-A` se ela existir), `ano` (4 dígitos ASCII) e `numero` (`0` ou inteiro sem zero à esquerda, até 9 dígitos), combinados por E. **Valor fora do padrão é 400 e nada é consultado**: ignorá-lo (`?ano=24` devolvendo tudo) pareceria um filtro que funcionou. Parâmetro presente e vazio (`?tipo=`) também é 400 na API; a página, que vem de um formulário GET que manda os três campos, trata vazio como "sem filtro" e nunca o envia.
5. **A página não consulta a API com filtro inválido**: mostra um aviso só (sem dizer qual campo) e o link para limpar; a API diz o campo (`tipo inválido`, `ano inválido`, `número inválido`). As regras são as mesmas (`web/lib/api.js`, `apps/legislature/views.py`); a página tira espaço, tabulação e quebra de linha das pontas antes de validar (só ASCII; NBSP continua inválido), a API não. **Limite:** campo só de espaços (`?tipo=%20`) vira vazio e a página mostra a lista sem esse filtro e sem aviso, coerente com "vazio é sem filtro". Valor repetido (`?ano=2024&ano=abc`): a API recusa com 400 (`ano inválido`; era "usa o último" até o polis#1478), e a página usa o primeiro e só envia o validado, então nunca repete.
6. **Item sem `ementa`:** `id_camara`, `titulo`, `tipo`, `numero`, `ano`. O texto da fonte é longo e não cabe numa lista de 50 linhas; ele continua no detalhe, onde já está.
7. **50 por página** (`PROPOSITIONS_PER_PAGE`), mesma regra de página das outras listas (`?pagina=` de 1 a 9999 canônico, senão 400). A atribuição é a da coleta mais recente **das proposições da página** (filtradas), não a de toda a tabela.
8. **Consultas:** 2 (contagem e página, com `select_related`), com ou sem filtro. Fixado por teste.
9. **Sem índice novo.** A tabela tem da ordem de 27 mil linhas e o filtro é uma varredura; **não medi o tempo**. Se o CI ou o uso mostrarem lentidão, vira migração em outro PR (§4 do fluxo).
10. **Menu:** o layout ganha o link "Proposições da Câmara".
11. **A tela diz a ordem e o limite da tramitação** (achado da revisão): a ordem é a da proposição (ano e número), não a da votação, e só as **tramitações** de 2026 foram coletadas: 9.869 das 26.754 proposições têm alguma (ADR 0034, **medido no arquivo de 2026-11-27, não no banco carregado**), então cerca de 63% dos links abrem sem tramitação. A lista linka todas; o aviso está na nota, sem número, e a API não devolve `total_tramitacoes` por item (custaria uma consulta agregada a mais).

## Alternativas
- **Estender `/busca/` já com proposições:** descartada; mistura pessoas e proposições num contrato que hoje devolve só pessoas e puxa a decisão de unificar resultados. Fica para depois, usando esta lista.
- **Ignorar filtro inválido:** descartada (ver decisão 4).
- **Ementa na lista:** descartada (decisão 6).
- **Lista de todas as proposições da Câmara:** exige coleta nova, fora do escopo; a nota da tela diz o recorte.

## Consequências
- Quem procura uma proposição que nunca foi votada (ou cuja votação não foi coletada) não a acha aqui, e a tela diz isso; sem prova de cobertura além das 26.754 da carga de 2026-11-27.
- O mesmo molde serve ao Senado (`SenateProcess`, 28.355 processos medidos), com a ementa fora pelos mesmos motivos (ADR 0038, decisão 2).
- A atribuição mostra um só conjunto: `ingestion_run` é a última coleta que viu a proposição, e há dois conjuntos (`votacoes-proposicoes` e `votacoes-objetos`); uma página com itens dos dois mostra o da coleta mais nova (mesmo padrão do detalhe).
- A base tem só as votações de 2026 (os conjuntos são `*-2026`): `PL 11/2003` aparece porque uma votação de 2026 a cita, não porque há votações antigas.
- **Tempo medido na Sessão 191 (2026-12-11, VM, 30.046 proposições, um cliente, sem Next):** mediana de 30 ms na página 1 e 98 ms na última sem filtro, 5 a 17 ms com filtro; o `Sort` depois do `select_related` e antes do `LIMIT` vai para disco. A decisão 9 ("sem índice") não é afetada, porque o gargalo é a ordenação com a junção e não o filtro; mexer na view foi decisão do dono. Sessão 192 (PR #923): `.only` com as colunas que a lista e a atribuição leem; última página sem filtro 100 para 39 ms, o `Sort` ainda usa disco (9 MB). A decisão 8 (2 consultas) segue valendo.
- **Não verificado:** a lista com dado real num navegador (a coleta em produção segue desabilitada, P-24); os valores distintos de `type_acronym` e a existência de `year = 0` e `number = 0` no banco real (o `fontes/camara.md` mede `ano = 0` em proposições recentes do arquivo `proposicoes`, não nos arquivos de votações).
