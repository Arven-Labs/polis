// Margem das notas (P-28, brief de 2026-12-12, tarefa 3): na tela a partir de 64rem a coluna de texto tem
// 40rem, as `.nota` filhas diretas de `main` e as filhas diretas de seções fora de ficha
// (`main > section:not(.candidatura) > .nota`, hoje as da `/busca/`) vão para uma margem de 17rem
// à direita (float com margem negativa) e as tabelas largas ocupam texto + margem com
// `clear: both`. Na tela abaixo de 64rem (e sempre na impressão) fica uma coluna só. Estes testes leem o
// `globals.css` real e provam as DECLARAÇÕES;
// que o Chrome as aplica é `web/e2e/margem.e2e.test.mjs` (as fotos do CI mostram 320, 375, 1280
// e 1440 px). O analisador é mínimo e não entende `;`, `{` ou `}` dentro de aspas nem `url(data:…)`
// (o `globals.css` não tem). É cópia de `topo.test.mjs`, que não exporta os auxiliares.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const CSS = fileURLToPath(new URL("../app/globals.css", import.meta.url));

const semComentarios = (texto) => texto.replace(/\/\*[\s\S]*?\*\//g, "");

// A parte do texto antes e depois do bloco `@media screen and (min-width: 64rem) { … }`, com chaves casadas à
// mão. Mais de um bloco (ou nenhum) é erro: o teste não escolhe entre dois.
function partesDoBloco(abre) {
  const css = semComentarios(readFileSync(CSS, "utf8"));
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
    todo: css,
    dentro: css.slice(inicios[0] + abre.length, fim - 1),
    fora: css.slice(0, inicios[0]) + css.slice(fim),
    inicio: inicios[0],
  };
}

// Regras de um trecho sem blocos aninhados: [lista de seletores normalizada, corpo]. A lista é
// preservada inteira (separar em regras deixaria passar um seletor de fora sem a margem).
function regras(texto) {
  const saida = [];
  for (const [, seletores, corpo] of texto.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const lista = seletores
      .split(",")
      .map((s) => s.trim().replace(/\s+/g, " "))
      .join(", ");
    saida.push([lista, corpo]);
  }
  return saida;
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

const comoTexto = (decl) => Object.fromEntries([...decl].map(([nome, valores]) => [nome, valores.join(" ")]));

function regraDaLista(texto, lista) {
  const achadas = regras(texto).filter(([seletores]) => seletores === lista);
  assert.equal(achadas.length, 1, `deve haver uma só regra "${lista}", há ${achadas.length}`);
  return declaracoes(achadas[0][1]);
}

const ABRE = "@media screen and (min-width: 64rem) {";
const partes = () => partesDoBloco(ABRE);

// O brief escreve o breakpoint à mão (64rem = 1024 px) porque media query não lê variável CSS.
// As regras base da grade vêm antes do bloco: com a mesma especificidade, a última vence. O bloco
// fica no nível de cima (profundidade de chaves zero): dentro de outro `@media` (print, por
// exemplo) não valeria na tela. A query leva `screen`: na impressão em paisagem (A4, ~1047 px
// imprimíveis, acima de 64rem) a largura de página não pode herdar a margem de 17rem; a impressão
// fica numa coluna só (medido em `web/e2e/impressao.e2e.test.mjs`). E há uma só ocorrência da
// forma normalizada `@media screen and (min-width: 64rem)` no arquivo.
test("a margem só liga em @media screen and (min-width: 64rem), no nível de cima e depois das regras base", () => {
  const { todo, dentro, inicio } = partes();
  assert.ok(inicio > 0, "premissa: o bloco não é o começo do arquivo");
  const antes = todo.slice(0, inicio);
  assert.equal(
    (antes.match(/\{/g) ?? []).length - (antes.match(/\}/g) ?? []).length,
    0,
    "o bloco de 64rem está no nível de cima do CSS",
  );
  const queries = [...todo.matchAll(/@media[^{]*\b64rem\b[^{]*\{/g)].map((m) =>
    m[0].replace(/\s+/g, " ").trim(),
  );
  assert.deepEqual(queries, ["@media screen and (min-width: 64rem) {"], "uma só media query de 64rem, com screen");
  assert.match(antes, /\.topo,\s*\.rodape,\s*main\s*\{/);
  assert.ok(dentro.includes("main > .nota"), "premissa: o bloco tem a regra da nota");
});

// A aritmética da coluna (40rem de conteúdo + 1rem de padding de cada lado) depende do
// `box-sizing: border-box` global; sem ele o `max-width` somaria o padding e a coluna teria 42rem
// de texto. Exige UMA regra `*`: uma segunda, depois, com `content-box` desfaria o box-sizing sem
// aparecer num `find`. O e2e de 1440 px mede a largura computada.
test("o box-sizing global é border-box e há uma só regra `*`", () => {
  const { fora } = partes();
  const globais = regras(fora).filter(([seletores]) => seletores === "*");
  assert.equal(globais.length, 1, `deve haver uma só regra "*", há ${globais.length}`);
  assert.deepEqual(declaracoes(globais[0][1]).get("box-sizing"), ["border-box"]);
});

// Abaixo de 64rem tudo fica numa coluna só: topo, rodapé e main têm a coluna de texto (40rem) mais
// o padding de 1rem de cada lado (box-sizing: border-box é global). O conjunto de propriedades é
// exato: um `width` ou um `padding-right` a mais mudaria a coluna.
test("a base é uma coluna só: topo, rodapé e main têm a coluna de texto mais o padding", () => {
  const { fora } = partes();
  const decl = regraDaLista(fora, ".topo, .rodape, main");
  assert.deepEqual(comoTexto(decl), {
    "max-width": "calc(var(--coluna-texto) + 2rem)",
    margin: "0 auto",
    padding: "1rem",
  });
});

// Na tela a partir de 64rem topo e rodapé ocupam a grade inteira (texto + vão + margem: 59.5rem de
// conteúdo, 61.5rem com o padding) e `main` reserva a margem no `padding-right`, então a caixa de
// conteúdo dela fica em 40rem. É nessa reserva que o float da nota (com margem negativa) entra;
// `display: flow-root` fecha o BFC para a altura de `main` incluir o float (sem ele uma nota que
// passe do último conteúdo em fluxo invade o rodapé).
test("na tela a partir de 64rem topo e rodapé ocupam texto + margem e main reserva a margem no padding", () => {
  const { dentro } = partes();
  assert.deepEqual(comoTexto(regraDaLista(dentro, ".topo, .rodape, main")), {
    "max-width": "calc(var(--coluna-texto) + var(--vao) + var(--coluna-margem) + 2rem)",
  });
  assert.deepEqual(comoTexto(regraDaLista(dentro, "main")), {
    display: "flow-root",
    "padding-right": "calc(1rem + var(--vao) + var(--coluna-margem))",
  });
});

// A nota filha direta de main e a nota direta de uma seção fora de ficha (a `/busca/`) saem da
// coluna e vão para a margem: float à direita, 17rem de largura e margem negativa de (vão +
// margem) para atravessar a reserva. `clear: right` a desce quando outra nota já ocupa a margem. O
// conjunto de propriedades é exato: `position: absolute`, `right` ou `display` desfariam a nota sem
// mexer nas quatro lidas.
test("as .nota de main e das seções fora de ficha vão para a margem: float à direita, 17rem, margem negativa", () => {
  const { dentro, fora } = partes();
  const NOTAS_DA_MARGEM = "main > .nota, main > section:not(.candidatura) > .nota";
  assert.deepEqual(comoTexto(regraDaLista(dentro, NOTAS_DA_MARGEM)), {
    float: "right",
    clear: "right",
    width: "var(--coluna-margem)",
    margin: "0 calc(-1 * (var(--vao) + var(--coluna-margem))) 1rem 0",
  });
  // Só essas notas vão para a margem: dentro do bloco, este é o único seletor com `float`; fora
  // dele, nenhuma regra flutua nada.
  const comFloat = (texto) =>
    regras(texto)
      .filter(([, corpo]) => declaracoes(corpo).has("float"))
      .map(([seletores]) => seletores);
  assert.deepEqual(comFloat(dentro), [NOTAS_DA_MARGEM]);
  assert.deepEqual(comFloat(fora), []);
});

// Tabelas largas ocupam texto + margem (59.5rem). `main > .tabela-larga` pega as tabelas longas
// sem região (Tramitações, Votantes, Informes) e `main .rolagem` a região das fichas (deputado e
// senador); as estreitas de 2 colunas (Totais, Contagem) ficam na coluna de texto. `clear: both`
// as desce abaixo de uma nota que ainda esteja na margem.
test("tabelas largas (main > .tabela-larga e a região .rolagem) ocupam texto + margem com clear: both", () => {
  const { dentro } = partes();
  assert.deepEqual(comoTexto(regraDaLista(dentro, "main > .tabela-larga, main .rolagem")), {
    width: "calc(var(--coluna-texto) + var(--vao) + var(--coluna-margem))",
    "max-width": "none",
    clear: "both",
  });
  // Nenhum outro seletor do bloco alarga tabela/região (o `.tabela` dentro de `.rolagem` continua
  // com a largura que já tinha): o único com `width` sobre tabela/região é a regra acima.
  const alargam = regras(dentro)
    .filter(([seletores]) => /\.(tabela|rolagem)\b/.test(seletores))
    .filter(([, corpo]) => declaracoes(corpo).has("width") || declaracoes(corpo).has("max-width"))
    .map(([seletores]) => seletores);
  assert.deepEqual(alargam, ["main > .tabela-larga, main .rolagem"]);
});

// A nota dentro de uma ficha (`.candidatura`) NÃO vai para a margem: fica na coluna, com a voz do
// polis (a serifa de `.nota`) e um fio à esquerda, como o `.aviso`. O conjunto de propriedades é
// exato: um `background` a transformaria em caixa; `border` desfaria o fio.
test("a .nota dentro de .candidatura fica na coluna, com fio à esquerda de 4px", () => {
  const { dentro, fora } = partes();
  assert.deepEqual(comoTexto(regraDaLista(fora, ".candidatura .nota")), {
    "border-left": "4px solid var(--texto-suave)",
    "padding-left": "0.75rem",
  });
  // Nenhuma regra do bloco de 64rem mira a nota da ficha: quem vai para a margem é só a regra das
  // notas de main e das seções fora de ficha (o `:not(.candidatura)` exclui a ficha; a semântica
  // desse `:not` no navegador é provada pelo e2e de 1440 px do deputado, e a mutação que o tira
  // deve derrubá-lo).
  const daMargem = regras(dentro)
    .map(([seletores]) => seletores)
    .filter((seletores) => /(^|[\s,>])\.nota\b/.test(seletores));
  assert.deepEqual(daMargem, ["main > .nota, main > section:not(.candidatura) > .nota"]);
});
