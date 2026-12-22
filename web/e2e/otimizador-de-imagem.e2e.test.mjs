// O front não usa `next/image`, mas o servidor do Next atende `/_next/image` por padrão (P-31). Aqui o
// servidor de produção REAL tem de recusar o endpoint. Não prova o que o proxy da frente repassa.
import assert from "node:assert/strict";
import { test } from "node:test";

const FRONT_BASE = process.env.FRONT_BASE ?? "http://127.0.0.1:3000";

// Segue o redirecionamento: com `trailingSlash`, `/_next/image` responde 308 para `/_next/image/`, e
// só o destino diz se o otimizador existe.
async function status(caminho) {
  return (await fetch(`${FRONT_BASE}${caminho}`)).status;
}

test("/_next/image não existe no front (404), com qualquer origem de imagem", async () => {
  assert.equal(await status("/saude/"), 200, "premissa: o front está no ar");

  const errados = [];
  // Origem local que EXISTE: para uma inexistente o otimizador ligado também responde 404.
  for (const origem of ["/saude/", "https://example.com/a.png"]) {
    const caminho = `/_next/image?url=${encodeURIComponent(origem)}&w=640&q=75`;
    const recebido = await status(caminho);
    if (recebido !== 404) errados.push(`${caminho} -> ${recebido}`);
  }
  assert.deepEqual(errados, []);
});
