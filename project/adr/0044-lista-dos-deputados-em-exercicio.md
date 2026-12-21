# 0044: Lista dos deputados em exercício (API interna): filtros por UF e partido, só quem está na lista de exercício

**Data:** 2026-12-20

**Estado:** plano aprovado pelo dono em 2026-12-20; filtros (`uf` e `partido`) e escopo (só em exercício) escolhidos por ele. Só a API interna: sem tela. Nada é público (P-16, ADR 0021, decisão 4).

## Contexto
Hoje só se chega a um deputado pelo detalhe de uma votação (`tem_perfil`) ou digitando a URL do perfil (`/internal/v1/deputados/<legislatura>-<id>/`, ADR 0015). Falta a lista, a porta de entrada dos "Perfis públicos" do PRD §15. O ADR 0022 deixou "a página e a busca de deputado" como fatia futura; esta é a primeira: só a lista, só a API.

## Decisão
1. **Escopo:** `GET /internal/v1/deputados/` (lista paginada, 50 por página, `DEPUTIES_PER_PAGE`), no molde das listas dos ADRs 0040 e 0041. Sem tela e sem senadores (outra fatia, mesmo molde).
2. **Só em exercício** (`Deputy.in_office`, ADR 0027), escolha do dono. `em_exercicio: false` quer dizer só "não consta mais na lista de exercício" (pode ser licença): essa lista não os mostra e não diz por quê. Quem saiu continua acessível pelo perfil, por id.
3. **Filtros `uf` e `partido`** (escolha do dono), combinados por E, sem diferença de caixa (`iexact`). Valor fora do padrão é 400 e nada é consultado; parâmetro presente e vazio também é 400. `uf`: 2 letras ASCII. `partido`: ASCII, começa por letra, depois letras, dígitos, espaço, ponto e hífen, até 20 (o `max_length` da coluna). **O conjunto real de siglas não foi medido**; o padrão é largo de propósito, e uma sigla fora dele (por exemplo com acento) daria 400.
4. **Item (lista explícita, ADR 0005):** `legislatura`, `id_camara`, `nome`, `partido` (`null` se vazio) e `uf`. Sem `em_exercicio` e sem `saiu_da_lista_em` (a lista só tem quem está em exercício), sem foto, e-mail nem nome civil.
5. **Ordem:** alfabética pelo nome, sem acento e sem caixa (`_alphabetical_key`), desempate por legislatura e id da Câmara. Feita em Python, porque a collation do banco é variável (ADR 0032). Custo: carrega todos os deputados do filtro (centenas) numa única consulta e fatia a página; **não escala para milhares**.
6. **`pagina`** de 1 a 9999 na forma canônica, senão 400; além da última é 200 com lista vazia. `total_paginas` conta só os filtrados. **Atribuição:** a da coleta mais recente dos deputados da página; `null` se a página é vazia.

## Alternativas
- **Todos, com `em_exercicio` no item:** descartada pelo dono; na troca de legislatura (a 58, 2027) toda a lista da 57 apareceria "fora".
- **Ordenar no banco (`ORDER BY name`):** descartada; depende da collation, e "Átila" pode cair depois de "Zeca".
- **Sem filtros, ou só `uf`:** descartadas pelo dono.
- **Busca por nome nesta rota:** descartada; é outra fatia, em rota própria, com a função de busca de `elections` (ADR 0042).

## Consequências
- Na troca de legislatura (a 58, em 2027) todos da 57 saem de exercício (ADR 0027) e a lista fica vazia até a coleta nova: é o comportamento correto, mas visível.
- Um deputado que volta à lista volta a aparecer; quem saiu não aparece e não há aviso.
- Filtrar por texto de sigla torna o formato dela um contrato: sigla nova com caractere fora do padrão dá 400 no filtro (a lista sem filtro continua).
- **Não verificado:** a lista com dado real num navegador (a coleta de produção está desabilitada, P-24), o conjunto real de siglas, o tempo da consulta com a tabela cheia (uma consulta de ~500 linhas; não medi).
