// Contrato com a API (P-25): o fixture `tests/contratos/pessoa.json` é o perfil que o back-end
// (`tests/test_person_profile_api.py`) prova que a API manda. Aqui ele passa pelo `buscarPerfil`
// de verdade, num servidor Next de produção, e a página tem de aceitá-lo e mostrá-lo. Dados todos
// sintéticos.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, test } from "node:test";

import { iniciarApiFalsa, iniciarNext } from "./helpers.mjs";

const FIXTURE = JSON.parse(
  readFileSync(new URL("../../tests/contratos/pessoa.json", import.meta.url), "utf-8"),
);
const ID = `${FIXTURE.pessoa.ciclo}-${FIXTURE.pessoa.id_tse}`;

let api;
let front;

before(async () => {
  api = await iniciarApiFalsa();
  front = await iniciarNext({ apiUrl: api.url });
});

after(() => {
  front?.parar();
  api?.parar();
});

async function pagina() {
  api.resposta = (req) =>
    req.url.startsWith(`/internal/v1/pessoas/${ID}/parlamentares/`)
      ? { status: 200, corpo: { deputados: [], senadores: [] } }
      : { status: 200, corpo: FIXTURE };
  const retorno = await fetch(`${front.base}/pessoas/${ID}/`);
  return { status: retorno.status, html: await retorno.text() };
}

test("o perfil do fixture passa pelo validador do front e a página responde 200", async () => {
  const { status } = await pagina();

  assert.equal(status, 200);
});

test("a página mostra o que o fixture traz, nas três candidaturas", async () => {
  const { status, html } = await pagina();
  assert.equal(status, 200, "controle: a página precisa existir");

  const [completa, vazia, semLinha] = FIXTURE.candidaturas;
  assert.ok(semLinha.sem_votos_na_fonte, "controle: o fixture tem a candidatura sem linha de votos");
  const esperados = [
    "Este site não tem votos para esta candidatura na carga do arquivo de votos do TSE de 05/12/2026.",
    FIXTURE.pessoa.nome,
    completa.cargo,
    completa.partido.nome,
    completa.federacao.nome,
    completa.coligacao.nome,
    completa.situacao,
    completa.resultado,
    completa.votos.destinacao,
    vazia.cargo,
  ];
  for (const esperado of esperados) {
    assert.ok(html.includes(esperado), `faltou "${esperado}" no HTML`);
  }
});
