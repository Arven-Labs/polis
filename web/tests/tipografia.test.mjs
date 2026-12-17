// Escala tipográfica e peso do dado (brief de 2026-12-12, §3 "Tipografia"; P-28, fatia 6): h1,
// h2, h3, corpo e nota/dica usam os tokens do `:root`, e o dado usa o peso 380 no tema escuro
// (400 no claro e na impressão). Os valores literais dos tokens (380/400 e os tamanhos) ficam nas
// tabelas `ESCURO`/`IMPRESSAO` de `tabelas.test.mjs`; aqui se prova que cada regra usa o token e
// que nenhum atalho (`font`, `all`) o anula. Estes testes leem o `globals.css` real e provam as
// DECLARAÇÕES; a aparência renderizada só se vê nas fotos do CI. Limite: `.rodape` e `.detalhe`
// seguem com 0.9rem cru, fora da escala do brief. O analisador é mínimo e não entende `;`, `{` ou
// `}` dentro de aspas nem `url(data:…)` (o `globals.css` não tem). É cópia do de `fichas.test.mjs`.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const CSS = fileURLToPath(new URL("../app/globals.css", import.meta.url));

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

test("h1, h2, h3, .nota e .dica usam os tokens da escala e não têm atalho que os anule", () => {
  const esperado = {
    h1: ["font-size", "line-height", "margin", "overflow-wrap"],
    h2: ["font-size", "margin"],
    h3: ["font-size", "margin"],
    ".nota": [
      "color",
      "font-family",
      "font-feature-settings",
      "font-size",
      "font-weight",
      "line-height",
      "margin",
    ],
    ".dica": ["color", "font-size"],
  };
  const tokens = {
    h1: "var(--tamanho-h1)",
    h2: "var(--tamanho-h2)",
    h3: "var(--tamanho-h3)",
    ".nota": "var(--tamanho-nota)",
    ".dica": "var(--tamanho-nota)",
  };
  const errados = [];
  for (const [seletor, token] of Object.entries(tokens)) {
    const decl = regraUnica(seletor);
    const valor = decl.get("font-size")?.join();
    if (valor !== token) errados.push(`${seletor}: font-size ${valor ?? "ausente"}, esperava ${token}`);
    const chaves = [...decl.keys()].sort().join(", ");
    if (chaves !== esperado[seletor].join(", ")) {
      errados.push(`${seletor}: propriedades [${chaves}], esperava [${esperado[seletor].join(", ")}]`);
    }
  }
  assert.deepEqual(errados, []);
});

test("o body usa o tamanho do corpo e o peso do dado como tokens, sem atalho que os anule", () => {
  const decl = regraUnica("body");
  assert.deepEqual([...decl.keys()].sort(), [
    "background",
    "color",
    "font-family",
    "font-size",
    "font-weight",
    "line-height",
    "margin",
  ]);
  assert.deepEqual(
    [decl.get("font-size"), decl.get("font-weight")],
    [["var(--tamanho-corpo)"], ["var(--peso-dado)"]],
  );
});

// A voz do polis é 400 (brief, §3 "Pesos"; ADR 0014): não herda o 380 do dado no escuro. O
// `.resultados .nota` volta a herdar o peso do dado (é dado, não voz do polis).
test("a voz do polis (.nota e .aviso) fica em peso 400; .resultados .nota herda o dado", () => {
  const errados = [];
  for (const seletor of [".nota", ".aviso"]) {
    const decl = regraUnica(seletor);
    if ((decl.get("font-weight") ?? []).join() !== "400") {
      errados.push(`${seletor}: font-weight ${(decl.get("font-weight") ?? []).join() || "ausente"}`);
    }
    for (const atalho of ["font", "all"]) {
      if (decl.has(atalho)) errados.push(`${seletor}: atalho ${atalho}`);
    }
  }
  const dados = regraUnica(".resultados .nota");
  if ((dados.get("font-weight") ?? []).join() !== "inherit") {
    errados.push(`.resultados .nota: font-weight ${(dados.get("font-weight") ?? []).join() || "ausente"}`);
  }
  assert.deepEqual(errados, []);
});
