// P-56: `portaLivre()` solta a porta antes de o Next subir; outro processo pode ocupá-la no meio.
// Aqui a porta escolhida já está ocupada e `iniciarNext` tem de tentar outra antes de desistir.
import assert from "node:assert/strict";
import { createServer } from "node:net";
import { test } from "node:test";

import { iniciarNext, portaLivre } from "./helpers.mjs";

function ocuparPorta() {
  return new Promise((resolve, reject) => {
    const servidor = createServer((socket) => socket.destroy());
    servidor.once("error", reject);
    servidor.listen(0, "127.0.0.1", () => {
      resolve({
        port: servidor.address().port,
        fechar: () => new Promise((fim) => servidor.close(fim)),
      });
    });
  });
}

test("iniciarNext tenta outra porta quando a escolhida já está ocupada", async () => {
  const ocupada = await ocuparPorta();
  const chamadas = [];
  let front = null;
  try {
    front = await iniciarNext({
      escolherPorta: async () => {
        const porta = chamadas.length === 0 ? ocupada.port : await portaLivre();
        chamadas.push(porta);
        return porta;
      },
    });

    assert.equal(chamadas[0], ocupada.port);
    assert.ok(chamadas.length >= 2, `tentou ${chamadas.length} porta(s)`);
    assert.notEqual(new URL(front.base).port, String(ocupada.port));
    assert.equal((await fetch(`${front.base}/saude/`)).status, 200);
  } finally {
    front?.parar();
    await ocupada.fechar();
  }
});

test("iniciarNext desiste depois do limite de tentativas com a porta ocupada", async () => {
  const ocupada = await ocuparPorta();
  let chamadas = 0;
  try {
    await assert.rejects(
      iniciarNext({
        escolherPorta: async () => {
          chamadas += 1;
          return ocupada.port;
        },
      }),
      /EADDRINUSE/,
    );
  } finally {
    await ocupada.fechar();
  }

  assert.equal(chamadas, 5);
});
