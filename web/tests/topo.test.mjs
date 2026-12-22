// Barra de navegação do topo em tela estreita (brief de 2026-12-12, tarefa 3): a quebra de linha
// cai ENTRE os links, nunca no meio do nome ("Processos do / Senado" a 375 px). Estes testes leem o
// `globals.css` real e provam as DECLARAÇÕES; que o navegador as aplica é a foto do CI a 375 px e,
// para a altura dos links, `web/e2e/alvo-de-toque.e2e.test.mjs`.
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
// valores são exatos: `gap: 0.4rem` (um valor) também afastaria na linha, mas abriria 0.4rem entre
// as linhas. 0.4rem na horizontal porque com 7 links e 0.5rem o botão de tema quebrava a 1280 px no
// tema claro (foto do CI); hoje
//abaixo de 64rem a coluna tem 640 px e os links já quebram entre si, e a
// partir de 64rem o topo ocupa a grade de 952 px (o comentário de `.topo nav` no CSS diz isso). O
// CONJUNTO de propriedades também é exato: `column-gap`, `flex-flow` ou `flex-direction` na mesma
// regra desfariam o efeito com as três lidas intactas.
// Não há `white-space: nowrap` nos links de propósito: no flex cada link já vai INTEIRO para a
// linha seguinte, e o `nowrap` só faria a página ganhar rolagem horizontal com texto ampliado.
test(".topo nav é flex com quebra de linha e afastamento de 0 na vertical e 0.4rem na horizontal", () => {
  const decl = regraUnica(".topo nav");
  assert.deepEqual(
    [decl.get("display"), decl.get("flex-wrap"), decl.get("gap")],
    [["flex"], ["wrap"], ["0 0.4rem"]]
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

// Alvo de toque (brief de 2026-12-12, achado 5: ~44 px, proposta do brief; o mínimo do WCAG 2.2,
// 2.5.8 AA, é 24 px, e os 44 px são do 2.5.5 AAA): o link é item de flex, então a altura é a da
// linha (1.5 × 16 px = 24 px, calculado, não medido) e o padding vertical de 0.625rem a leva a
// 44 px. Só na vertical: na horizontal o padding alargaria os links e faria a barra quebrar
// mais cedo (ver o comentário de `.topo nav`). O CONJUNTO
// de propriedades é exato: `display: contents`, `line-height`, `font` ou `position: absolute` na
// mesma regra desfariam o alvo com o padding intacto.
test(".topo nav a tem só padding vertical de 0.625rem e 0 na horizontal", () => {
  const decl = regraUnica(".topo nav a");
  assert.deepEqual(decl.get("padding"), ["0.625rem 0"]);
  assert.deepEqual([...decl.keys()], ["padding"]);
});

// Alvo de toque dos links Anterior/Próxima da paginação (`.paginas`, 6 telas), mesmo padrão da barra:
// o link é item de flex, a linha herdada tem 24 px e o padding vertical de 0.625rem a leva a 44 px
// (medido no navegador por `web/e2e/alvo-de-toque.e2e.test.mjs`). Só na vertical, e o CONJUNTO de
// propriedades é exato, pelos mesmos motivos de `.topo nav a`. Limites: `.paginas > a`,
// `.paginas *` e `.paginas :any-link` não são vistos aqui, mas a medição no carregamento os pega;
// `.paginas a:hover` e `.paginas a:focus-visible` NÃO são vistos por nenhum teste (a medição não
// passa o mouse nem foca).
test(".paginas a tem só padding vertical de 0.625rem e 0 na horizontal", () => {
  const decl = regraUnica(".paginas a");
  assert.deepEqual(decl.get("padding"), ["0.625rem 0"]);
  assert.deepEqual([...decl.keys()], ["padding"]);
});

// Com o link de 44 px, o "Página N de M" (item de flex esticado) ficava com o texto no topo da
// caixa, ~10 px acima do link (foto do CI do #1083). `align-items: center` os alinha. A altura real
// do alinhamento é medida por `alvo-de-toque.e2e.test.mjs`; aqui só a declaração.
test(".paginas centra os itens na vertical", () => {
  assert.deepEqual(regraUnica(".paginas").get("align-items"), ["center"]);
});

// Quem mais declara no link da barra (`.topo a`, `nav a`, `.topo nav>a`, `.topo nav a:hover`,
// `.topo :any-link`) pode desfazer o alvo ou alargar o link. O seletor é do link se tem `.topo` ou
// `nav` e um `a`, `:link` ou `:any-link` como elemento final de algum trecho; as propriedades
// são por prefixo (`padding-top`, `font`, `min-height`, `block-size`...).
// Limites conhecidos: (1) seletor sem `.topo` e sem `nav` (`header a`) não é visto; (2) o 24 px da
// linha vem de HERANÇA (`body { line-height: 1.5 }`, `html { font-size: 100% }`, `a { ... }`) e
// nada aqui a fixa: `body { line-height: 1.4 }` daria 42,4 px com tudo verde. Quem a pega é a
// medição no navegador (`web/e2e/alvo-de-toque.e2e.test.mjs`), no job `ponta-a-ponta`, que NÃO é
// exigido no ruleset: não bloqueia o merge. (3) `:not(...)` e seletores de atributo sem `.topo` ou
// `nav` não são vistos; `nav.outro a` é visto (falso positivo, a regra de outra barra seria acusada).
const SELETOR_DO_LINK =
  /(\.topo|\bnav\b)(.*(^|[\s>+~])(a|:any-link|:link|\*)(?![\w-])|.*(:is\(|:where\(|\[))/;
const PROP_DO_ALVO =
  /^(padding|margin|font|line-height|display|position|transform|scale|zoom|all$|(min-|max-)?(height|block-size))/;
function mexeNoAlvo(seletor, corpo) {
  if (seletor === ".topo nav a") return [];
  if (!SELETOR_DO_LINK.test(seletor)) return [];
  return [...declaracoes(corpo).keys()]
    .filter((prop) => PROP_DO_ALVO.test(prop))
    .map((prop) => `${seletor}: ${prop}`);
}

// Controle do filtro, sobre seletores escritos no teste: o CSS real não tem nenhuma outra regra
// do link, então sem este teste o laço do próximo roda zero vezes e um filtro quebrado passa.
test("o filtro do alvo pega as formas de desfazer o alvo e deixa passar o resto", () => {
  const pega = [
    ".topo a",
    "nav a",
    ".topo nav>a",
    ".topo nav > a",
    ".topo nav a:hover",
    ".topo nav a:focus-visible",
    ".topo :any-link",
    ".topo nav :link",
    ".topo nav *",
    ".topo nav > *",
    ".topo :where(a)",
    ".topo nav :is(a)",
    ".topo nav [href]",
  ];
  const errados = pega.filter((s) => mexeNoAlvo(s, "padding: 0").length !== 1);
  assert.deepEqual(errados, [], "deviam ser pegos");
  const props = ["padding-top", "padding-bottom", "font", "min-height", "block-size", "margin-top"];
  for (const prop of [...props, "position", "all", "scale"]) {
    assert.equal(mexeNoAlvo(".topo nav a:hover", `${prop}: 0`).length, 1, prop);
  }
  const passa = [".topo p", ".topo nav", ".topo", ".rodape a", ".pular", "main"];
  const sobra = passa.filter((s) => mexeNoAlvo(s, "padding: 0").length !== 0);
  assert.deepEqual(sobra, [], "não deviam ser pegos");
  assert.deepEqual(mexeNoAlvo(".topo nav a", "padding: 0"), [], "a própria regra do alvo é isenta");
});

test("nenhuma outra regra do link da barra mexe em tamanho, afastamento, display ou posição", () => {
  const quem = regrasDoCss().flatMap(([seletor, corpo]) => mexeNoAlvo(seletor, corpo));
  assert.deepEqual(quem, []);
});
