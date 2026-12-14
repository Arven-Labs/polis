# 0014: Identidade, linguagem da marca e domínio (P-17)

**Data:** 2026-11-08

## Contexto
O ADR 0001 escolheu o nome **polis** e aceitou o risco do homônimo `pol.is` (plataforma de deliberação pública), deixando identidade visual, linguagem da marca e domínio em aberto. O PRD §4 fixa neutralidade, acessibilidade e independência como princípios; para uma plataforma de transparência sobre política, cor, símbolo e tom de texto podem sugerir lado e portanto são decisões de produto, não só estéticas.

## Decisão
1. **Nome com descritor.** "polis" aparece sempre acompanhado de uma descrição ("transparência e inteligência cívica", do título do PRD) no título das páginas, no rodapé, na página inicial e nos metadados de busca. O descritor e o domínio diferenciam do `pol.is`; o nome não muda (ADR 0001 mantido).
2. **Linguagem da marca:** português do Brasil simples, sem juridiquês e sem adjetivos valorativos sobre pessoas ou partidos. Fato, alegação, opinião e interpretação aparecem separados (PRD §4); texto gerado por IA, quando existir, é rotulado como tal.
3. **Neutralidade visual:** a marca não usa cores nem símbolos associados a partidos, campanhas ou à bandeira nacional como identidade (paleta sóbria e neutra). Nenhum partido ou candidato recebe cor própria na interface por padrão; qualquer uso da cor de um partido (por exemplo, em gráficos) é opcional, sempre acompanhado de rótulo textual, e não é o padrão.
4. **Domínio:** critérios agora, compra na implantação (ADR 0011). Preferir um domínio sob `.br` (Registro.br), que contenha "polis" e não seja confundível com `pol.is`. **Disponibilidade, elegibilidade do tipo de domínio e a compra não foram verificadas** e são do dono, no momento de implantar. Nenhum domínio é comprado por este ADR.
5. **Logotipo e paleta concretos** ficam como trabalho de design futuro, restritos por esta decisão; não bloqueiam a Etapa 1.

## Alternativas
- **Renomear agora:** evitaria a confusão com `pol.is`, mas custa ajustar repositório, documentos e links e reabre o ADR 0001; descartada.
- **Adiar a decisão de marca até abrir ao público:** descartada para a neutralidade visual e a linguagem, que orientam as telas desde o início; o que se adia é só o logotipo, a paleta e o domínio.
- **Escolher e comprar o domínio agora:** desnecessário antes da implantação e dependente de disponibilidade que não verifiquei.

## Consequências
- Telas e textos da Etapa 1 já nascem com tom e paleta neutros, o que evita retrabalho.
- Risco de confusão com `pol.is` continua; o descritor mitiga, não elimina.
- Registro de marca (INPI) e disputa de nome não foram avaliados e seriam pergunta jurídica (P-16), fora deste ADR.
- Fica aberto: logotipo e paleta concretos, e a compra do domínio na implantação.

## Atualização (Sessão 200, 2026-12-12): tipografia (P-28, decisões 1 e 2; decisão do dono)
A decisão 5 restringe "logotipo e paleta concretos"; **tipografia não estava dita**. Esta atualização a decide e não toca a paleta nem o logotipo (seguem abertos). Origem: `project/design/brief-2026-12-12.md` (proposta do agente `designer`, sem ver tela).

1. **Duas vozes.** Dado, rótulo, título e navegação: **Atkinson Hyperlegible Next** (sans; desenhada para separar `I`/`l`/`1` e `O`/`0`, o que importa em códigos como `2613731-65`). Frase escrita pelo polis (notas, avisos): **Source Serif 4**. Quem aplica a serifa e em quais seletores é a tarefa 3 do brief, com revisão do dono na tela; este ADR só escolhe as famílias.
2. **Servidas pelo próprio site**, sem CDN de terceiros (um CDN de fonte enviaria o IP de quem visita; ADR 0005). Arquivos `.woff2` versionados em `web/app/fontes/` com o `OFL.txt` ao lado, **sem dependência nova no `package.json`** (decisão do dono, 2026-12-12, no lugar de `@fontsource/*`). Atualização é manual, por PR.
3. **Fonte do arquivo, versão e hash (medidos na VM em 2026-12-12; o CI do PR de código os confere):**

| Fonte | Arquivo | Origem | Bytes | SHA-256 |
|---|---|---|---|---|
| Atkinson Hyperlegible Next, variável `wght` 200 a 800 | `AtkinsonHyperlegibleNext[wght].woff2` | `googlefonts/atkinson-hyperlegible-next`, `fonts/webfonts/`, commit `7925f50` | 48.188 | `abde1ad5cf78b9ac575ef90d991f2e9101eb0b3b6668bde9a00e2e1e27d99afd` |
| Source Serif 4, Regular (texto) | `SourceSerif4-Regular.ttf.woff2` | `adobe-fonts/source-serif`, release `4.005R` (objeto da tag `2823e99`), zip `source-serif-4.005_WOFF2.zip` (`af10e80dcd2296748b04cb9917db9f7ba0ae65101165fd2f0c16b9812d9abd28`), pasta `TTF/` | 76.260 | `6b053e98f0838afe81f3e784727be4583a7c13bb42f198dc5202ecffee0aaee0` |
| `OFL.txt` da Atkinson | `OFL.txt` | mesmo repo | | `aca6a428580965d2297d1b718042dd427c2a9443ece3b0d02d758e161e0c4030` |
| `LICENSE.md` da Source Serif (OFL 1.1) | `OFL.txt` no repo do polis | `adobe-fonts/source-serif`, `LICENSE.md` **da branch `release` (commit `6e2784a`, 2023-08-23), não da tag `4.005R`** (a da tag tem 4.492 bytes e difere só por um espaço no fim da linha 21; o texto da licença é o mesmo; achado do `security-auditor`, PR das fontes) | | `c21d7293d87b6d7ab1d0229a2f55b77f33a7613a6a4e66f6693d68d7d8d09464` |

4. **Licença (lida no texto dos dois arquivos de licença e no `name` das fontes):** as duas são SIL OFL 1.1. **Atkinson: sem "Reserved Font Name"** na linha de copyright. **Source Serif: tem RFN "Source"** (a linha 1 do `LICENSE.md`, "with Reserved Font Name ‘Source’", e o `name` ID 0 da fonte; a outra linha com o termo é a definição genérica da própria OFL, que também está na da Atkinson. A mesma linha 1 diz que "Source" é marca registrada da Adobe: a OFL não dá direito de marca, e distribuir o arquivo sem modificação, com o nome original, é o uso previsto). Consequência: **a Source Serif entra exatamente como o release a distribui, sem subset, sem conversão e sem renomear** (cortar glifos ou re-gerar o arquivo seria "versão modificada", que não pode usar o nome reservado). A Atkinson também entra sem modificar, por simplicidade. Não consultei advogado; é leitura da OFL, não parecer.
5. **Medido nos arquivos (`fontTools` 4.69.1, venv descartável; as features listadas são as do `GSUB`, só as do arquivo Regular estático e as do variável da Atkinson):** a Atkinson tem `tnum` e `pnum` (a dúvida do brief, l.86, **resolvida: tem**; não tem a feature `zero`; **correção de 2026-12-13 (Sessão 203): a frase original ("então o `0` sem barra continua o desenho padrão dela") era inferência da lista de features e está errada: nas fotos do CI (run `49104580211`) o zero padrão da Atkinson sai com barra (`2003`, `09:00`); visto nas imagens, não medido no glifo**); 392 glifos; todos os caracteres de teste de pt-BR (`çãõáéíóúâêôàü` e maiúsculas, aspas curvas, travessões, `…`, `º`, `°`) presentes. Source Serif Regular: 1.464 glifos, mesmos caracteres presentes, com `tnum`, `lnum`, `onum` e `zero`. Eixo variável da Atkinson: só `wght`.
6. **Peso:** 48.188 + 76.260 = **124.448 bytes (~122 KiB)** de fonte quando as duas são usadas (o navegador guarda em cache); **enquanto nenhum seletor usa a serifa, a primeira visita deve baixar só os 48.188 bytes da Atkinson** (um `@font-face` sem uso em geral não é baixado; não medido em navegador). O arquivo variável da Atkinson (48 KB) cobre 400, 600 e 700 (o brief usa os três) por menos que dois estáticos mais um SemiBold (~76 KB). A serifa só tem o peso 400 (o brief diz "voz do polis 400, itálico não tem papel"). Não medi o tempo de carregamento nem o efeito em rede lenta.
7. **Saúde da origem (critérios de `padrao/dependencias-novas.md`, adaptados a arquivo de fonte):** o repositório da Atkinson está **arquivado** (último push 2025-06-10; o desenho é estável, e o que se versiona é o arquivo, não o repositório; uma versão nova viria de outra origem, a avaliar de novo); o da Source Serif está ativo (push em 2026-10-06), a release usada é de 2023-01-20. Sem script de instalação, sem código executável: é dado binário. O `security-auditor` confere os hashes no PR de código.
8. **Alternativas descartadas:** fontes do sistema (`system-ui`, Charter/Georgia): zero peso, mas a aparência muda por sistema operacional e a Atkinson (que separa `I`/`l`/`1`) é o motivo da escolha; `@fontsource/*` via npm: dependência de build nova para dois arquivos (escolha do dono); IBM Plex Sans como sans de reserva: desnecessária, a Atkinson tem `tnum`.
9. **Não verificado:** como as duas fontes ficam na tela (só o dono vê, no PC, a 375 e 1440 px; no Windows e no Android em especial); o peso real das páginas depois da troca. **Resolvido no PR de código (#990, CI):** `next/font/local` 16.5.0 (Turbopack) aceita o woff2 variável com `weight: "200 800"`, e o build gerou, no CSS, um `@font-face` por fonte com os bytes do release (o teste confere o SHA-256 do arquivo em `.next/static/media/`); o loader JS foi lido pelo `security-auditor` e a parte Rust do Turbopack não. **Medido, contra a previsão:** o Next 16.5.0 não emitiu nenhum `<link rel="preload" as="font">` em `/busca/`; o navegador descobre as fontes pelo CSS. **Não provado por teste:** `font-weight: 200 800` e `font-display: swap` no CSS gerado, e a imagem servir `/_next/static/media/*.woff2` com 200 (só lido: o `Dockerfile` copia `.next/static`).

Consequência: o PR de código carrega as duas fontes e troca só a `font-family` do `body`; a serifa fica carregada e sem uso até a tarefa 3 (*Atualização de 2026-12-13, Sessão 202, #999: a serifa passou a ser usada em `.nota` e `.aviso`, com reserva `Times New Roman`, então a primeira visita a uma página com nota ou aviso baixa também os 76.260 B dela*). Reversível por `git revert` do PR de código, sem migração.

## Atualização (Sessão 213, 2026-12-14): paleta e movimento, "Negativo" (P-28, decisão 8 revista; decisão do dono)
A decisão 5 deixava "logotipo e paleta concretos" abertos; esta atualização decide a **paleta e o movimento** e não toca o logotipo (segue sem logo; "polis" em texto, com o descritor ao lado) nem o domínio. Origem: o dono pediu em 2026-12-14 um site "bem moderno", preto e branco, **preto por padrão**, com alternância que inverte e animações; o agente `designer` devolveu a proposta (leu o código e os ADRs, **não viu nenhuma tela; os contrastes abaixo são cálculo à mão pela fórmula do WCAG 2.x, não medidos com ferramenta**). **Revê** a decisão 8 do P-28 ("modo escuro: não agora", 2026-12-12) e o "tema claro" do ADR 0015 (nota lá).

1. **Direção "Negativo".** O site mostra o registro público em negativo: fundo preto, letra clara. A inversão de cores é a única linguagem de destaque (hover e foco invertem a caixa do link, o botão "Buscar" é um bloco invertido, o texto selecionado inverte, e a troca de tema inverte a página). Sem cor de destaque, sem gradiente, sem sombra fora da pista de rolagem das tabelas, sem vidro fosco, sem Sim/Não em cores (PRD §17). A decisão 3 (neutralidade visual) continua valendo, e agora inclui o azul: **links e foco ficam monocromáticos** (sublinhado sempre, na cor do texto).
2. **Preto por padrão, para todos.** O padrão não segue `prefers-color-scheme`; o claro só vale depois de a pessoa clicar no botão. A escolha fica num cookie `tema` lido no servidor (sem script e sem flash), e o botão diz o que vai acontecer: "Fundo claro" / "Fundo escuro". Quando o cookie não existe, a página é escura.
3. **Tokens (valores propostos, contraste à mão):**

| Token | Escuro (padrão) | Claro | Papel |
|---|---|---|---|
| `--fundo` | `#000000` | `#ffffff` | página |
| `--texto` | `#ededed` | `#121212` | dado, título, link, foco (~17,9:1 / ~18,7:1) |
| `--texto-suave` | `#aaaaaa` | `#555555` | voz do polis (`.nota`), detalhe (~9,0:1 / ~7,5:1) |
| `--fundo-suave` | `#141414` | `#f2f2f2` | origem, aviso, linha sob o mouse |
| `--controle` | `#767676` | `#767676` | borda de campo (precisa de 3:1) |
| `--borda` | `#333333` | `#cccccc` | fio decorativo, nunca o único sinal |

   O texto não é `#fff` puro sobre `#000` puro (decisão do dono: suavizado; o motivo, "vibra em leitura longa", é de memória do designer e não foi medido). `color-scheme` acompanha o tema, senão `select`, `input` e a barra de rolagem continuam claros no site escuro. A impressão volta aos tokens do claro (recomendado pelo designer; **não decidido pelo dono ainda**).
4. **Movimento só em `prefers-reduced-motion: no-preference`** e só como resposta a uma ação da pessoa: transição curta entre páginas, varredura da troca de tema, hover e a abertura da ementa. **Nada anima ao carregar a página nem ao rolar, e nada se mexe nas tabelas** (leitura densa, até 513 linhas); nenhuma animação depende do valor de um dado (PRD §17).
5. **Consequências.** O `layout` raiz passa a ler cookie e fica dinâmico (12 das 13 `page.js` já são `force-dynamic`, lido pelo designer). A transição entre documentos só existe no Chromium e no Safari, de memória e não conferido; no Firefox a página troca sem animação. A variação de tema acontece só trocando tokens no `:root` (os testes que leem o CSS contam regra dentro de `@media` como regra a mais). O cookie é de preferência e não identifica ninguém (nota no ADR 0019). Fatias e ordem de implementação: P-28, decisão 8. **Reversível:** sem o cookie e com o `:root` claro, volta ao visual de antes, sem migração.
6. **Não verificado:** nenhuma tela foi vista (só o dono, no PC, nos dois modos, a 375 e 1440 px e com "reduzir movimento"); o peso 380 do texto no escuro, a serifa a 14 px em `#aaaaaa` sobre preto, o custo da transição em celular fraco e o contraste medido (a medição por CDP no CI é a fatia 4, mudança de CI, com pedido próprio).
