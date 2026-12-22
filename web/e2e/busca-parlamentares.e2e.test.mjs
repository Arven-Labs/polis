// Ponta a ponta dos parlamentares na `/busca/` (ADR 0046), no job `ponta-a-ponta`: o Django REAL com
// o banco semeado por `.github/ci/semear_parlamentares.py` e o Next REAL. Prova que o formato que a
// API manda é o que a página aceita e que ninguém é cortado; não prova layout.
import assert from "node:assert/strict";
import { test } from "node:test";

const API_BASE = process.env.API_BASE ?? "http://127.0.0.1:8000";
const FRONT_BASE = process.env.FRONT_BASE ?? "http://127.0.0.1:3000";

test("a busca mostra todos os parlamentares que a API real devolve", async () => {
  const api = await (
    await fetch(`${API_BASE}/internal/v1/busca/parlamentares/?q=sintetico`)
  ).json();
  assert.ok(api.deputados.length > 0, "premissa: há deputado semeado");
  assert.ok(api.senadores.length > 0, "premissa: há senador semeado");

  const resposta = await fetch(`${FRONT_BASE}/busca/?q=sintetico`);
  const html = await resposta.text();
  const links = [
    ...api.deputados.map((d) => `href="/deputados/${d.legislatura}-${d.id_camara}/"`),
    ...api.senadores.map((s) => `href="/senado/senadores/${s.id_senado}/"`),
  ];

  assert.equal(resposta.status, 200);
  assert.deepEqual(
    links.filter((link) => !html.includes(link)),
    [],
  );
  assert.ok(html.includes("Nenhuma candidatura encontrada com esse nome."));
});
