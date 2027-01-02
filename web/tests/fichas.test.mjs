// Ficha e origem (brief de 2026-12-12, tarefa 3, "Forma"; origem compacta na Sessão 223): a ficha
// (`.candidatura`) perde borda e raio e ganha um traço de 2 px de `--texto` no topo; `.origem` é um
// bloco compacto sem caixa cinza. Estes testes leem o `globals.css` real e provam as DECLARAÇÕES.
// As fotos do CI cobrem a `.origem` e a `.candidatura` do deputado e do senador; a ficha de pessoa
// não é fotografada. O analisador é mínimo e não entende `;`, `{` ou `}` dentro de aspas nem
// `url(data:…)` (o `globals.css` não tem). É cópia de `topo.test.mjs` (que por sua vez copia
// `fontes.test.mjs`): os auxiliares não são exportados e importar o arquivo rodaria os testes dele.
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

// O traço é `var(--texto)` (o token), não o hex: mudar a tinta num lugar muda a ficha junto. O
// CONJUNTO de propriedades é exato: um `border`, um `box-shadow` ou um `outline` na mesma regra
// devolveriam a moldura com as três lidas intactas. O `padding` é `1rem 0`: só o horizontal sai,
// porque sem moldura 1rem de cada lado recuaria o texto da ficha em relação aos títulos fora
// dela; o de baixo fica, também para a margem do último filho não colapsar com a da ficha.
test(".candidatura é uma ficha: traço de 2px de tinta no topo, sem moldura nem raio", () => {
  const decl = regraUnica(".candidatura");
  assert.deepEqual(
    [decl.get("border-top"), decl.get("padding"), decl.get("margin")],
    [["2px solid var(--texto)"], ["1rem 0"], ["0 0 2rem"]]
  );
  assert.deepEqual([...decl.keys()].sort(), ["border-top", "margin", "padding"]);
});

// A origem é compacta (brief de 2026-12-12, "o bloco de origem, que fica compacto"; P-28): sem a
// caixa cinza, texto em `--texto-suave` de 0.875rem, linhas em grid curto (8rem) e sem borda. O
// CONJUNTO de propriedades é exato: um `background` diferente de `none` ou um `padding` diferente
// de `0` devolveria o cartão, e o mapa pega propriedade a mais (`border-radius`, `border`).
test(".origem é um bloco compacto: sem fundo nem recuo, texto suave de 0.875rem", () => {
  const decl = regraUnica(".origem");
  assert.deepEqual(
    Object.fromEntries([...decl].map(([nome, valores]) => [nome, valores.join()])),
    {
      "margin-top": "0.75rem",
      padding: "0",
      background: "none",
      color: "var(--texto-suave)",
      "font-size": "0.875rem",
      "line-height": "1.5",
    },
  );
});

test(".origem tem título menor, linhas em grid curto e alvo de toque de 24 px no link", () => {
  // O título é `h2` no bloco da página inteira e `h3` dentro de uma seção: a aparência é a mesma.
  for (const seletor of [".origem h2", ".origem h3"]) {
    const titulo = regraUnica(seletor);
    assert.deepEqual(
      Object.fromEntries([...titulo].map(([nome, valores]) => [nome, valores.join()])),
      { margin: "0 0 0.25rem", "font-size": "0.95rem" },
      seletor,
    );
  }
  const linha = regraUnica(".origem dl > div");
  assert.deepEqual(Object.fromEntries([...linha].map(([nome, valores]) => [nome, valores.join()])), {
    "grid-template-columns": "8rem 1fr",
    gap: "0.25rem 0.75rem",
    padding: "0.15rem 0",
    "border-bottom": "none",
  });
  // 14 px × 1.5 = 21 px de linha; + 2 × 0.15rem = 25,8 px de caixa (>= 24 px do WCAG 2.2 2.5.8).
  const link = regraUnica(".origem a");
  assert.deepEqual(Object.fromEntries([...link].map(([nome, valores]) => [nome, valores.join()])), {
    display: "inline-block",
    "padding-block": "0.15rem",
  });
});

// Moldura, recuo ou background de cartão na ficha ou na origem (o sujeito é o composto mais à
// direita: `section.candidatura`, `main .origem`, uma regra dentro de `@media`) e na linha da
// origem (`main .origem dl > div`). Só o `border-top` e o `padding` de `.candidatura` são permitidos;
// as 5 regras de `.origem` são pinadas por igualdade acima. Um descendente que não seja a linha da
// origem (`.origem a:focus-visible`, `.candidatura dl > div`) fica livre: o anel de foco e o
// separador de linha não são cartão.
// Limite conhecido: um seletor sem `candidatura` nem `origem` no sujeito (`section`, `main
// section`, `[class~="candidatura"]`) não é visto; `-webkit-box-shadow` e `filter: drop-shadow` também
// não. Exige construção deliberada ou um estilo genérico em `section`, que hoje não existe.
test("só .candidatura declara o traço e o recuo da ficha, e nenhum sujeito ficha ou origem tem moldura", () => {
  const PINADAS = new Set([".origem", ".origem h2", ".origem h3", ".origem dl > div", ".origem a"]);
  const CARTAO = /^(?:background|padding|all)|^border|^outline|^box-shadow/;
  const quem = [];
  for (const [seletor, corpo] of regrasDoCss()) {
    const sujeito = seletor.split(/[\s>+~]+/).at(-1);
    const daFicha = sujeito.includes("candidatura");
    const daOrigem =
      sujeito.includes("origem") || (seletor.includes(".origem") && /\b(?:dl|div)\b/.test(sujeito));
    if (!daFicha && !daOrigem) continue;
    if (!daFicha && PINADAS.has(seletor)) continue; // as 5 regras acima são pinadas por igualdade
    for (const prop of declaracoes(corpo).keys()) {
      const moldura = prop.startsWith("border") || prop.startsWith("outline") || prop === "box-shadow";
      const recuo = daFicha && prop.startsWith("padding");
      const cartao = CARTAO.test(prop);
      const permitida = seletor === ".candidatura" && (prop === "border-top" || prop === "padding");
      if ((moldura || recuo || cartao) && !permitida) quem.push(`${seletor}: ${prop}`);
    }
  }
  assert.deepEqual(quem, []);
});
