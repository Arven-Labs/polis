// Fontes próprias (ADR 0014, Atualização da Sessão 200): Atkinson Hyperlegible Next no dado e
// Source Serif 4 (só carregada por enquanto). Prova o que o build entrega, não só o que o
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

test("a página pré-carrega só a Atkinson, do próprio site, e nenhum link aponta para fora", async () => {
  const retorno = await fetch(`${front.base}/busca/`);
  const html = await retorno.text();
  const links = html.match(/<link\b[^>]*>/g) ?? [];
  const hrefs = links.map((tag) => tag.match(/href="([^"]+)"/)?.[1]).filter(Boolean);
  const fora = hrefs.filter((href) => /^(?:https?:)?\/\//.test(href));
  const preCarregadas = links.filter((tag) => /as="font"/.test(tag));

  assert.equal(retorno.status, 200);
  assert.deepEqual(fora, []);
  assert.equal(
    preCarregadas.length,
    1,
    `esperava 1 fonte pré-carregada, achei ${preCarregadas.length}. <html>: ${html.match(/<html\b[^>]*>/)?.[0]}; links: ${links.join(" ")}`,
  );
  const href = preCarregadas[0].match(/href="([^"]+)"/)[1];
  assert.ok(href.startsWith("/_next/static/media/") && href.endsWith(".woff2"), href);
  const arquivo = `${ESTATICOS}media/${href.slice("/_next/static/media/".length)}`;
  assert.equal(sha256(arquivo), ATKINSON.sha, "a fonte pré-carregada não é a Atkinson");
  assert.match(html, /<html\b[^>]*class="[^"]+"/, "o <html> não recebeu a classe das fontes");
});
