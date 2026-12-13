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
    for (const seletor of seletores.split(",")) regras.push([seletor.trim(), corpo]);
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

// No flex o espaço em branco entre os `<a>` do JSX some, então o afastamento vem do `gap`. O valor
// é exato: `gap: 0.5rem` (um valor) também afastaria na linha, mas abriria 0.5rem entre as linhas.
// 0.5rem na horizontal porque 1rem fazia a barra passar da coluna a 1440 px (foto do CI).
test(".topo nav é flex com quebra de linha e afastamento de 0 na vertical e 0.5rem na horizontal", () => {
  const decl = regraUnica(".topo nav");
  assert.deepEqual(
    [decl.get("display"), decl.get("flex-wrap"), decl.get("gap")],
    [["flex"], ["wrap"], ["0 0.5rem"]]
  );
});

test(".topo nav a não quebra o nome do link no meio", () => {
  assert.deepEqual(regraUnica(".topo nav a").get("white-space"), ["nowrap"]);
});

// Conjunto exato, no escopo `.topo`: um `white-space: nowrap` no `.topo p` (o descritor) ou no
// próprio `nav` não é o que se quer, e `flex-wrap` em outro seletor do topo também não.
test("só .topo nav (flex-wrap) e .topo nav a (white-space) declaram quebra no topo", () => {
  const quem = [];
  for (const [seletor, corpo] of regrasDoCss()) {
    if (!seletor.includes(".topo")) continue;
    const decl = declaracoes(corpo);
    for (const prop of ["white-space", "flex-wrap"]) {
      if (decl.has(prop)) quem.push(`${seletor}: ${prop}`);
    }
  }
  assert.deepEqual(quem.sort(), [".topo nav a: white-space", ".topo nav: flex-wrap"]);
});
