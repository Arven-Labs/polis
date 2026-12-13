// Barra de navegação do topo em tela estreita (brief de 2026-12-12, tarefa 3): a quebra de linha
// cai ENTRE os links, nunca no meio do nome ("Processos do / Senado" a 375 px). Estes testes leem o
// `globals.css` real e provam as DECLARAÇÕES; que o navegador as aplica é a foto do CI a 375 px.
// O analisador é mínimo e não entende `;`, `{` ou `}` dentro de aspas nem `url(data:…)` (o
// `globals.css` não tem). É cópia de `fontes.test.mjs`, que não exporta os auxiliares e rodaria os
// próprios testes se fosse importado.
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

// No flex o espaço em branco entre os `<a>` do JSX some, então o afastamento vem do `gap`. Os
// valores são exatos: `gap: 0.5rem` (um valor) também afastaria na linha, mas abriria 0.5rem entre
// as linhas. 0.5rem na horizontal porque 1rem fazia a barra passar da coluna de 704 px (telas de
// 736 px para cima; foto do CI). O CONJUNTO de propriedades também é exato: `column-gap`,
// `flex-flow` ou `flex-direction` na mesma regra desfariam o efeito com as três lidas intactas.
// Não há `white-space: nowrap` nos links de propósito: no flex cada link já vai INTEIRO para a
// linha seguinte, e o `nowrap` só faria a página ganhar rolagem horizontal com texto ampliado.
test(".topo nav é flex com quebra de linha e afastamento de 0 na vertical e 0.5rem na horizontal", () => {
  const decl = regraUnica(".topo nav");
  assert.deepEqual(
    [decl.get("display"), decl.get("flex-wrap"), decl.get("gap")],
    [["flex"], ["wrap"], ["0 0.5rem"]]
  );
  assert.deepEqual([...decl.keys()].sort(), ["display", "flex-wrap", "gap", "margin-top"]);
});

// Conjunto exato, no escopo `.topo`: quebra, direção ou afastamento declarados em outro seletor do
// topo (o descritor `.topo p`, os links `.topo nav a`) mexem na barra. Limite conhecido: um
// seletor sem `.topo` (`header nav`, `nav[aria-label]`) não é visto; exige construção deliberada.
const DA_QUEBRA = [
  "white-space",
  "text-wrap",
  "text-wrap-mode",
  "flex-wrap",
  "flex-flow",
  "flex-direction",
  "column-gap",
  "row-gap",
];
test("só .topo nav declara quebra, direção e afastamento no topo, e só flex-wrap", () => {
  const quem = [];
  for (const [seletor, corpo] of regrasDoCss()) {
    if (!seletor.includes(".topo")) continue;
    const decl = declaracoes(corpo);
    for (const prop of DA_QUEBRA) {
      if (decl.has(prop)) quem.push(`${seletor}: ${prop}`);
    }
  }
  assert.deepEqual(quem.sort(), [".topo nav: flex-wrap"]);
});

// Alvo de toque (brief de 2026-12-12, achado 5; WCAG 2.2, 2.5.8): o link é item de flex, então a
// altura é a da linha (1.5 × 16 px = 24 px, calculado, não medido) e o padding vertical de
// 0.625rem a leva a 44 px. Só na vertical: na horizontal o padding alargaria os 5 links e faria
// "Proposições da Câmara" cair para uma 2ª linha a partir de 736 px (ver o comentário de
// `.topo nav`). O CONJUNTO de propriedades é exato: `display: inline` tiraria o link de item de
// flex e o padding vertical deixaria de aumentar a área.
test(".topo nav a tem só padding vertical de 0.625rem e 0 na horizontal", () => {
  const decl = regraUnica(".topo nav a");
  assert.deepEqual(decl.get("padding"), ["0.625rem 0"]);
  assert.deepEqual([...decl.keys()], ["padding"]);
});

// Quem mais declara no link da barra (`.topo a`, `nav a`, `.topo nav a:hover`) pode desfazer o
// alvo ou alargar o link. Limite conhecido: um seletor sem `.topo` e sem `nav` (`header a`) não é
// visto.
const DO_ALVO = [
  "padding",
  "padding-block",
  "padding-inline",
  "margin",
  "display",
  "height",
  "max-height",
  "line-height",
  "font-size",
];
test("nenhuma outra regra do link da barra mexe em tamanho, afastamento ou display", () => {
  const quem = [];
  for (const [seletor, corpo] of regrasDoCss()) {
    if (seletor === ".topo nav a") continue;
    if (!/(\.topo|nav)[^,]* a\b/.test(seletor)) continue;
    const decl = declaracoes(corpo);
    for (const prop of DO_ALVO) {
      if (decl.has(prop)) quem.push(`${seletor}: ${prop}`);
    }
  }
  assert.deepEqual(quem, []);
});
