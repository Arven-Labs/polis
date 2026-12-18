// Cliente mínimo do protocolo de depuração do Chrome (CDP), compartilhado pelos testes e pelo script
// de fotos do tema. Sem dependência: usa o `WebSocket` nativo do Node 24 e o `google-chrome` do
// runner (`CHROME_BIN` troca o binário). Usado pelos testes e2e de tela de `web/e2e` e por
// `fotos-tema` (o `camara.e2e.test.mjs` fala HTTP, sem Chrome).
//
// Cada arquivo que abre um Chrome usa a SUA porta: o `node --test` roda os arquivos em paralelo, em
// processos separados, e duas instâncias na mesma porta se atrapalhariam (9333 é do `alvo-de-toque`,
// 9334 do `tema`, 9335 das fotos, 9336 do `movimento`, 9337 dos `numeros-tabulares`, 9338 da
// `margem`, 9339 da `impressao`, 9340 da `tabela-fixa`, 9341 do `reflow-320` e 9342 do
// `indice-ancoras`).
import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

export const FRONT_BASE = process.env.FRONT_BASE ?? "http://127.0.0.1:3000";
const CHROME = process.env.CHROME_BIN ?? "google-chrome";

export const dormir = (ms) => new Promise((resolver) => setTimeout(resolver, ms));

// Abre o Chrome headless com o CDP na `porta` e devolve `{ fechar }`. Falha, com a saída dele, se a
// porta não abrir em 20 s.
export async function iniciarChrome(porta) {
  const perfil = await mkdtemp(join(tmpdir(), `chrome-${porta}-`));
  let saida = "";
  const chrome = spawn(
    CHROME,
    [
      "--headless=new",
      "--no-sandbox",
      "--disable-gpu",
      "--hide-scrollbars",
      `--remote-debugging-port=${porta}`,
      `--user-data-dir=${perfil}`,
      "about:blank",
    ],
    { stdio: ["ignore", "pipe", "pipe"] },
  );
  chrome.stdout.on("data", (d) => (saida += d));
  chrome.stderr.on("data", (d) => (saida += d));
  chrome.on("error", (e) => (saida += `erro ao abrir ${CHROME}: ${e.message}\n`));

  async function fechar() {
    if (chrome.exitCode === null) {
      const saiu = new Promise((resolver) => chrome.once("exit", resolver));
      chrome.kill("SIGKILL");
      await Promise.race([saiu, dormir(5000)]);
    }
    await rm(perfil, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  }

  for (let i = 0; i < 80; i++) {
    try {
      if ((await fetch(`http://127.0.0.1:${porta}/json/version`)).ok) return { fechar };
    } catch {
      // ainda subindo
    }
    await dormir(250);
  }
  await fechar();
  throw new Error(`o Chrome não abriu a porta ${porta} em 20 s. Saída dele:\n${saida}`);
}

// Abre uma aba nova e devolve o cliente dela. `enviar` devolve o `result` ou rejeita com o erro do
// Chrome (ou em 20 s). `uma_vez(evento)` espera UM evento (30 s); registre-o ANTES da ação que o
// dispara, senão ele pode passar sem ninguém ouvir.
export async function abrirAba(porta) {
  const resposta = await fetch(`http://127.0.0.1:${porta}/json/new?about:blank`, { method: "PUT" });
  if (resposta.status !== 200) throw new Error(`o Chrome não abriu uma aba nova (${resposta.status})`);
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
    ao(method, fn) {
      const atuais = ouvintes.get(method) ?? [];
      atuais.push(fn);
      ouvintes.set(method, atuais);
    },
    fechar: async () => {
      ws.close();
      await fetch(`http://127.0.0.1:${porta}/json/close/${aba.id}`).catch(() => {});
    },
  };
}

// Grava o cookie `tema` (o mesmo que o servidor grava no clique) para `FRONT_BASE`. O jar é do
// perfil inteiro, não da aba: quem muda de tema regrava o cookie, nunca presume o anterior.
export async function definirTema(aba, tema) {
  await aba.enviar("Network.enable");
  const { success } = await aba.enviar("Network.setCookie", {
    name: "tema",
    value: tema,
    url: FRONT_BASE,
    httpOnly: true,
    sameSite: "Lax",
  });
  if (!success) throw new Error(`o Chrome recusou o cookie tema=${tema}`);
}

// Define a janela (largura × altura, 1x) e abre `caminho` (com a `/` inicial ou não), esperando o
// evento `load`. Devolve a aba já na página.
export async function abrirPagina(aba, caminho, largura, altura = 800) {
  await aba.enviar("Page.enable");
  await aba.enviar("Emulation.setDeviceMetricsOverride", {
    width: largura,
    height: altura,
    deviceScaleFactor: 1,
    mobile: false,
  });
  const carregou = aba.uma_vez("Page.loadEventFired");
  // Se a navegação falhar abaixo, `carregou` rejeita 30 s depois sem ninguém esperando: sem este
  // `catch` o Node derrubaria o processo por rejeição não tratada, antes do `finally` que fecha o Chrome.
  carregou.catch(() => {});
  const url = `${FRONT_BASE}/${caminho.replace(/^\//, "")}`;
  const { errorText } = await aba.enviar("Page.navigate", { url });
  if (errorText !== undefined) throw new Error(`a navegação para ${url} falhou: ${errorText}`);
  await carregou;
  // `Page.navigate` não devolve `errorText` para HTTP 404/500, e o layout (com `data-tema`, nav e
  // rodapé) também sai no 404: sem esta conferência, uma tela que a semente não gravou seria medida e
  // fotografada como se fosse a tela. `responseStatus` vem do Navigation Timing do Chrome.
  const status = await avaliar(aba, `performance.getEntriesByType("navigation")[0]?.responseStatus`);
  if (status !== 200) throw new Error(`${url} respondeu ${status}, não 200`);
}

// Roda `expressao` na página e devolve o valor (já serializado). Lança se a página lançar.
export async function avaliar(aba, expressao) {
  const { result, exceptionDetails } = await aba.enviar("Runtime.evaluate", {
    expression: expressao,
    awaitPromise: true,
    returnByValue: true,
  });
  if (exceptionDetails !== undefined) throw new Error(JSON.stringify(exceptionDetails));
  return result.value;
}
