// Alvo de toque da barra do topo e da paginação (P-28 3, brief de 2026-12-12, achado 5), medido no
// navegador: abre o Chrome do runner (headless, o mesmo das fotos), fala com ele pelo protocolo de
// depuração (CDP, pelo `WebSocket` nativo do Node 24, sem dependência nova) e lê
// `getBoundingClientRect().height` de cada link de `.topo nav` e de `.paginas a` (e o centro
// vertical do TEXTO de `.paginas span` e dos links, para o "Página N de M" ficar alinhado).
// A paginação é medida numa só das 6 telas que a usam (a lista de proposições da Câmara).
// Os testes de `web/tests/topo.test.mjs` só leem as DECLARAÇÕES do CSS;
// a altura de 44 px (24 px da linha herdada de `body` + 2 × 0.625rem de padding) só este arquivo
// prova, inclusive contra uma mudança em `body`, `html` ou `a`.
//
// Roda no job `ponta-a-ponta`, com o front no ar (`FRONT_BASE`) e `google-chrome` no PATH
// (`CHROME_BIN` troca o binário). Sem Chrome o teste FALHA, não é pulado: um pulo daria verde sem
// medir nada. Só dado sintético; a página é a lista de proposições da Câmara.
// Limites: mede só a ALTURA (o 2.5.5 AAA pede 44 × 44; "Buscar" tem ~47,7 px de largura, medido);
// é Chrome, sem Firefox nem Safari; e o job `ponta-a-ponta` não é exigido no ruleset, então este
// teste vermelho não bloqueia o merge.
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
  if (chrome && chrome.exitCode === null) {
    const saiu = new Promise((resolver) => chrome.once("exit", resolver));
    chrome.kill("SIGKILL");
    await Promise.race([saiu, dormir(5000)]);
  }
  if (perfil) await rm(perfil, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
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
    // Fecha o socket e a aba (sem isso a aba fica aberta até o fim do arquivo).
    fechar: async () => {
      ws.close();
      await fetch(`http://127.0.0.1:${PORTA}/json/close/${aba.id}`).catch(() => {});
    },
  };
}

const medir = (seletor) => `(async () => {
  await document.fonts.ready;
  return [...document.querySelectorAll(${JSON.stringify(seletor)})].map((a) => {
    const r = a.getBoundingClientRect();
    const texto = document.createRange();
    texto.selectNodeContents(a);
    const t = texto.getBoundingClientRect();
    return {
      texto: a.textContent,
      altura: r.height,
      largura: r.width,
      topo: Math.round(r.top),
      centroDoTexto: t.top + t.height / 2,
    };
  });
})()`;

// Abre `caminho` na largura dada e devolve os links que casam com `seletor`, com a medida de cada um.
async function medirLinks(largura, caminho, seletor) {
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
    const { errorText } = await aba.enviar("Page.navigate", { url: `${FRONT_BASE}${caminho}` });
    assert.equal(errorText, undefined, `a navegação falhou: ${errorText}`);
    await carregou;
    const { result, exceptionDetails } = await aba.enviar("Runtime.evaluate", {
      expression: medir(seletor),
      awaitPromise: true,
      returnByValue: true,
    });
    assert.equal(exceptionDetails, undefined, JSON.stringify(exceptionDetails));
    console.log(`${largura} px ${caminho} ${seletor}:`, JSON.stringify(result.value));
    return result.value;
  } finally {
    await aba.fechar();
  }
}

const abaixoDoAlvo = (links) =>
  links.filter((l) => l.altura < ALTURA_MINIMA).map((l) => `${l.texto}: ${l.altura}`);

for (const largura of LARGURAS) {
  test(`a ${largura} px os 5 links da barra do topo têm ${ALTURA_MINIMA} px de altura ou mais`, async () => {
    const links = await medirLinks(largura, "/camara/proposicoes/", ".topo nav a");
    assert.equal(links.length, 5, `esperava 5 links em .topo nav, achei ${links.length}`);
    assert.deepEqual(abaixoDoAlvo(links), [], "links abaixo do alvo");
  });

  // A semente tem 215 proposições e a página, 50 (`PROPOSITIONS_PER_PAGE`): são 5 páginas. A 1ª só
  // tem "Próxima"; a 2ª tem os dois. A premissa (os links existem) é afirmada antes da altura, senão
  // uma lista vazia passaria.
  test(`a ${largura} px a paginação da lista (1ª página) tem ${ALTURA_MINIMA} px de altura ou mais`, async () => {
    const links = await medirLinks(largura, "/camara/proposicoes/", ".paginas a");
    assert.deepEqual(links.map((l) => l.texto), ["Próxima"]);
    assert.deepEqual(abaixoDoAlvo(links), [], "links abaixo do alvo");
  });

  test(`a ${largura} px a paginação da lista (2ª página) tem ${ALTURA_MINIMA} px de altura ou mais`, async () => {
    const links = await medirLinks(largura, "/camara/proposicoes/?pagina=2", ".paginas a");
    assert.deepEqual(links.map((l) => l.texto), ["Anterior", "Próxima"]);
    assert.deepEqual(abaixoDoAlvo(links), [], "links abaixo do alvo");
  });

  // O link de 44 px tem o texto deslocado pelo padding; o "Página N de M" vizinho é esticado pelo
  // flex até 44 px, mas o texto dele fica no topo da caixa (foto do CI: ~10 px mais alto). Compara o
  // centro do TEXTO (Range), não o da caixa, que é igual nos dois casos. Tolerância de 2 px.
  test(`a ${largura} px o "Página N de M" e os links da paginação têm o texto na mesma altura`, async () => {
    const itens = await medirLinks(largura, "/camara/proposicoes/?pagina=2", ".paginas span, .paginas a");
    assert.deepEqual(
      itens.map((l) => l.texto).sort(),
      ["Anterior", "Próxima", "Página 2 de 5"] // ordem do sort() padrão: "á" vem depois de "r"
    );
    const centros = itens.map((l) => l.centroDoTexto);
    const desvio = Math.max(...centros) - Math.min(...centros);
    assert.ok(desvio <= 2, `centros do texto a ${desvio.toFixed(1)} px: ${JSON.stringify(itens.map((l) => [l.texto, l.centroDoTexto]))}`);
  });
}
