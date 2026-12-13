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
  // Conjunto exato: as 6 propriedades da pista de rolagem (abaixo) e `container-type` entram aqui.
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
// Limite: o teste prova a declaração; que o navegador a aplica e que a sombra se vê, só a foto do CI.
function camadas(valor) {
  return valor.split(/,\s*(?=linear-gradient)/);
}

test(".rolagem tem cobertura presa ao conteúdo (cor do fundo) por cima de sombra presa à caixa", () => {
  const decl = regraUnica(".rolagem");
  const imagens = camadas(decl.get("background-image")?.[0] ?? "");
  assert.equal(imagens.length, 4, "são 4 camadas: 2 de cobertura e 2 de sombra");
  const cobertura = imagens.slice(0, 2);
  const sombra = imagens.slice(2);
  assert.ok(
    cobertura.every((c) => c.includes("var(--fundo)") && !/rgba?\(|#/.test(c)),
    `a cobertura usa só var(--fundo): ${cobertura}`,
  );
  assert.ok(
    sombra.every((c) => /rgba\(0, 0, 0, 0?\.\d+\)/.test(c) && !c.includes("var(--fundo)")),
    `a sombra é preta translúcida, não o fundo: ${sombra}`,
  );
  assert.deepEqual(decl.get("background-attachment"), ["local, local, scroll, scroll"]);
  assert.deepEqual(decl.get("background-repeat"), ["no-repeat"]);
  assert.equal(decl.get("background-position")[0].split(",").length, 4);
  assert.equal(decl.get("background-size")[0].split(",").length, 4);
});

// A cobertura é mais larga que a sombra, senão uma nesga da sombra escapa por baixo dela com a
// tabela no começo da rolagem. Tamanho em `rem`, como o resto do arquivo.
test(".rolagem: a cobertura é mais larga que a sombra", () => {
  const tamanhos = regraUnica(".rolagem")
    .get("background-size")[0]
    .split(",")
    .map((t) => Number.parseFloat(t.trim()));
  assert.ok(tamanhos.every((n) => Number.isFinite(n) && n > 0), `tamanhos lidos: ${tamanhos}`);
  assert.ok(tamanhos[0] > tamanhos[2] && tamanhos[1] > tamanhos[3], `tamanhos: ${tamanhos}`);
});

// A legenda não rola: sem isto ela tem a largura da tabela larga (~700 px) e, rolando junto, sai
// cortada a 375 px. `100cqw` é a largura da região (contêiner), não a da tabela. Só nas tabelas COM
// região; a regra de `.tabela caption` das estreitas fica como estava. Não medido: `sticky` em
// `<caption>` e `cqw` dentro de `overflow-x: auto`; a prova é a foto do CI a 375 px.
test(".rolagem caption fica fixa à esquerda com a largura da região", () => {
  const decl = regraUnica(".rolagem caption");
  assert.deepEqual(
    [decl.get("position"), decl.get("left"), decl.get("width")],
    [["sticky"], ["0"], ["100cqw"]],
  );
  assert.deepEqual([...decl.keys()].sort(), ["left", "position", "width"]);
  assert.deepEqual(regraUnica(".rolagem").get("container-type"), ["inline-size"]);
});

test(".tabela caption (tabelas sem região) não ganha `sticky`", () => {
  const decl = regraUnica(".tabela caption");
  assert.equal(decl.get("position"), undefined);
  assert.equal(decl.get("width"), undefined);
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
