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

// Dentro da região a tabela é `display: table`: com `display: block` (o `.tabela` das tabelas sem
// região) ela vira uma caixa de bloco com uma tabela anônima dentro e, em alguns navegadores,
// perde o papel de tabela (hipótese, não medida aqui). `max-width` e `overflow-x` que `.tabela`
// declara são desfeitos de propósito: a rolagem é da região, e uma segunda área de rolagem dentro
// dela deixaria o foco na região sem rolar nada (hipótese: em tabela, `overflow` costuma ser
// ignorado; o desfazer é para não depender disso). A regra vale só com a região de pai: as tabelas
// estreitas, sem região, ficam como estavam.
test(".rolagem .tabela é display: table, sem margem nem rolagem própria (tudo é da região)", () => {
  const decl = regraUnica(".rolagem .tabela");
  assert.deepEqual(
    [decl.get("display"), decl.get("margin"), decl.get("max-width"), decl.get("overflow-x")],
    [["table"], ["0"], ["none"], ["visible"]],
  );
  assert.deepEqual([...decl.keys()].sort(), ["display", "margin", "max-width", "overflow-x"]);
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
  "a:focus-visible",
  "main:focus-visible",
];

test(":root declara os tokens de tema novos (sombra da pista, foco, color-scheme)", () => {
  const decl = regraUnica(":root");
  assert.deepEqual(decl.get("--sombra-borda"), ["rgba(0, 0, 0, 0.25)"]);
  assert.deepEqual(decl.get("--foco"), ["var(--link)"]);
  assert.deepEqual(decl.get("color-scheme"), ["light"]);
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
    .filter(([seletor]) => seletor !== ":root")
    .filter(([, corpo]) => COR.test(corpo))
    .map(([seletor]) => seletor);
  assert.deepEqual(fora, []);
});
