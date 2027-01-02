// Tabelas largas em tela estreita (brief de 2026-12-12, tarefa 3, fatia 2b): a rolagem horizontal
// mora numa região (`.rolagem`) que recebe foco, e a tabela dentro dela volta a ser `display: table`.
// Estes testes leem o `globals.css` real e provam as DECLARAÇÕES; que o navegador as aplica seria a
// foto do CI a 375 px (o `ponta-a-ponta.yml` fotografa deputado, senador e processo do Senado a
// partir do `semear_parlamentares.py`, com a rolagem em 0). O analisador é mínimo e não entende
// `;`, `{` ou `}` dentro de aspas nem `url(data:…)` (o `globals.css` não tem). É cópia do de
// `topo.test.mjs`, que não exporta os auxiliares e rodaria os próprios testes se fosse importado.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const CSS = fileURLToPath(new URL("../app/globals.css", import.meta.url));

// Cada regra como [seletor, corpo]; lista de seletores separada em várias regras. Uma regra de
// dentro de `@media` conta como regra a mais, de propósito.
function regrasDoCss() {
  const css = readFileSync(CSS, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const regras = [];
  for (const [, seletores, corpo] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    for (const seletor of seletores.split(",")) {
      regras.push([seletor.trim().replace(/\s+/g, " "), corpo]);
    }
  }
  return regras;
}

// Propriedade → lista de valores, na ordem. A última declaração pode vir sem `;`.
function declaracoes(corpo) {
  const mapa = new Map();
  for (const parte of corpo.split(";")) {
    const i = parte.indexOf(":");
    if (i < 0) continue;
    const nome = parte.slice(0, i).trim();
    mapa.set(nome, [...(mapa.get(nome) ?? []), parte.slice(i + 1).trim()]);
  }
  return mapa;
}

function regraUnica(seletor) {
  const achadas = regrasDoCss().filter(([s]) => s === seletor);
  assert.equal(achadas.length, 1, `deve haver uma só regra "${seletor}", há ${achadas.length}`);
  return declaracoes(achadas[0][1]);
}

// P-58: o título dentro da legenda não soma a margem do `h2` ao respiro da legenda.
test(".tabela caption h2 não tem margem própria", () => {
  assert.deepEqual(regraUnica(".tabela caption h2").get("margin"), ["0"]);
});

// A região rola na horizontal e nunca passa da coluna; a margem sai da tabela e vem para cá, senão
// a tabela dentro dela a dobraria. O CONJUNTO de propriedades é exato: um `overflow: hidden` ou um
// `overflow-y` na mesma regra cortaria ou mudaria a rolagem com as três lidas intactas.
test(".rolagem rola na horizontal, não passa da coluna e leva a margem da tabela", () => {
  const decl = regraUnica(".rolagem");
  assert.deepEqual(
    [decl.get("overflow-x"), decl.get("max-width"), decl.get("margin")],
    [["auto"], ["100%"], ["1rem 0"]],
  );
  // Conjunto exato: as 5 propriedades `background-*` da pista de rolagem (abaixo) e `container-type`.
  assert.deepEqual(
    [...decl.keys()].sort(),
    [
      "background-attachment",
      "background-image",
      "background-position",
      "background-repeat",
      "background-size",
      "container-type",
      "margin",
      "max-width",
      "overflow-x",
    ],
  );
});

// Pista de que há colunas escondidas (P-28, decisão do dono de 2026-12-13): quatro fundos
// empilhados, só CSS. As duas primeiras camadas (as de cima) são a COBERTURA, na cor do fundo da
// página e presa ao conteúdo (`local`): enquanto nada está escondido de um lado, ela tapa a sombra
// dele. As duas últimas são a SOMBRA, presa à caixa (`scroll`). Sem `local` a cobertura ficaria
// parada e a sombra apareceria sempre; com a cobertura em outra cor sobraria uma faixa.
// Os valores são conferidos por IGUALDADE com o literal (espaços colapsados): o revisor mediu que
// uma checagem por regex deixava passar 11 de 13 mutações (posição, direção, unidade, alfa).
// Limite: o teste prova a declaração. A FOTO do CI (rolagem em 0) prova só que a sombra direita
// aparece a 375 px e some onde a tabela cabe; a sombra esquerda e o fim da rolagem não foram vistos.
const normaliza = (valor) => (valor ?? "").replace(/\s+/g, " ").trim();

test(".rolagem: cobertura (cor do fundo, presa ao conteúdo) por cima da sombra (presa à caixa)", () => {
  const decl = regraUnica(".rolagem");
  assert.deepEqual(
    (decl.get("background-image") ?? []).map(normaliza),
    [
      [
        "linear-gradient(to right, var(--fundo), var(--fundo)),",
        "linear-gradient(to left, var(--fundo), var(--fundo)),",
        "linear-gradient(to right, var(--sombra-borda), transparent),",
        "linear-gradient(to left, var(--sombra-borda), transparent)",
      ].join(" "),
    ],
  );
  assert.deepEqual(
    (decl.get("background-position") ?? []).map(normaliza),
    ["left center, right center, left center, right center"],
  );
  assert.deepEqual(
    (decl.get("background-size") ?? []).map(normaliza),
    ["1rem 100%, 1rem 100%, 0.75rem 100%, 0.75rem 100%"],
  );
  assert.deepEqual((decl.get("background-attachment") ?? []).map(normaliza), [
    "local, local, scroll, scroll",
  ]);
  assert.deepEqual((decl.get("background-repeat") ?? []).map(normaliza), ["no-repeat"]);
});

// Premissa da cobertura: ela só some contra o fundo da PÁGINA. Se o `body` mudar de cor, a cobertura
// (`var(--fundo)`) aparece como faixa. Dentro de um bloco de outra cor (`.aviso`) também apareceria;
// hoje nenhuma região mora num bloco assim (limite escrito, sem teste).
test("o fundo do body é o mesmo `--fundo` da cobertura da .rolagem", () => {
  assert.deepEqual((regraUnica("body").get("background") ?? []).map(normaliza), ["var(--fundo)"]);
});

// A legenda nunca passa da largura da região e, com `sticky`, fica à esquerda quando a tabela rola.
// `max-width` e não `width`: com `width: 100cqw` a largura mínima da tabela virava a da região e as
// tabelas estreitas esticavam até a coluna (foto do CI a 1440 px, processo do Senado). Só nas
// tabelas COM região. Medido na foto: o limite de largura (a legenda do senador quebra em 2 linhas
// a 375 px). NÃO medido: `sticky` (exige rolar) e `cqw` fora do Chrome.
test(".rolagem caption fica fixa à esquerda e não passa da largura da região", () => {
  const decl = regraUnica(".rolagem caption");
  assert.deepEqual(
    [decl.get("position"), decl.get("left"), decl.get("max-width")],
    [["sticky"], ["0"], ["100cqw"]],
  );
  assert.deepEqual([...decl.keys()].sort(), ["left", "max-width", "position"]);
  assert.deepEqual(regraUnica(".rolagem").get("container-type"), ["inline-size"]);
});

// Só a legenda da região fica `sticky`: nenhuma outra regra de `caption` (`caption { … }`,
// `.tabela caption`) pode declarar `position: sticky`, senão as das tabelas estreitas o herdariam.
// Caracterização: passa sobre o CSS antigo, sem rodada vermelha.
test("a única legenda com `position: sticky` é a da .rolagem", () => {
  const comSticky = regrasDoCss()
    .filter(([s, corpo]) => /\bcaption\b/.test(s) && declaracoes(corpo).get("position")?.length)
    .map(([s]) => s);
  assert.deepEqual(comSticky, [".rolagem caption"]);
});

// P-28 (tarefa 5, Sessão 224): `.tabela` volta a ser `display: table` nativa, sem `overflow-x`
// próprio. Com `display: block` ela vira uma caixa de bloco com uma tabela anônima dentro e, em
// alguns leitores de tela, perde o papel de tabela e anuncia a legenda duas vezes (hipótese, não
// medida). `width: auto`: largura do conteúdo até a coluna; a margem fica na tabela e a rolagem das
// largas é da `.rolagem` (ou da `.tabela-larga` a partir de 64rem, `margem.test.mjs`).
// `overflow-wrap: anywhere` nas células evita que palavra longa estoure a página, já que a tabela
// não tem mais caixa de rolagem própria.
test(".tabela é display: table, largura automática, sem rolagem própria", () => {
  const decl = regraUnica(".tabela");
  assert.deepEqual(
    [decl.get("display"), decl.get("width"), decl.get("margin"), decl.get("border-collapse")],
    [["table"], ["auto"], ["1rem 0"], ["collapse"]],
  );
  assert.deepEqual([...decl.keys()].sort(), ["border-collapse", "display", "margin", "width"]);
});

test("as células .tabela th e .tabela td quebram palavra longa em qualquer ponto", () => {
  for (const seletor of [".tabela th", ".tabela td"]) {
    assert.deepEqual(regraUnica(seletor).get("overflow-wrap"), ["anywhere"], seletor);
  }
});

// Dentro da região a tabela larga precisa continuar estourando e rolando: `anywhere` reduz o
// min-content e a tabela com `width: auto` encolheria para caber em vez de rolar. `normal` (o
// padrão) devolve o comportamento; o e2e de margem mede `scrollWidth > clientWidth` a 375 px.
test("as células dentro da .rolagem não usam overflow-wrap: anywhere (a tabela larga rola)", () => {
  for (const seletor of [".rolagem .tabela th", ".rolagem .tabela td"]) {
    assert.deepEqual(regraUnica(seletor).get("overflow-wrap"), ["normal"], seletor);
  }
});

// Dentro da região a margem passa para a região. A regra vale só com a região de pai: as tabelas
// estreitas, sem região, ficam com `.tabela` acima.
test(".rolagem .tabela fica com largura automática e sem margem própria (tudo é da região)", () => {
  const decl = regraUnica(".rolagem .tabela");
  assert.deepEqual([decl.get("width"), decl.get("margin")], [["auto"], ["0"]]);
  assert.deepEqual([...decl.keys()].sort(), ["margin", "width"]);
});

// Cabeçalho fixo (P-28, tarefa 5, Sessão 224): o `th` do cabeçalho fica preso ao topo da janela ao
// rolar e o fundo é o da página, para a linha que passa por baixo não vazar. Vale só fora de
// `.rolagem` (o `overflow-x` da região vira contêiner de rolagem e prende o sticky); medido no
// Chrome por `web/e2e/tabela-fixa.e2e.test.mjs` na proposição 14669 (98 tramitações).
test(".tabela thead th fica fixo no topo (sticky top: 0) com o fundo da página", () => {
  const decl = regraUnica(".tabela thead th");
  assert.deepEqual(
    [decl.get("position"), decl.get("top"), decl.get("background")],
    [["sticky"], ["0"], ["var(--fundo)"]],
  );
  assert.deepEqual([...decl.keys()].sort(), ["background", "position", "top"]);
});

// Índice "Nesta página" (P-28, tarefa 5, Sessão 224): declarações exatas; o alvo de toque dos
// links (32 px: 24 px de linha + 2 × 0.25rem) e a quebra da lista em linha são o que a revisão
// pediu para prender. Limite: não há medição no navegador do alvo (só a declaração).
test("o índice .nesta-pagina: h2 discreto, lista em linha e alvo de 32 px nos links", () => {
  const mapa = (sel) =>
    Object.fromEntries([...regraUnica(sel)].map(([nome, valores]) => [nome, valores.join()]));
  assert.deepEqual(mapa(".nesta-pagina"), { margin: "1rem 0" });
  assert.deepEqual(mapa(".nesta-pagina h2"), {
    margin: "0 0 0.25rem",
    "font-size": "var(--tamanho-nota)",
    color: "var(--texto-suave)",
  });
  assert.deepEqual(mapa(".nesta-pagina ul"), {
    display: "flex",
    "flex-wrap": "wrap",
    gap: "0 1rem",
    margin: "0",
    padding: "0",
    "list-style": "none",
  });
  assert.deepEqual(mapa(".nesta-pagina a"), { display: "inline-block", padding: "0.25rem 0" });
});

// A região recebe foco por `tabindex="0"`: sem contorno visível quem usa o teclado não vê onde está.
// O valor é o MESMO dos links (`a:focus-visible`): uma regex que só recusasse `none` ou `0` deixaria
// passar `0px solid red` ou `3px solid transparent`.
test(".rolagem:focus-visible tem o mesmo contorno visível dos links", () => {
  const dosLinks = regraUnica("a:focus-visible").get("outline");
  assert.equal(dosLinks?.length, 1, "premissa: os links declaram um `outline`");
  assert.deepEqual(regraUnica(".rolagem:focus-visible").get("outline"), dosLinks);
});

// Identidade "Negativo", fatia 1 (ADR 0014, Atualização da Sessão 213): a cor sai do `:root` por
// tokens, para a fatia 2 trocar a paleta só ali. A aparência NÃO muda nesta fatia (ainda claro).
const SELETORES_DE_FOCO = [
  ".busca button:focus-visible",
  ".busca input:focus-visible",
  ".busca select:focus-visible",
  ".rolagem:focus-visible",
  ".topo nav button:focus-visible",
  "a:focus-visible",
  "main:focus-visible",
  "summary:focus-visible",
];

// Fatia 2 (ADR 0014, Atualização da Sessão 213): o padrão é ESCURO e monocromático (link e foco na
// cor do texto), e a impressão volta aos tokens claros por um `@media print { :root { … } }` que só
// troca tokens. Há DOIS `:root` (o analisador conta a regra de dentro de `@media` como regra a mais).
// Os tokens da grade e os de tamanho (brief de 2026-12-12) moram no mesmo `:root` base: não são
// cor, e a impressão e o tema claro os herdam sem redeclarar; o `--peso-dado` é a exceção, e volta
// a 400 no claro e na impressão.
const ESCURO = {
  "--fundo": "#000000",
  "--texto": "#ededed",
  "--texto-suave": "#aaaaaa",
  "--fundo-suave": "#141414",
  "--borda": "#333333",
  "--link": "var(--texto)",
  "--foco": "var(--texto)",
  "--sombra-borda": "rgba(255, 255, 255, 0.25)",
  "--coluna-texto": "40rem",
  "--coluna-margem": "17rem",
  "--vao": "2.5rem",
  "--tamanho-nota": "0.875rem",
  "--tamanho-corpo": "1rem",
  "--tamanho-h3": "1.125rem",
  "--tamanho-h2": "1.3125rem",
  "--tamanho-h1": "clamp(1.75rem, 1.25rem + 2vw, 2.25rem)",
  "--peso-dado": "380",
  "color-scheme": "dark",
};
const IMPRESSAO = {
  "--fundo": "#ffffff",
  "--texto": "#121212",
  "--texto-suave": "#555555",
  "--fundo-suave": "#f2f2f2",
  "--borda": "#cccccc",
  "--sombra-borda": "rgba(0, 0, 0, 0.25)",
  "--peso-dado": "400",
  "color-scheme": "light",
};

function raizes() {
  return regrasDoCss()
    .filter(([seletor]) => seletor === ":root")
    .map(([, corpo]) => declaracoes(corpo));
}

// Valor de cada token como texto (uma só declaração por nome) e o CONJUNTO exato de nomes.
function comoTexto(decl) {
  return Object.fromEntries([...decl].map(([nome, valores]) => [nome, valores.join(" | ")]));
}

test(":root base declara a paleta escura e o conjunto exato de tokens", () => {
  const [base] = raizes();
  assert.ok(base, "premissa: há um `:root`");
  assert.deepEqual(comoTexto(base), ESCURO);
});

// O texto cru confere a ESTRUTURA que o analisador não vê: o bloco de impressão é um `@media print`
// com UMA regra (`:root`), e vem DEPOIS do `:root` base (na cascata, o igual-especificidade que vem
// por último vence; antes dele, a impressão ficaria escura).
test("há dois :root: o base e um @media print só com :root, depois dele", () => {
  assert.equal(raizes().length, 2);
  const css = readFileSync(CSS, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const base = css.indexOf(":root {");
  const impressao = css.search(/@media print\s*\{\s*:root\s*\{[^{}]*\}\s*\}/);
  assert.ok(base >= 0, "premissa: o `:root` base existe");
  assert.ok(impressao > base, `o @media print (${impressao}) vem depois do :root base (${base})`);
});

test("o :root de impressão troca os tokens de cor e o peso para o claro", () => {
  const [, impressao] = raizes();
  assert.ok(impressao, "premissa: há um segundo `:root`");
  assert.deepEqual(comoTexto(impressao), IMPRESSAO);
});

// Fatia 3 (ADR 0014): o tema claro escolhido pelo botão. O servidor põe `data-tema="claro"` no
// `<html>` quando o cookie vale `claro`, e `:root[data-tema="claro"]` (0,2,0, mais forte que o
// `:root` base) volta aos mesmos tokens claros da impressão. Os dois blocos têm os MESMOS valores
// (`IMPRESSAO`); se divergirem, a folha impressa e a tela clara ficariam diferentes sem aviso.
const SELETOR_CLARO = ':root[data-tema="claro"]';
const clara = () => regrasDoCss().filter(([seletor]) => seletor === SELETOR_CLARO);

test(`${SELETOR_CLARO} é uma regra só e troca os tokens de cor para os mesmos valores da impressão`, () => {
  const achadas = clara();
  assert.equal(achadas.length, 1, `deve haver uma só regra ${SELETOR_CLARO}, há ${achadas.length}`);
  assert.deepEqual(comoTexto(declaracoes(achadas[0][1])), IMPRESSAO);
});

// Ordem no texto cru: o `:root` base, depois o claro, depois a impressão. O claro precisa vir
// depois do base só por clareza (a especificidade já o faz vencer); a impressão fica por último
// porque, com o cookie `escuro`, é ela que clareia a folha por ter a mesma especificidade do base.
test("ordem no arquivo: :root base, depois o claro, depois o @media print", () => {
  const css = readFileSync(CSS, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const base = css.indexOf(":root {");
  const claro = css.indexOf(SELETOR_CLARO);
  const impressao = css.search(/@media print\s*\{\s*:root\s*\{[^{}]*\}\s*\}/);
  assert.ok(base >= 0 && claro >= 0 && impressao >= 0, `premissa: os três existem (${base}, ${claro}, ${impressao})`);
  assert.ok(base < claro, `o claro (${claro}) vem depois do base (${base})`);
  assert.ok(claro < impressao, `a impressão (${impressao}) vem depois do claro (${claro})`);
});

// Folha de impressão mínima (P-28, tarefa 5, Sessão 224): topo (com o botão de tema) e rodapé
// somem no print; conteúdo e atribuição ficam. Bloco separado do de tokens (o teste de `:root`
// exige o bloco de tokens sozinho) e depois dele. O Chrome com mídia print emulada mede
// `web/e2e/impressao.e2e.test.mjs` (topo/rodapé `none`, `main` e tabela visíveis, texto `#121212`).
test("a impressão esconde topo e rodapé num @media print depois do bloco de tokens", () => {
  const css = readFileSync(CSS, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const tokens = css.search(/@media print\s*\{\s*:root\s*\{[^{}]*\}\s*\}/);
  assert.ok(tokens >= 0, "premissa: o bloco de impressão dos tokens existe");
  const achado = /@media print\s*\{\s*\.topo,\s*\.rodape\s*\{([^{}]*)\}\s*\}/.exec(css);
  assert.ok(achado, "precisa de um @media print com .topo e .rodape");
  assert.ok(achado.index > tokens, "o bloco de esconder vem depois do bloco de tokens");
  assert.ok(
    achado.index > css.indexOf("\n.topo {") && achado.index > css.indexOf("\n.rodape {"),
    "vem depois das regras base de .topo e .rodape (mesma especificidade: a última vence)",
  );
  const decl = declaracoes(achado[1]);
  assert.deepEqual(decl.get("display"), ["none"]);
  assert.deepEqual([...decl.keys()], ["display"]);
  assert.equal([...css.matchAll(/@media print\b/g)].length, 2, "só dois blocos @media print");
});

// O botão do topo (fatia 3) parece um link: texto sublinhado na cor do link, sem caixa EM REPOUSO
// (no hover a fatia 5 o inverte, regra `.topo nav button:hover`, testada mais abaixo). O CONJUNTO
// de propriedades é exato (um `border` ou `background` a mais o transformaria em caixa), o alvo de
// toque é o dos links da barra (0.625rem na vertical), e a cor vem de token.
test(".topo nav button parece um link: sublinhado, cor do link, sem caixa, alvo de toque de 44 px", () => {
  const decl = comoTexto(regraUnica(".topo nav button"));
  assert.deepEqual(decl, {
    padding: "0.625rem 0",
    font: "inherit",
    color: "var(--link)",
    background: "none",
    border: "0",
    "text-decoration": "underline",
    cursor: "pointer",
  });
});

function luminancia(hex) {
  const [r, g, b] = [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contraste(a, b) {
  const [claro, escuro] = [luminancia(a), luminancia(b)].sort((x, y) => y - x);
  return (claro + 0.05) / (escuro + 0.05);
}

// Contraste dos TOKENS (fórmula do WCAG 2.x), nos dois conjuntos. Mede os valores declarados, não a
// tela renderizada: a medição na página (por CDP, no CI) é a fatia 4. O texto e o texto suave têm de
// passar de 4,5:1 sobre os dois fundos; o foco e o link são a cor do texto (token), então cobertos.
test("texto e texto suave têm 4,5:1 sobre os dois fundos, no escuro, na impressão e no claro", () => {
  const [base, impressao] = raizes();
  assert.ok(base && impressao, "premissa: há os dois `:root`");
  assert.equal(clara().length, 1, `premissa: há um ${SELETOR_CLARO}`);
  const conjuntos = {
    escuro: comoTexto(base),
    impressao: { ...comoTexto(base), ...comoTexto(impressao) },
    claro: { ...comoTexto(base), ...comoTexto(declaracoes(clara()[0][1])) },
  };
  const errados = [];
  for (const [nome, tokens] of Object.entries(conjuntos)) {
    for (const frente of ["--texto", "--texto-suave"]) {
      for (const fundo of ["--fundo", "--fundo-suave"]) {
        assert.match(tokens[frente], /^#[0-9a-f]{6}$/, `${nome}: ${frente} é um hex de 6 dígitos`);
        assert.match(tokens[fundo], /^#[0-9a-f]{6}$/, `${nome}: ${fundo} é um hex de 6 dígitos`);
        const razao = contraste(tokens[frente], tokens[fundo]);
        if (razao < 4.5) errados.push(`${nome}: ${frente} sobre ${fundo} = ${razao.toFixed(2)}`);
      }
    }
  }
  assert.deepEqual(errados, []);
});

// Conjunto EXATO dos seletores de foco: um contorno novo com cor fixa (ou o `.busca` voltando a
// `var(--link)`) fica de fora do token e a troca de paleta da fatia 2 o deixaria na cor antiga.
test("todo contorno de foco usa o token --foco", () => {
  const comContorno = regrasDoCss().filter(([, corpo]) => declaracoes(corpo).has("outline"));
  assert.deepEqual(
    comContorno.map(([seletor]) => seletor).sort(),
    SELETORES_DE_FOCO,
    "premissa: estes são os únicos seletores com `outline`",
  );
  const errados = comContorno
    .filter(([, corpo]) => declaracoes(corpo).get("outline")?.join() !== "3px solid var(--foco)")
    .map(([seletor, corpo]) => `${seletor}: ${declaracoes(corpo).get("outline")}`);
  assert.deepEqual(errados, []);
  // Uma propriedade longa depois do atalho (`outline-color: transparent`, `outline-style: none`,
  // `outline-width: 0`) apagaria o contorno sem mexer no `outline`; só `outline-offset` é aceito.
  const longas = comContorno.flatMap(([seletor, corpo]) =>
    [...declaracoes(corpo).keys()]
      .filter((prop) => prop.startsWith("outline-") && prop !== "outline-offset")
      .map((prop) => `${seletor}: ${prop}`),
  );
  assert.deepEqual(longas, []);
  const offsets = comContorno
    .filter(([, corpo]) => declaracoes(corpo).get("outline-offset")?.join() !== "2px")
    .map(([seletor]) => seletor);
  assert.deepEqual(offsets, [], "todo contorno de foco tem outline-offset 2px");
});

// Foco de teclado (ADR 0014, Atualização da Sessão 213, decisão 1): o link inverte a caixa como o
// hover, mantendo o contorno; o `summary` (abertura da ementa) ganha o contorno dos outros
// focáveis. Só declarações: a tela renderizada exige o dono ou um e2e por CDP.
test("a:focus-visible inverte a caixa como o hover; summary:focus-visible tem o contorno completo", () => {
  const mapa = (decl) =>
    Object.fromEntries([...decl].map(([nome, valores]) => [nome, valores.join()]));
  assert.deepEqual(mapa(regraUnica("a:focus-visible")), {
    outline: "3px solid var(--foco)",
    "outline-offset": "2px",
    background: "var(--texto)",
    color: "var(--fundo)",
  });
  assert.deepEqual(mapa(regraUnica("summary:focus-visible")), {
    outline: "3px solid var(--foco)",
    "outline-offset": "2px",
  });
});

// O texto selecionado inverte (ADR 0014, Atualização da Sessão 213, decisão 1) usando os tokens:
// escuro seleciona texto escuro sobre fundo claro; claro e impressão selecionam claro sobre escuro.
test("::selection inverte fundo e texto usando os tokens", () => {
  const decl = regraUnica("::selection");
  assert.deepEqual(
    Object.fromEntries([...decl].map(([nome, valores]) => [nome, valores.join()])),
    { background: "var(--texto)", color: "var(--fundo)" },
  );
});

// O analisador achata `@media`: as regras novas precisam estar no nível de cima, valendo nos dois
// temas e independentes de `hover` e `prefers-color-scheme` (ADR 0014, decisão 2: o site ignora
// `prefers-color-scheme`).
test("as regras de foco e de ::selection estão fora de @media e @supports", () => {
  const css = readFileSync(CSS, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  for (const seletor of ["a:focus-visible", "summary:focus-visible", "::selection"]) {
    const inicio = css.indexOf(`${seletor} {`);
    assert.ok(inicio >= 0, `regra "${seletor}" não achada no texto`);
    const antes = css.slice(0, inicio);
    const profundidade = (antes.match(/\{/g) ?? []).length - (antes.match(/\}/g) ?? []).length;
    assert.equal(profundidade, 0, `a regra "${seletor}" está dentro de um bloco (@media, @supports)`);
  }
});

// A paleta mora só no `:root`: cor fixa (hex, rgb, rgba, hsl) em qualquer outra regra escaparia da
// troca de tokens. `transparent` e `var(--…)` são permitidos. O `:root` TEM de ter cor (premissa), ou
// o teste passaria sobre um CSS sem paleta.
test("valor de cor fica só no :root, as demais regras usam tokens", () => {
  const COR = /#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(/;
  const regras = regrasDoCss();
  const raiz = regras.find(([seletor]) => seletor === ":root");
  assert.ok(raiz && COR.test(raiz[1]), "premissa: o :root declara a paleta");
  const fora = regras
    .filter(([seletor]) => seletor !== ":root" && seletor !== SELETOR_CLARO)
    .filter(([, corpo]) => COR.test(corpo))
    .map(([seletor]) => seletor);
  assert.deepEqual(fora, []);
});

// Fatia 5 (ADR 0014, Atualização da Sessão 213, decisão 4): movimento só em resposta a uma ação da
// pessoa e só com `prefers-reduced-motion: no-preference`. A transição entre documentos
// (`@view-transition`) cobre o clique de link e o botão de tema (POST + 303). Estes testes provam as
// DECLARAÇÕES; que o Chrome as honra (inclusive DENTRO do `@media`, e que `reduce` desliga) é o
// `web/e2e/movimento.e2e.test.mjs`. A animação renderizada e o hover só o dono vê no navegador.
const ABRE_MOVIMENTO = "@media (prefers-reduced-motion: no-preference) {";
const ABRE_HOVER = "@media (hover: hover) {";

// O CSS sem comentários, partido em [dentro do bloco `abre`, o resto]. Chaves casadas à mão (o
// analisador de regras não entende `@media` aninhado). Mais de um bloco é erro: o teste não escolhe
// entre dois.
function partesDoBloco(abre) {
  const css = readFileSync(CSS, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const inicios = [];
  for (let i = css.indexOf(abre); i >= 0; i = css.indexOf(abre, i + 1)) inicios.push(i);
  assert.equal(inicios.length, 1, `deve haver um só bloco "${abre}", há ${inicios.length}`);
  let nivel = 1;
  let fim = inicios[0] + abre.length;
  while (nivel > 0 && fim < css.length) {
    if (css[fim] === "{") nivel++;
    if (css[fim] === "}") nivel--;
    fim++;
  }
  assert.equal(nivel, 0, `o bloco "${abre}" fecha`);
  return {
    dentro: css.slice(inicios[0] + abre.length, fim - 1),
    fora: css.slice(0, inicios[0]) + css.slice(fim),
  };
}
const partesDoMovimento = () => partesDoBloco(ABRE_MOVIMENTO);

const MOVIMENTO =
  /\b(?:animation|transition)\b|@keyframes|@view-transition|::view-transition|interpolate-size|scroll-behavior/;
const NOME_DE_MOVIMENTO = /^(?:animation|transition)(?:-|$)/;
const espacos = (texto) => texto.replace(/\s+/g, " ").trim();

test("a transição entre documentos liga com navigation: auto, dentro do bloco de movimento", () => {
  const { dentro } = partesDoMovimento();
  assert.match(dentro, /@view-transition\s*\{\s*navigation:\s*auto;?\s*\}/);
});

// Quem pede "reduzir movimento" não pode ver nada animar: nenhuma propriedade de movimento, nem a
// regra de transição, fora do bloco. Sem a premissa (o bloco TEM movimento), o teste passaria sobre
// um CSS sem movimento nenhum.
test("fora do bloco de movimento não há animação, transição, keyframes nem view-transition", () => {
  const { dentro, fora } = partesDoMovimento();
  assert.match(dentro, MOVIMENTO, "premissa: o bloco de movimento tem movimento");
  assert.deepEqual(fora.match(new RegExp(MOVIMENTO, "g")) ?? [], []);
});

// Conjunto EXATO do que se move (a página, a varredura e a ementa): uma `transition` em `td`, `.rolagem`
// ou num `:hover` de linha de tabela (leitura densa, até 513 linhas) entraria aqui como seletor a mais.
// O `old` leva `animation: none` (fica parado debaixo da varredura); não é movimento.
test("só a transição de página e a abertura da ementa têm animação ou transição", () => {
  const seletores = regrasDoCss()
    .filter(([, corpo]) => /\b(?:animation|transition)\b/.test(corpo))
    .map(([seletor]) => seletor)
    .sort();
  assert.deepEqual(seletores, [
    "::view-transition-new(root)",
    "::view-transition-old(root)",
    "details::details-content",
  ]);
});

// Nada passa de 400 ms nem se repete; e há tempos para medir (premissa), senão o laço roda zero vezes.
test("nenhuma animação ou transição passa de 400 ms nem repete", () => {
  const tempos = [];
  for (const [seletor, corpo] of regrasDoCss()) {
    for (const [nome, valores] of declaracoes(corpo)) {
      // Atalho E formas longas (`animation-duration: 5s`, `animation-iteration-count: infinite`).
      if (!NOME_DE_MOVIMENTO.test(nome)) continue;
      assert.doesNotMatch(valores.join(" "), /infinite/, `${seletor}: não repete`);
      for (const [, numero, unidade] of valores.join(" ").matchAll(/(\d*\.?\d+)(ms|s)\b/g)) {
        tempos.push([seletor, Number(numero) * (unidade === "s" ? 1000 : 1)]);
      }
    }
  }
  assert.ok(tempos.length >= 2, `premissa: há tempos declarados (${JSON.stringify(tempos)})`);
  assert.deepEqual(
    tempos.filter(([, ms]) => ms > 400 || ms <= 0),
    [],
  );
});

// Varredura: a página nova entra da esquerda para a direita (de `inset(0 100% 0 0)`, tudo cortado, a
// `inset(0 0 0 0)`), a velha fica parada por baixo. As duas camadas declaram `mix-blend-mode: normal`
// por precaução (de memória, não medido: o UA mistura as imagens com `plus-lighter`, que soma as
// cores e estoura preto com branco; pode ser que trocar a `animation` já o remova). A `animation`
// inteira é fixada: `reverse` ou outro tempo mudaria o efeito com a mesma forma.
test("a varredura da página: a nova entra por clip-path, a velha fica parada, mistura em normal", () => {
  const nova = regraUnica("::view-transition-new(root)");
  const velha = regraUnica("::view-transition-old(root)");
  assert.equal(nova.get("animation")?.join(), "varrer 250ms ease-out both");
  assert.equal(velha.get("animation")?.join(), "none");
  assert.equal(nova.get("mix-blend-mode")?.join(), "normal");
  assert.equal(velha.get("mix-blend-mode")?.join(), "normal");
  const { dentro } = partesDoMovimento();
  assert.match(dentro, /@keyframes varrer\s*\{/);
  assert.equal(regraUnica("from").get("clip-path")?.join(), "inset(0 100% 0 0)");
  assert.equal(regraUnica("to").get("clip-path")?.join(), "inset(0 0 0 0)");
});

// O conjunto de propriedades e o valor da `transition` são exatos: sem `overflow: clip` o texto vaza
// por cima da nota durante a abertura, e sem `content-visibility ... allow-discrete` o fechamento
// sai seco (a abertura anima e o fechamento não).
test("a ementa abre animando a altura do conteúdo do <details>", () => {
  const { dentro } = partesDoMovimento();
  assert.match(dentro, /details\s*\{\s*interpolate-size:\s*allow-keywords;?\s*\}/);
  assert.deepEqual(
    Object.fromEntries([...regraUnica("details::details-content")].map(([n, v]) => [n, espacos(v.join())])),
    {
      "block-size": "0",
      overflow: "clip",
      transition: "block-size 200ms ease-out, content-visibility 200ms allow-discrete",
    },
  );
  assert.deepEqual(
    Object.fromEntries([...regraUnica("details[open]::details-content")].map(([n, v]) => [n, v.join()])),
    { "block-size": "auto" },
  );
});

// Hover: a inversão é a linguagem de destaque ("Negativo"); vale em todo lugar, inclusive nos links
// das tabelas, e NÃO é movimento (sem `transition`), então fica FORA do bloco de movimento: quem
// reduz movimento também vê a inversão. Só onde há hover de verdade (`@media (hover: hover)`), para
// o toque não deixar o link preso invertido. O conjunto de propriedades é exato e só usa tokens.
test("hover do link e do botão do topo inverte fundo e texto, fora do bloco de movimento", () => {
  for (const seletor of ["a:hover", ".topo nav button:hover"]) {
    const decl = regraUnica(seletor);
    assert.deepEqual(
      Object.fromEntries([...decl].map(([n, v]) => [n, v.join()])),
      { background: "var(--texto)", color: "var(--fundo)" },
      seletor,
    );
  }
  // As regras moram DENTRO de `@media (hover: hover)` (chaves casadas) e esse bloco NÃO está dentro
  // do de movimento.
  const hover = partesDoBloco(ABRE_HOVER);
  assert.match(hover.dentro, /\ba:hover\b/);
  assert.match(hover.dentro, /\.topo nav button:hover/);
  assert.doesNotMatch(partesDoMovimento().dentro, /:hover/);
});

// Conjunto EXATO dos `:hover` do CSS: um `tr:hover`, `tbody > :hover` ou `.rolagem :hover` entraria
// como seletor a mais (leitura densa, até 513 linhas: a linha da tabela não muda de cor).
test("os únicos :hover são o do link e o do botão do topo", () => {
  const hovers = regrasDoCss()
    .map(([seletor]) => seletor)
    .filter((s) => s.includes(":hover"))
    .sort();
  assert.deepEqual(hovers, [".topo nav button:hover", "a:hover"]);
});

// Números tabulares (P-28 (8), fatia 6): cada dígito das células ocupa a mesma largura, para as
// colunas de contagem e de data alinharem. É `font-variant-numeric` e NÃO `font-feature-settings`
// (um descendente com `font-feature-settings` SUBSTITUI o `"tnum"` herdado, ver `fontes.test.mjs`).
// Prova a declaração; que a Atkinson entrega `tnum` no navegador é
// `web/e2e/numeros-tabulares.e2e.test.mjs`.
// Limites do teste: o analisador achata `@media` e `@supports`, então a posição da regra (nível de
// cima) é conferida à parte, pela profundidade de chaves no texto.
const CELULAS = [".tabela th", ".tabela td"];

test("th e td têm UMA regra cada com font-variant-numeric: tabular-nums", () => {
  for (const seletor of CELULAS) {
    const regras = regrasDoCss().filter(([s]) => s === seletor);
    assert.equal(regras.length, 1, `deve haver uma só regra "${seletor}", há ${regras.length}`);
    const valores = declaracoes(regras[0][1]).get("font-variant-numeric");
    assert.deepEqual(valores, ["tabular-nums"], `${seletor} { font-variant-numeric }`);
    // No mesmo bloco, um atalho (`font`, `font-variant`, `all`) declarado DEPOIS zeraria o
    // `tabular-nums`, e um `font-feature-settings` o substituiria (`"tnum" 0`).
    const outras = ["font", "font-variant", "font-feature-settings", "all"].filter((p) =>
      declaracoes(regras[0][1]).has(p),
    );
    assert.deepEqual(outras, [], `${seletor}: propriedades que desfazem o tabular-nums`);
  }
});

test("a regra das células está no nível de cima, fora de @media e @supports", () => {
  const css = readFileSync(CSS, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const inicio = css.indexOf(".tabela th,\n.tabela td {");
  assert.ok(inicio >= 0, "regra `.tabela th, .tabela td` não achada");
  const antes = css.slice(0, inicio);
  const profundidade = (antes.match(/\{/g) ?? []).length - (antes.match(/\}/g) ?? []).length;
  assert.equal(profundidade, 0, "a regra das células está dentro de um bloco (@media, @supports)");
});

// Nenhuma outra regra de tabela (th, td, tr, table, ou seletor com eles) pode desfazer o
// `tabular-nums`: nem o atalho `font` ou `font-variant`, nem `all`, nem `font-variant-numeric` de
// novo, nem `font-feature-settings`. A regra única das células é a exceção.
test("nenhuma outra regra de célula, linha ou tabela redeclara a variante numérica", () => {
  const PROPRIEDADES = ["font", "font-variant", "font-variant-numeric", "font-feature-settings", "all"];
  const sobrepoe = regrasDoCss()
    .filter(([seletor]) => /(^|[^\w-])(td|th|tr|table|tbody|thead)\b|\.tabela/.test(seletor))
    .filter(([seletor]) => !CELULAS.includes(seletor))
    .filter(([, corpo]) => PROPRIEDADES.some((p) => declaracoes(corpo).has(p)))
    .map(([seletor]) => seletor);
  assert.deepEqual(sobrepoe, []);
});
