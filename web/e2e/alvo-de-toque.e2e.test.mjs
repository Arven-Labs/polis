// Alvo de toque da barra do topo (P-28 3, brief de 2026-12-12, achado 5), medido no navegador: abre
// o Chrome do runner (headless, o mesmo das fotos), fala com ele pelo protocolo de depuração (CDP,
// pelo `WebSocket` nativo do Node 24, sem dependência nova) e lê `getBoundingClientRect().height`
// de cada link de `.topo nav`. Os testes de `web/tests/topo.test.mjs` só leem as DECLARAÇÕES do CSS;
// a altura de 44 px (24 px da linha herdada de `body` + 2 × 0.625rem de padding) só este arquivo
// prova, inclusive contra uma mudança em `body`, `html` ou `a`.
//
// Roda no job `ponta-a-ponta`, com o front no ar (`FRONT_BASE`) e `google-chrome` no PATH
// (`CHROME_BIN` troca o binário). Sem Chrome o teste FALHA, não é pulado: um pulo daria verde sem
// medir nada. Só dado sintético; a página é a lista de proposições da Câmara.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";

const FRONT_BASE = process.env.FRONT_BASE ?? "http://127.0.0.1:3000";
const CHROME = process.env.CHROME_BIN ?? "google-chrome";
const PORTA = 9333;
const ALTURA_MINIMA = 44;
const LARGURAS = [375, 1280, 1440];

let chrome;
let perfil;
let saidaDoChrome = "";

const dormir = (ms) => new Promise((resolver) => setTimeout(resolver, ms));

async function esperarAPorta() {
  for (let i = 0; i < 80; i++) {
    try {
      if ((await fetch(`http://127.0.0.1:${PORTA}/json/version`)).ok) return;
    } catch {
      // ainda subindo
    }
    await dormir(250);
  }
  throw new Error(`o Chrome não abriu a porta ${PORTA} em 20 s. Saída dele:\n${saidaDoChrome}`);
}

before(async () => {
  perfil = await mkdtemp(join(tmpdir(), "chrome-alvo-"));
  chrome = spawn(
    CHROME,
    [
      "--headless=new",
      "--no-sandbox",
      "--disable-gpu",
      "--hide-scrollbars",
      `--remote-debugging-port=${PORTA}`,
      `--user-data-dir=${perfil}`,
      "about:blank",
    ],
    { stdio: ["ignore", "pipe", "pipe"] },
  );
  chrome.stdout.on("data", (d) => (saidaDoChrome += d));
  chrome.stderr.on("data", (d) => (saidaDoChrome += d));
  chrome.on("error", (e) => (saidaDoChrome += `erro ao abrir ${CHROME}: ${e.message}\n`));
  await esperarAPorta();
});

after(async () => {
  chrome?.kill("SIGKILL");
  if (perfil) await rm(perfil, { recursive: true, force: true });
});

// Cliente CDP mínimo: `enviar` devolve o `result` ou rejeita com o erro do Chrome (ou em 20 s).
async function abrirAba() {
  const resposta = await fetch(`http://127.0.0.1:${PORTA}/json/new?about:blank`, { method: "PUT" });
  assert.equal(resposta.status, 200, "o Chrome não abriu uma aba nova");
  const aba = await resposta.json();
  const ws = new WebSocket(aba.webSocketDebuggerUrl);
  await new Promise((resolver, rejeitar) => {
    ws.onopen = resolver;
    ws.onerror = () => rejeitar(new Error("falha ao conectar no CDP"));
  });
  let proximo = 0;
  const pendentes = new Map();
  const ouvintes = new Map();
  ws.onmessage = (evento) => {
    const msg = JSON.parse(evento.data);
    if (msg.id !== undefined) {
      const p = pendentes.get(msg.id);
      pendentes.delete(msg.id);
      if (msg.error) p?.rejeitar(new Error(`${msg.error.message}`));
      else p?.resolver(msg.result);
    } else {
      ouvintes.get(msg.method)?.forEach((f) => f(msg.params));
    }
  };
  return {
    enviar(method, params = {}) {
      const id = ++proximo;
      return new Promise((resolver, rejeitar) => {
        const t = setTimeout(() => rejeitar(new Error(`CDP ${method} sem resposta em 20 s`)), 20000);
        pendentes.set(id, {
          resolver: (r) => (clearTimeout(t), resolver(r)),
          rejeitar: (e) => (clearTimeout(t), rejeitar(e)),
        });
        ws.send(JSON.stringify({ id, method, params }));
      });
    },
    uma_vez(method) {
      return new Promise((resolver, rejeitar) => {
        const t = setTimeout(() => rejeitar(new Error(`evento ${method} não veio em 30 s`)), 30000);
        ouvintes.set(method, [(p) => (clearTimeout(t), resolver(p))]);
      });
    },
    fechar: () => ws.close(),
  };
}

const MEDIR = `(async () => {
  await document.fonts.ready;
  return [...document.querySelectorAll(".topo nav a")].map((a) => {
    const r = a.getBoundingClientRect();
    return { texto: a.textContent, altura: r.height, largura: r.width, topo: Math.round(r.top) };
  });
})()`;

for (const largura of LARGURAS) {
  test(`a ${largura} px os 5 links da barra do topo têm ${ALTURA_MINIMA} px de altura ou mais`, async () => {
    const aba = await abrirAba();
    try {
      await aba.enviar("Page.enable");
      await aba.enviar("Emulation.setDeviceMetricsOverride", {
        width: largura,
        height: 800,
        deviceScaleFactor: 1,
        mobile: false,
      });
      const carregou = aba.uma_vez("Page.loadEventFired");
      await aba.enviar("Page.navigate", { url: `${FRONT_BASE}/camara/proposicoes/` });
      await carregou;
      const { result, exceptionDetails } = await aba.enviar("Runtime.evaluate", {
        expression: MEDIR,
        awaitPromise: true,
        returnByValue: true,
      });
      assert.equal(exceptionDetails, undefined, JSON.stringify(exceptionDetails));
      const links = result.value;
      console.log(`${largura} px:`, JSON.stringify(links));
      assert.equal(links.length, 5, `esperava 5 links em .topo nav, achei ${links.length}`);
      const baixos = links.filter((l) => l.altura < ALTURA_MINIMA).map((l) => `${l.texto}: ${l.altura}`);
      assert.deepEqual(baixos, [], "links abaixo do alvo");
    } finally {
      aba.fechar();
    }
  });
}
