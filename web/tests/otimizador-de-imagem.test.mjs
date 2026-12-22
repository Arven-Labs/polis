// O front não usa `next/image`, mas o servidor do Next atende `/_next/image` por padrão (P-31). Aqui o
// servidor de produção tem de recusar o endpoint, sem preparar o cache de imagens. Não prova o que o
// proxy da frente repassa, nem que o caminho do otimizador seja o mesmo numa versão futura do Next.
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

import { iniciarNext } from "./helpers.mjs";

const CACHE_DE_IMAGENS = fileURLToPath(
  new URL("../.next/standalone/.next/cache/images", import.meta.url),
);

let front;

before(async () => {
  front = await iniciarNext();
});

after(() => {
  front?.parar();
});

// Segue o redirecionamento: com `trailingSlash`, `/_next/image` responde 308 para `/_next/image/`.
async function pedirImagem(origem) {
  return fetch(`${front.base}/_next/image?url=${encodeURIComponent(origem)}&w=640&q=75`);
}

test("/_next/image responde 404 com origem local e externa", async () => {
  const errados = [];
  // Origem local que EXISTE: para uma inexistente o otimizador ligado também responde 404.
  for (const origem of ["/saude/", "https://example.com/a.png"]) {
    const { status } = await pedirImagem(origem);
    if (status !== 404) errados.push(`${origem} -> ${status}`);
  }
  assert.deepEqual(errados, []);
});

// O Next prepara o cache de disco antes de recusar; na imagem do Docker a pasta não é gravável e cada
// pedido escrevia um `unhandledRejection` no log.
test("pedir /_next/image não cria o cache de imagens no disco", async () => {
  await pedirImagem("/saude/");
  // O `mkdir` do Next não é aguardado pela resposta.
  await new Promise((resolve) => setTimeout(resolve, 500));

  assert.equal(existsSync(CACHE_DE_IMAGENS), false);
});
