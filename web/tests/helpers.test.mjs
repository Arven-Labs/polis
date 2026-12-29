// P-56: `portaLivre()` solta a porta antes de o Next subir; outro processo pode ocupá-la no meio.
// Aqui a porta escolhida já está ocupada e `iniciarNext` tem de tentar outra antes de desistir.
import assert from "node:assert/strict";
import { createServer as criarServidorHttp } from "node:http";
import { createServer as criarServidorTcp } from "node:net";
import { test } from "node:test";

import { iniciarNext, portaLivre } from "./helpers.mjs";

function ocuparPorta(servidor) {
  return new Promise((resolve, reject) => {
    servidor.once("error", reject);
    servidor.listen(0, "127.0.0.1", () => {
      resolve({
        port: servidor.address().port,
        fechar: () =>
          new Promise((fim) => {
            servidor.closeAllConnections?.();
            servidor.close(fim);
          }),
      });
    });
  });
}

const portaComTcp = () => ocuparPorta(criarServidorTcp((socket) => socket.destroy()));
const portaComHttp = () =>
  ocuparPorta(
    criarServidorHttp((_req, res) => {
      res.writeHead(200, { "content-type": "application/json" });
      res.end('{"status":"ok"}');
    }),
  );

test("iniciarNext tenta outra porta quando a escolhida já está ocupada", async () => {
  const ocupada = await portaComTcp();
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

test("iniciarNext não aceita o 200 de outro servidor na porta escolhida", async () => {
  const ocupada = await portaComHttp();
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
  } finally {
    front?.parar();
    await ocupada.fechar();
  }
});

test("iniciarNext propaga na primeira tentativa um erro que não é EADDRINUSE", async () => {
  let chamadas = 0;
  await assert.rejects(
    iniciarNext({
      escolherPorta: async () => {
        chamadas += 1;
        return portaLivre();
      },
      env: { NODE_OPTIONS: "--require=/caminho/que/nao/existe.js" },
    }),
    /Cannot find module/,
  );

  assert.equal(chamadas, 1);
});

test(
  "iniciarNext desiste depois do limite de tentativas com a porta ocupada",
  { timeout: 15_000 },
  async () => {
    const ocupada = await portaComTcp();
    let chamadas = 0;
    try {
      await assert.rejects(
        iniciarNext({
          escolherPorta: async () => {
            chamadas += 1;
            if (chamadas > 5) throw new Error("passou do limite de tentativas");
            return ocupada.port;
          },
        }),
        /EADDRINUSE/,
      );
    } finally {
      await ocupada.fechar();
    }

    assert.equal(chamadas, 5);
  },
);
