// Ponta a ponta da lista dos senadores (ADR 0045), no job `ponta-a-ponta`: o Django REAL com o banco
// semeado por `.github/ci/semear_parlamentares.py` e o Next REAL. Prova que o formato que a API manda
// é o que a página aceita e que "Sem partido" acha o `S/Partido`; não prova layout.
import assert from "node:assert/strict";
import { test } from "node:test";

const API_BASE = process.env.API_BASE ?? "http://127.0.0.1:8000";
const FRONT_BASE = process.env.FRONT_BASE ?? "http://127.0.0.1:3000";

test("a lista dos senadores mostra o que a API real devolve para quem está sem partido", async () => {
  const api = await (await fetch(`${API_BASE}/internal/v1/senadores/?partido=S%2FPartido`)).json();
  assert.ok(api.senadores.length > 0, "premissa: há senador semeado sem partido");

  const resposta = await fetch(`${FRONT_BASE}/senado/senadores/?partido=Sem+partido`);
  const html = await resposta.text();

  assert.equal(resposta.status, 200);
  const faltam = api.senadores
    .map((s) => `href="/senado/senadores/${s.id_senado}/"`)
    .filter((link) => !html.includes(link));
  assert.deepEqual(faltam, []);
});
