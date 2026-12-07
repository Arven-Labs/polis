# 0040: Lista pública das proposições da Câmara: só as que as votações citam, filtros por tipo, ano e número

**Data:** 2026-12-07

**Estado:** plano aprovado pelo dono em 2026-12-07 (as decisões abaixo eram "assumidas" no plano e foram aprovadas com ele). Implementado no PR #832 (Sessão 174). Só localhost: nada é público (P-16).

## Contexto
O PRD §15 pede "Proposições e tramitações" na Etapa 1. Hoje uma proposição da Câmara só se alcança pelo detalhe de uma votação (`/camara/proposicoes/<id>/`, ADR 0035); não há lista nem filtro. `/busca/` só acha pessoas. O que existe em `CamaraProposition` é só o que uma votação coletada cita (ADR 0033; 26.754 proposições medidas em 2026-11-26, ADR 0034): não é o universo das proposições da Câmara.

## Decisão
1. **Escopo:** `GET /internal/v1/camara/proposicoes/` e a página `/camara/proposicoes/`, no molde da lista de votações (ADR 0032). O Senado (processos) fica para o PR seguinte, com o mesmo molde.
2. **A tela diz o que a NOSSA carga tem:** "Só as proposições citadas em votações da Câmara que este site coletou; não é a lista de todas as proposições da Câmara." Não promete o universo. Se um dia as proposições forem coletadas por outro caminho, o texto muda no mesmo PR.
3. **Ordem determinística:** ano (sem ano por último, `nulls_last`), número e id da Câmara, do maior para o menor. `year` é nulo em parte das linhas (`votacoesObjetos`, ADR 0033).
4. **Filtros** `tipo` (sigla inteira, só letras ASCII, até 10, sem diferença de caixa), `ano` (4 dígitos ASCII) e `numero` (`0` ou inteiro sem zero à esquerda, até 9 dígitos), combinados por E. **Valor fora do padrão é 400 e nada é consultado**: ignorá-lo (`?ano=24` devolvendo tudo) pareceria um filtro que funcionou. Parâmetro presente e vazio (`?tipo=`) também é 400 na API; a página, que vem de um formulário GET que manda os três campos, trata vazio como "sem filtro" e nunca o envia.
5. **A página não consulta a API com filtro inválido**: mostra o aviso e o link para limpar. Texto de erro e regras são as mesmas da API (`web/lib/api.js`, `apps/legislature/views.py`).
6. **Item sem `ementa`:** `id_camara`, `titulo`, `tipo`, `numero`, `ano`. O texto da fonte é longo, pode citar pessoas (ADR 0033) e não cabe numa lista de 50 linhas; ele continua no detalhe.
7. **50 por página** (`PROPOSITIONS_PER_PAGE`), mesma regra de página das outras listas (`?pagina=` de 1 a 9999 canônico, senão 400). A atribuição é a da coleta mais recente **das proposições da página** (filtradas), não a de toda a tabela.
8. **Consultas:** 2 (contagem e página, com `select_related`), com ou sem filtro. Fixado por teste.
9. **Sem índice novo.** A tabela tem da ordem de 27 mil linhas e o filtro é uma varredura; **não medi o tempo**. Se o CI ou o uso mostrarem lentidão, vira migração em outro PR (§4 do fluxo).
10. **Menu:** o layout ganha o link "Proposições da Câmara".

## Alternativas
- **Estender `/busca/` já com proposições:** descartada; mistura pessoas e proposições num contrato que hoje devolve só pessoas e puxa a decisão de unificar resultados. Fica para depois, usando esta lista.
- **Ignorar filtro inválido:** descartada (ver decisão 4).
- **Ementa na lista:** descartada (decisão 6).
- **Lista de todas as proposições da Câmara:** exige coleta nova, fora do escopo; a nota da tela diz o recorte.

## Consequências
- Quem procura uma proposição que nunca foi votada (ou cuja votação não foi coletada) não a acha aqui, e a tela diz isso; sem prova de cobertura além das 26.754 medidas em 2026-11-26.
- O mesmo molde serve ao Senado (`SenateProcess`, 28.355 processos medidos), com a ementa fora pelos mesmos motivos (ADR 0038, decisão 2).
- **Não verificado:** tempo da consulta sem índice; a lista com dado real num navegador (a coleta em produção segue desabilitada, P-24).
