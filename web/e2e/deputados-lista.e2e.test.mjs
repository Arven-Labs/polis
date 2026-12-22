// Ponta a ponta da lista dos deputados (ADR 0044), no job `ponta-a-ponta`: o Django REAL com o banco
// semeado por `.github/ci/semear_parlamentares.py` e o Next REAL. Prova que o formato que a API manda
// é o que a página aceita; não prova layout.
import assert from "node:assert/strict";
import { test } from "node:test";

const API_BASE = process.env.API_BASE ?? "http://127.0.0.1:8000";
const FRONT_BASE = process.env.FRONT_BASE ?? "http://127.0.0.1:3000";

test("a lista mostra o que a API real devolve, com o link do perfil", async () => {
  const api = await (await fetch(`${API_BASE}/internal/v1/deputados/?uf=SP&partido=PART`)).json();
  assert.ok(api.deputados.length > 0, "premissa: há deputado semeado em SP");

  const resposta = await fetch(`${FRONT_BASE}/deputados/?uf=sp&partido=PART`);
  const html = await resposta.text();

  assert.equal(resposta.status, 200);
  const faltam = api.deputados
    .map((d) => `href="/deputados/${d.legislatura}-${d.id_camara}/"`)
    .filter((link) => !html.includes(link));
  assert.deepEqual(faltam, []);
});
