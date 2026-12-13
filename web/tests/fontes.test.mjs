// Fontes próprias (ADR 0014, Atualização da Sessão 200): Atkinson Hyperlegible Next no dado e
// Source Serif 4 (em `.nota` e `.aviso`, a voz do polis). Prova o que o build entrega, não só o que o
// repositório guarda: os arquivos versionados são os do release, o build os põe em
// `/_next/static/media/` sem alterar um byte, o `@font-face` só aponta para o próprio site (um
// CDN de fonte mandaria o IP de quem visita a terceiros, ADR 0005) e o `body` usa a Atkinson
// primeiro, com `system-ui` de reserva. A aparência na tela só o dono vê.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

import { iniciarNext } from "./helpers.mjs";

const APP = fileURLToPath(new URL("../app/", import.meta.url));
const ESTATICOS = fileURLToPath(new URL("../.next/static/", import.meta.url));

// Valores copiados do ADR 0014 (Atualização da Sessão 200), medidos na VM no release oficial.
// O arquivo da Atkinson mudou de nome ao entrar no repo (`[wght]` vira `wght`, para o colchete não
// ser lido como padrão de caminho); o conteúdo é o mesmo, byte a byte.
const ATKINSON = {
  arquivo: "fontes/atkinson-hyperlegible-next/AtkinsonHyperlegibleNext-wght.woff2",
  bytes: 48188,
  sha: "abde1ad5cf78b9ac575ef90d991f2e9101eb0b3b6668bde9a00e2e1e27d99afd",
  licenca: "fontes/atkinson-hyperlegible-next/OFL.txt",
  shaLicenca: "aca6a428580965d2297d1b718042dd427c2a9443ece3b0d02d758e161e0c4030",
};
const SERIFA = {
  arquivo: "fontes/source-serif-4/SourceSerif4-Regular.ttf.woff2",
  bytes: 76260,
  sha: "6b053e98f0838afe81f3e784727be4583a7c13bb42f198dc5202ecffee0aaee0",
  licenca: "fontes/source-serif-4/OFL.txt",
  shaLicenca: "c21d7293d87b6d7ab1d0229a2f55b77f33a7613a6a4e66f6693d68d7d8d09464",
};
const FONTES = [ATKINSON, SERIFA];

function sha256(caminho) {
  return createHash("sha256").update(readFileSync(caminho)).digest("hex");
}

// O CSS que o build gerou, todos os arquivos juntos. A pasta muda com o empacotador do Next
// (`css/` num, `chunks/` no outro), então a busca é recursiva.
function cssDoBuild() {
  assert.ok(existsSync(ESTATICOS), `sem ${ESTATICOS}: rode o build antes dos testes`);
  const arquivos = readdirSync(ESTATICOS, { recursive: true, withFileTypes: true })
    .filter((item) => item.isFile() && item.name.endsWith(".css"))
    .map((item) => `${item.parentPath}/${item.name}`);
  assert.ok(arquivos.length > 0, `nenhum .css em ${ESTATICOS}`);
  return arquivos.map((arquivo) => readFileSync(arquivo, "utf8")).join("\n");
}

let front;

before(async () => {
  front = await iniciarNext();
});

after(() => {
  front?.parar();
});

test("os arquivos de fonte versionados são os do release (tamanho e SHA-256)", () => {
  const errados = [];
  for (const fonte of FONTES) {
    const caminho = `${APP}${fonte.arquivo}`;
    if (!existsSync(caminho)) {
      errados.push(`${fonte.arquivo}: não existe`);
      continue;
    }
    const conteudo = readFileSync(caminho);
    if (conteudo.length !== fonte.bytes) errados.push(`${fonte.arquivo}: ${conteudo.length} bytes`);
    if (sha256(caminho) !== fonte.sha) errados.push(`${fonte.arquivo}: SHA-256 diferente`);
  }
  assert.deepEqual(errados, []);
});

test("cada fonte tem o texto da licença OFL ao lado, igual ao do release", () => {
  const errados = [];
  for (const fonte of FONTES) {
    const caminho = `${APP}${fonte.licenca}`;
    if (!existsSync(caminho)) errados.push(`${fonte.licenca}: não existe`);
    else if (sha256(caminho) !== fonte.shaLicenca) errados.push(`${fonte.licenca}: SHA-256 diferente`);
  }
  assert.deepEqual(errados, []);
});

test("o build declara um @font-face por fonte, só com arquivo do próprio site e byte a byte o do release", () => {
  // O Next também gera um @font-face de reserva (`src: local(Arial)`) para cada fonte, para
  // reduzir o salto de layout; ele não carrega arquivo e não entra na conta.
  const blocos = (cssDoBuild().match(/@font-face\s*\{[^}]*\}/g) ?? []).filter((bloco) =>
    bloco.includes("url("),
  );
  const errados = [];
  const hashesVistos = new Set();
  for (const bloco of blocos) {
    const urls = [...bloco.matchAll(/url\(\s*["']?([^)"']+)["']?\s*\)/g)].map((m) => m[1]);
    for (const url of urls) {
      // O CSS está em `static/chunks/` e aponta para `../media/…` (empacotador atual); o outro
      // empacotador escreve `/_next/static/media/…`. As duas formas são o próprio site.
      const nome = url.startsWith("/_next/static/media/")
        ? url.slice("/_next/static/media/".length)
        : url.startsWith("../media/")
          ? url.slice("../media/".length)
          : null;
      if (nome === null || nome.includes("/")) {
        errados.push(`@font-face aponta para fora de static/media: ${url}`);
        continue;
      }
      const arquivo = `${ESTATICOS}media/${nome}`;
      if (!existsSync(arquivo)) errados.push(`o build não gerou ${url}`);
      else hashesVistos.add(sha256(arquivo));
    }
  }
  for (const fonte of FONTES) {
    if (!hashesVistos.has(fonte.sha)) errados.push(`nenhum @font-face usa ${fonte.arquivo}`);
  }
  assert.equal(blocos.length, 2, `esperava 2 blocos @font-face, achei ${blocos.length}`);
  assert.deepEqual(errados, []);
});

// Cada variável aponta para a fonte certa: o nome da família que a variável lista primeiro é o do
// @font-face cujo arquivo tem o SHA da fonte esperada. Sem isso, trocar os `src` (ou as variáveis)
// no layout passaria nos outros testes e o corpo do texto sairia na serifa.
test("--fonte-dado aponta para a Atkinson e --fonte-polis para a Source Serif", () => {
  const css = cssDoBuild();
  const semAspas = (texto) => texto.trim().replace(/^["']|["']$/g, "");
  const familiaDoArquivo = new Map();
  for (const bloco of css.match(/@font-face\s*\{[^}]*\}/g) ?? []) {
    const url = bloco.match(/url\(\s*["']?([^)"']+)["']?\s*\)/)?.[1];
    const familia = bloco.match(/font-family:\s*([^;}]+)/)?.[1];
    if (!url || !familia) continue;
    const arquivo = `${ESTATICOS}media/${url.split("/").pop()}`;
    if (existsSync(arquivo)) familiaDoArquivo.set(sha256(arquivo), semAspas(familia));
  }
  const errados = [];
  for (const [variavel, fonte] of [
    ["--fonte-dado", ATKINSON],
    ["--fonte-polis", SERIFA],
  ]) {
    const lista = css.match(new RegExp(`${variavel}:\\s*([^;}]+)`))?.[1];
    const esperada = familiaDoArquivo.get(fonte.sha);
    if (!lista) errados.push(`${variavel}: não definida`);
    else if (!esperada) errados.push(`${variavel}: nenhum @font-face com ${fonte.arquivo}`);
    else if (semAspas(lista.split(",")[0]) !== esperada) {
      errados.push(`${variavel}: começa por ${lista.split(",")[0]}, esperava ${esperada}`);
    }
  }
  assert.deepEqual(errados, []);
});

test("o build define as variáveis --fonte-dado e --fonte-polis", () => {
  const css = cssDoBuild();
  const faltam = ["--fonte-dado", "--fonte-polis"].filter((nome) => !css.includes(`${nome}:`));
  assert.deepEqual(faltam, []);
});

test("o corpo do texto usa a Atkinson primeiro e system-ui de reserva", () => {
  const css = readFileSync(`${APP}globals.css`, "utf8");
  const corpo = css.match(/(?:^|\n)body\s*\{([^}]*)\}/);
  assert.ok(corpo, "globals.css não tem a regra do body");
  const familia = corpo[1].match(/font-family:\s*([^;]+);/);
  assert.ok(familia, "o body não declara font-family");
  const lista = familia[1].split(",").map((item) => item.trim());
  assert.equal(lista[0], "var(--fonte-dado)");
  assert.ok(lista.includes("system-ui"), `sem system-ui de reserva: ${lista.join(", ")}`);
});

// Regras de `globals.css` (o arquivo real, não o do build): [seletor, corpo] por seletor da lista.
// Não entende regra aninhada dentro de `@media`, mas as regras de dentro dela aparecem como regras.
function regrasDoCss() {
  const css = readFileSync(`${APP}globals.css`, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const regras = [];
  for (const [, seletores, corpo] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    for (const seletor of seletores.split(",")) regras.push([seletor.trim(), corpo]);
  }
  return regras;
}

// A voz do polis (frase que o polis escreve) em serifa, a do dado em sans (brief de design, §3).
// Fatia 1 da tarefa 3: só `.nota` e `.aviso`.
test(".nota e .aviso usam a Source Serif primeiro e serif de reserva", () => {
  const errados = [];
  for (const seletor of [".nota", ".aviso"]) {
    const familias = regrasDoCss()
      .filter(([s, corpo]) => s === seletor && /font-family:/.test(corpo))
      .map(([, corpo]) => corpo.match(/font-family:\s*([^;]+);/)[1].split(",").map((i) => i.trim()));
    if (familias.length !== 1) {
      errados.push(`${seletor}: ${familias.length} regras com font-family, esperava 1`);
      continue;
    }
    const [lista] = familias;
    if (lista[0] !== "var(--fonte-polis)") errados.push(`${seletor}: começa por ${lista[0]}`);
    if (lista.at(-1) !== "serif") errados.push(`${seletor}: termina em ${lista.at(-1)}, sem serif`);
  }
  assert.deepEqual(errados, []);
});

test("só .nota e .aviso usam --fonte-polis: dado, rótulo, título e navegação ficam na Atkinson", () => {
  const usam = new Set(
    regrasDoCss()
      .filter(([, corpo]) => corpo.includes("var(--fonte-polis)"))
      .map(([seletor]) => seletor),
  );
  assert.deepEqual([...usam].sort(), [".aviso", ".nota"]);
});

// Medido no CI (515ca6a, Next 16.5.0): esta página não traz nenhum `<link rel="preload" as="font">`,
// com ou sem `preload: false`; por isso o teste não exige pré-carga. O que ele fixa é que as duas
// classes das variáveis chegam ao `<html>` e que nenhum `<link>` da página aponta para fora do site.
test("o <html> recebe as classes das duas fontes e nenhum link da página aponta para fora", async () => {
  const retorno = await fetch(`${front.base}/busca/`);
  const html = await retorno.text();
  const links = html.match(/<link\b[^>]*>/g) ?? [];
  const hrefs = links.map((tag) => tag.match(/href="([^"]+)"/)?.[1]).filter(Boolean);
  const fora = hrefs.filter((href) => /^\s*(?:https?:)?\/\//i.test(href));
  const classes = (html.match(/<html\b[^>]*class="([^"]*)"/)?.[1] ?? "").split(/\s+/);
  const variaveis = classes.filter((classe) => classe.endsWith("_variable"));

  assert.equal(retorno.status, 200);
  assert.deepEqual(fora, []);
  assert.equal(variaveis.length, 2, `classes do <html>: ${classes.join(" ")}`);
});
