// Tabelas largas em tela estreita (brief de 2026-12-12, tarefa 3, fatia 2b): a rolagem horizontal
// mora numa região (`.rolagem`) que recebe foco, e a tabela dentro dela volta a ser `display: table`.
// Estes testes leem o `globals.css` real e provam as DECLARAÇÕES; que o navegador as aplica seria a
// foto do CI a 375 px, e o CI não fotografa nenhuma das 4 tabelas largas (deputado, processo e
// senador não estão no `semear_camara.py`). O analisador é mínimo e não entende `;`, `{` ou `}`
// dentro de aspas nem `url(data:…)` (o `globals.css` não tem). É cópia do de `topo.test.mjs`, que
// não exporta os auxiliares e rodaria os próprios testes se fosse importado.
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
  assert.deepEqual([...decl.keys()].sort(), ["margin", "max-width", "overflow-x"]);
});

// Dentro da região a tabela é `display: table`: com `display: block` (o `.tabela` das tabelas sem
// região) ela encolheria ao conteúdo e perderia, em alguns navegadores, o papel de tabela. A regra
// vale só com a região de pai: as tabelas estreitas, sem região, ficam como estavam.
test(".rolagem .tabela é display: table e sem margem própria (a margem é da região)", () => {
  const decl = regraUnica(".rolagem .tabela");
  assert.deepEqual([decl.get("display"), decl.get("margin")], [["table"], ["0"]]);
  assert.deepEqual([...decl.keys()].sort(), ["display", "margin"]);
});

// A região recebe foco por `tabindex="0"`: sem contorno visível quem usa o teclado não vê onde está.
test(".rolagem:focus-visible tem contorno visível, como os links", () => {
  const decl = regraUnica(".rolagem:focus-visible");
  const contorno = decl.get("outline");
  assert.ok(contorno, "sem `outline` no foco da região");
  assert.equal(contorno.length, 1);
  assert.ok(!/^(none|0)\b/.test(contorno[0]), `contorno apagado: ${contorno[0]}`);
});
