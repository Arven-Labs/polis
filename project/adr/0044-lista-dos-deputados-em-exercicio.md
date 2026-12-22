# 0044: Lista dos deputados em exercício (API interna): filtros por UF e partido, só quem está na lista de exercício

**Data:** 2026-12-20

**Estado:** plano aprovado pelo dono em 2026-12-20; filtros (`uf` e `partido`) e escopo (só em exercício) escolhidos por ele. Só a API interna: sem tela. Nada é público (P-16, ADR 0021, decisão 4).

## Contexto
Hoje só se chega a um deputado pelo detalhe de uma votação (`tem_perfil`) ou digitando a URL do perfil (`/internal/v1/deputados/<legislatura>-<id>/`, ADR 0015). Falta a lista, a porta de entrada dos "Perfis públicos" do PRD §15. O ADR 0022 deixou "a página e a busca de deputado" como fatia futura; esta é a primeira: só a lista, só a API.

## Decisão
1. **Escopo:** `GET /internal/v1/deputados/` (lista paginada, 50 por página, `DEPUTIES_PER_PAGE`), no molde das listas dos ADRs 0040 e 0041. Sem tela e sem senadores (outra fatia, mesmo molde).
2. **Só em exercício** (`Deputy.in_office`, ADR 0027), escolha do dono. `em_exercicio: false` quer dizer só "não consta mais na lista de exercício" (pode ser licença): essa lista não os mostra e não diz por quê. Quem saiu continua acessível pelo perfil, por id.
3. **Filtros `uf` e `partido`** (escolha do dono), combinados por E, sem diferença de caixa (`iexact`). Valor fora do padrão é 400 e nada é consultado; parâmetro presente e vazio também é 400. `uf`: 2 letras ASCII. `partido`: começa por letra, depois letras, dígitos, ponto e hífen, e espaço só entre dois caracteres (o banco guarda a sigla sem espaço nas pontas, então `PT ` daria 200 vazio), até 20 (o `max_length` da coluna). **Letra** inclui as letras do Latin-1 de U+00C0 a U+00FF (sem × e ÷): a API da Câmara publica `UNIÃO` e `MISSÃO` (achado do `security-auditor`; a 1ª versão, só ASCII, dava 400 para essa bancada). **Medido em 2026-12-20** (`GET /api/v2/deputados?itens=1000`, 513 deputados, todos da legislatura 57): 21 siglas, todas em NFC, a maior com 13 caracteres, todas aceitas pelo padrão; a medição não foi versionada. **A caixa não conta no filtro (`iexact`), o acento conta** (escolha do dono, 2026-12-20): `?partido=uniao` dá 200 com lista vazia, enquanto `UNIÃO` e `união` acham a bancada; a busca de pessoas ignora acento, esta lista não. **Entrada em NFD** (`A` + U+0303) dá 400: a fonte manda NFC. `ſ` e o Kelvin seguem recusados. **Parâmetro repetido** (`?uf=SP&uf=RJ`) é 400 (`request.GET[...]` leria o último e deixaria um valor inválido passar). Uma sigla futura com outro caractere daria 400 no filtro; só a lista de exercício de hoje foi medida (as do P-22 são dos votos de 2026). **Não copiar este padrão para os senadores:** `S/Partido` tem barra e daria 400.
4. **Item (lista explícita, ADR 0005):** `legislatura`, `id_camara`, `nome`, `partido` (`null` se vazio) e `uf`. Sem `em_exercicio` e sem `saiu_da_lista_em` (a lista só tem quem está em exercício), sem foto, e-mail nem nome civil.
5. **Ordem:** alfabética pelo nome, sem acento e sem caixa (`_alphabetical_key`), desempate por legislatura e id da Câmara. Feita em Python, porque a collation do banco é variável (ADR 0032). Custo: carrega todos os deputados do filtro (centenas) numa única consulta e fatia a página; **não escala para milhares**.
6. **`pagina`** de 1 a 9999 na forma canônica, senão 400; além da última é 200 com lista vazia. `total_paginas` conta só os filtrados. **Atribuição:** a da coleta mais recente dos deputados da página; `null` se a página é vazia.

## Alternativas
- **Todos, com `em_exercicio` no item:** descartada pelo dono; na troca de legislatura (a 58, 2027) toda a lista da 57 apareceria "fora".
- **Ordenar no banco (`ORDER BY name`):** descartada; depende da collation, e "Átila" pode cair depois de "Zeca".
- **Sem filtros, ou só `uf`:** descartadas pelo dono.
- **Busca por nome nesta rota:** descartada; é outra fatia, em rota própria, com a função de busca de `elections` (ADR 0042). (Feita na Sessão 279, ADR 0046, **sem** a função de `elections`.)

## Consequências
- Na troca de legislatura (a 58, em 2027) a carga mais recente que trouxer a 58 (só a `latest_run` tira alguém de exercício, `normalization.py:127-129`; reprocessar uma carga velha não mexe) grava os novos e tira a 57 de exercício na mesma transação (`normalization.py:125-145`, ADR 0027): a lista passa de uma para a outra, sem janela vazia no banco. Enquanto a fonte publicar a 57, a lista é a da 57. Nunca li a fonte na troca real.
- Um deputado que volta à lista volta a aparecer; quem saiu não aparece e não há aviso.
- Filtrar por texto de sigla torna o formato dela um contrato: sigla nova com caractere fora do padrão dá 400 no filtro (a lista sem filtro continua).
- **Não verificado:** a lista com dado real num navegador (a coleta de produção está desabilitada, P-24), o conjunto real de siglas, o tempo da consulta com a tabela cheia (uma consulta de ~500 linhas; não medi).

## Atualização da Sessão 276: a tela `/deputados/` (PR #1503)
O "sem tela" da decisão 1 valeu até aqui. O dono aprovou o plano e escolheu os textos, o título "Deputados em exercício" e o link "Deputados" no menu.
- A tela valida `uf` (uma das 27) e `partido` (o mesmo padrão de `_PARTY_FILTER`, unidos por um teste que lê `views.py`) antes de chamar a API; fora disso mostra um aviso e não consulta.
- Parâmetro repetido na URL da **página** usa o primeiro valor, como nas outras telas (a API recebe um só); `?pagina=` inválida vira 1.
- Item: nome com link para o perfil e "UF · partido".
- **Não verificado:** a tela num navegador (não está nas fotos do CI; só o menu foi visto, a 1280 px) e com dado real (P-24).
