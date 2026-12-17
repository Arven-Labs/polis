// Escala tipográfica e peso do dado (brief de 2026-12-12, §3 "Tipografia"; P-28, fatia 6): h1,
// h2, h3, corpo e nota/dica usam os tokens do `:root`, e o dado usa o peso 380 no tema escuro
// (400 no claro e na impressão). Estes testes leem o `globals.css` real e provam as DECLARAÇÕES; a
// aparência renderizada só se vê nas fotos do CI. O analisador é mínimo e não entende `;`, `{` ou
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

test("h1, h2, h3, .nota e .dica usam os tokens da escala", () => {
  const errados = [];
  for (const [seletor, token] of [
    ["h1", "var(--tamanho-h1)"],
    ["h2", "var(--tamanho-h2)"],
    ["h3", "var(--tamanho-h3)"],
    [".nota", "var(--tamanho-nota)"],
    [".dica", "var(--tamanho-nota)"],
  ]) {
    const achadas = regrasDoCss().filter(([s]) => s === seletor);
    if (achadas.length !== 1) {
      errados.push(`${seletor}: ${achadas.length} regras, esperava 1`);
      continue;
    }
    const valor = declaracoes(achadas[0][1]).get("font-size")?.join();
    if (valor !== token) errados.push(`${seletor}: font-size ${valor ?? "ausente"}, esperava ${token}`);
  }
  assert.deepEqual(errados, []);
});

test("o body usa o tamanho do corpo e o peso do dado como tokens", () => {
  const decl = regraUnica("body");
  assert.deepEqual(
    [decl.get("font-size"), decl.get("font-weight")],
    [["var(--tamanho-corpo)"], ["var(--peso-dado)"]],
  );
});
