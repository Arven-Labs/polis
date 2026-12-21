# 0030: API interna das votações do Senado: secreta como `participacao` e contagem calculada

**Data:** 2026-11-13

## Contexto
As votações do Senado (ADR 0029) estão no banco com dado real (Sessão 70: 87 votações, 7.047 votos), mas nada as lê. O front precisa de uma API interna (ADR 0015, decisão 2) antes da página. Dois fatos da fonte pesam no formato: nas **40 votações secretas** cada senador vem com `Votou` (participação, não posição; ADR 0029, decisão 6), e nas **47 abertas os totais da fonte são nulos**.

## Decisão
1. **Duas rotas de leitura** em `apps/legislature`: `GET /internal/v1/senado/votacoes/` (lista) e `GET /internal/v1/senado/votacoes/<codigo>/` (detalhe, código de 1 a 9 dígitos; o resto é 404 sem banco). Resposta montada campo a campo, com a atribuição da fonte, como as APIs do deputado e do senador. Não é a API pública do ADR 0013.
2. **Na votação secreta a lista sai com outra chave**: `participacao` em vez de `votos`, nunca as duas. Um cliente que não leu este ADR não consegue somar `Votou` como posição: o erro vira chave ausente, não dado errado em silêncio.
3. **`contagem_por_sigla` é calculada pelo polis** a partir dos itens, separada de `totais_da_fonte` (como vieram; nulos nas abertas). Nada é gravado: o ADR 0029, decisão 6, continua valendo.
4. **Lista com 50 por página**, da mais recente para a mais antiga (data, depois código). `?pagina=` de 1 a 4 dígitos ASCII; malformada, 0 ou repetida (PR #1492) dá 400; além da última dá 200 com a lista vazia (decisão do dono). A atribuição da lista é a da coleta mais recente entre as votações da página (nula se a página vier vazia).
5. Siglas de voto, `resultado` (`A`/`R`) e `S/Partido` saem como vêm; partido vazio sai nulo. O significado das siglas segue sem verificação; tratar na página.
6. **Emenda (Sessão 73): `tem_perfil` em cada item de `votos`/`participacao`.** Booleano: o código do parlamentar existe em `Senator` (junção por código na leitura, ADR 0029, decisão 5). Existir não quer dizer estar em exercício: quem saiu da lista tem perfil com `em_exercicio` falso. O front liga o nome ao perfil só quando é verdadeiro (12 de 93 códigos do ano não estão em `Senator`). Custo: o detalhe passa a 3 consultas (uma a mais, para os códigos com perfil, sem N+1), fixadas por teste. Campo acrescentado, nenhum removido.
7. **Emenda (Sessão 77): histórico de votos do senador, `GET /internal/v1/senadores/<codigo>/votos/?pagina=`.** Rota nova (o perfil não muda), 50 por página, da votação mais recente para a mais antiga (data, depois código), mesmas regras de página da decisão 4. Código de 1 a 9 dígitos **ASCII** (`[0-9]`, não `\d`: o `\d` do Python casa dígitos de outras escritas e eles chegariam ao banco); 404 se o código não existe em `Senator`, mesmo que tenha votado. Resposta: `senador` (`id_senado`, `nome`), `votos`, `pagina`, `total_paginas`, `atribuicao` (a da coleta mais recente entre as votações da página; nula se vazia). **A decisão 2 vale por item:** cada item traz `secreta` e **uma só** destas chaves, `voto` (aberta) ou `participacao` (secreta, `Votou`), nunca as duas; o front recusa o item que as misture. `partido` e `uf` do item são os **do momento do voto** (ADR 0029), não os do perfil. Custo: 3 consultas (senador, contagem, página com votação e atribuição num JOIN), fixadas por teste. **Fica aberto:** o plano da consulta por `senate_id` não foi medido; o `unique (voting, senate_id)` não serve a esse filtro (a coluna da frente é `voting`), e só um índice em `senate_id` resolveria se a tabela crescer.

## Alternativas
- **Secreta só com os totais, sem lista:** descartada pelo dono; perde a presença, que a fonte publica.
- **Mesma forma com a marca `secreta`:** descartada pelo dono; depende de todo cliente ler a marca, o risco que o ADR 0029 quer evitar.
- **Só os totais da fonte, sem contagem:** descartada pelo dono; a página teria de contar no front.
- **Página além da última como 404:** descartada pelo dono; 200 vazio é previsível para quem percorre as páginas num laço.

## Consequências
- O cliente trata duas formas no detalhe (`votos` ou `participacao`). É o custo de a forma errada não existir.
- **Atualização (Sessão 136, #540):** o detalhe passou a **4 consultas** com o `.exists()` de `votacao.tem_processo` (existe `SenateProcess` com o `process_id` da votação, fixado por teste). Um `Exists()` anotado na consulta da votação manteria 3 (há precedente em `views.py`, `has_votes`); ficou o `.exists()` por legibilidade, e trocar é uma linha. Detalhe em 3 consultas desde a emenda da decisão 6 (votação com execução, conjunto e fonte num JOIN; os votos; os códigos com perfil), lista em 2 (contagem e página), fixadas por teste.
- Se `contagem_por_sigla` e `totais_da_fonte` divergirem numa secreta, a divergência aparece; não é escondida.
- Reversível: só leitura, sem migração. Mudar o formato depois custa a API e a página.
- **Não validado por mim:** o significado das siglas; o uso real pela página (fatia seguinte); nada vai a público antes do P-16.
