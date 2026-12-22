# 0045: Lista dos senadores em exercício (API interna): no molde da lista de deputados, com o padrão de partido que aceita `S/Partido`

**Data:** 2026-12-21

**Estado:** plano aprovado pelo dono em 2026-12-21 (a fatia B do P-30 e o ADR foram escolhas dele). Só a API interna: sem tela. Nada é público (P-16, ADR 0021, decisão 4).

## Contexto
O ADR 0044 entregou a lista dos deputados em exercício. Falta a do Senado: hoje um senador só se alcança pelo perfil (`/internal/v1/senadores/<id>/`, ADR 0028), por id. A tabela `Senator` guarda a lista atual do Senado (81 senadores na 1ª coleta), com `in_office` e `left_list_at` (ADR 0027).

## Decisão
1. **Escopo:** `GET /internal/v1/senadores/?uf=&partido=&pagina=`, no molde do ADR 0044: 50 por página (`SENATORS_PER_PAGE`), só quem está em exercício (`in_office`), filtros `uf` e `partido` combinados por E, sem diferença de caixa (`iexact`); **o acento conta** (`uniao` não acha `UNIÃO`), como na lista de deputados. Valor fora do padrão, vazio ou repetido é 400, e nada é consultado. Uma consulta.
2. **Item (lista explícita, ADR 0005):** `id_senado`, `nome`, `partido` (`null` se vazio) e `uf`. **Sem `legislatura`:** a chave do `Senator` é só o código do Senado e o mandato atravessa duas legislaturas (ADR 0028). Sem `em_exercicio` nem `saiu_da_lista_em`.
3. **Ordem:** alfabética pelo nome, sem acento e sem caixa (`_alphabetical_key`), desempate por `senate_id`; em Python, porque a collation do banco é variável (ADR 0032). Atribuição: a da coleta mais recente dos senadores da página; `null` se a página é vazia.
4. **`partido` tem padrão próprio, não o da lista de deputados.** A fonte do Senado usa o texto `S/Partido` para quem não tem partido (`fontes/senado.md:195`). **Medido em 2026-12-21** (`GET /dadosabertos/senador/lista/atual`, 81 senadores): 14 siglas, a maior com 12 caracteres, todas em NFC: AVANTE, MDB, NOVO, PDT, PL, PODE, PP, PSB, PSD, PSDB, PT, REPUBLICANOS, `S/Partido` e `UNIÃO`; todas passam no padrão. O padrão: as letras do Latin-1 (U+00C0 a U+00FF, sem × e ÷), dígitos, ponto e hífen, espaço só entre dois caracteres, **no máximo UMA barra entre dois trechos não vazios**, até 20 caracteres no total (a coluna). Cada trecho começa por letra (`S/1` e `S/.` dão 400, escolha por segurança: a fonte só mostrou `S/Partido`), e o teto de 20 vale para o total, com a barra. `S//Partido`, `S/`, `/Partido`, `S /Partido`, `S/ Partido`, `A/B/C` e 21 caracteres com barra dão 400. O desvio de forma contra o plano: o teto é um lookahead `(?=.{1,20}\Z)` e não `{0,19}` por trecho; sem barra, os dois aceitam o mesmo (força bruta até 5 caracteres e nos limites 19, 20 e 21, sem divergência). A medição não foi versionada, e o teste das 14 siglas fixa a lista escrita à mão, não a fonte.
5. **Copiar o molde, não extrair função:** são dois usos com chaves diferentes (`legislature_id` e `camara_id` contra `senate_id`); a mesma conta do ADR 0041. Um 3º uso muda a conta.

## Alternativas
- **Generalizar o padrão de partido da lista de deputados para aceitar `/`:** descartada; mudaria uma rota que já está na `main` sem decisão e abriria `PT/X` lá.
- **Função genérica para as duas listas:** descartada (decisão 5).
- **Todos, com `em_exercicio`:** descartada, como no ADR 0044.

## Consequências
- Uma sigla futura com outro caractere (por exemplo uma segunda barra) dá 400 no filtro; a lista sem filtro continua.
- Só o VALOR de um filtro é validado: um nome de parâmetro errado (`?partdo=PT`) é ignorado e devolve a lista inteira com 200, como na lista de deputados. A tela futura não pode ler "200 com todos" como "filtro aplicado".
- Quem tem `em_exercicio=false` (licença, titular de volta) não aparece; a lista não diz o motivo.
- A ordenação carrega todos os senadores do filtro (81 hoje); não escala para milhares.
- **Não verificado:** a lista com dado real num navegador (a coleta de produção está desabilitada, P-24); o locale do banco de produção (com ctype `C`, `?partido=união` daria lista vazia); o tempo com a tabela cheia (81 linhas, não medi); as siglas de outro dia.

## Atualização da Sessão 278: a tela `/senado/senadores/` (PR #1518)
O "sem tela" valeu até aqui. O dono aprovou o plano e escolheu textos, título e o link "Senadores" no menu.
- A tela valida `uf` (uma das 27) e `partido` (o mesmo padrão de `_SENATE_PARTY_FILTER`, unidos por um teste que lê `views.py`) antes de chamar a API.
- **"Sem partido" digitado vale como `S/Partido`** (escolha do dono), sem diferença de caixa e só o texto exato. Limite: `S/ Partido`, `Sem  partido` (dois espaços) e tabulação caem no aviso de filtro inválido.
- O front aceita código de senador de até 9 dígitos, como a rota do perfil; a coleta aceita até 10. Um código de 10 dígitos daria 500 na página da lista que o trouxesse; o tamanho dos códigos reais não foi medido.
- Com 7 links, o vão do menu passou a 0.4rem (escolha do dono): com 0.5rem o botão "Fundo escuro" quebrava a linha no tema claro.
- **Não verificado:** a tela num navegador (não está nas fotos do CI) e com dado real (P-24).
