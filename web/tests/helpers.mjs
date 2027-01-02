// Ferramentas dos testes do front: sobe o servidor de produção do Next.js
// (`.next/standalone/server.js`, saída do `npm run build`) e uma API falsa que imita a API
// interna do Django, para os testes dizerem o que a API devolve e o que o front pediu a ela.
import { spawn } from "node:child_process";
import { createServer as criarServidorHttp } from "node:http";
import { createServer as criarServidorTcp } from "node:net";
import { fileURLToPath } from "node:url";

const STANDALONE = fileURLToPath(new URL("../.next/standalone/", import.meta.url));
const MARCADOR_ESCUTA = fileURLToPath(new URL("./marcador-de-escuta.mjs", import.meta.url));
const ESPERA_MAXIMA_MS = 30_000;

export function portaLivre() {
  return new Promise((resolve, reject) => {
    const sonda = criarServidorTcp();
    sonda.once("error", reject);
    sonda.listen(0, "127.0.0.1", () => {
      const { port } = sonda.address();
      sonda.close(() => resolve(port));
    });
  });
}

async function esperarNoAr(url, processo, saida, estaPronto) {
  const limite = Date.now() + ESPERA_MAXIMA_MS;
  while (Date.now() < limite) {
    if (processo.exitCode !== null) {
      throw new Error(
        `o servidor saiu (código ${processo.exitCode}) antes de responder:\n${saida()}`,
      );
    }
    if (estaPronto()) {
      try {
        await fetch(url, { signal: AbortSignal.timeout(2_000) });
        return;
      } catch {
        // o nosso servidor ainda não respondeu; a próxima volta confere se o processo saiu
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 200));
  }
  throw new Error(`o servidor não respondeu em ${ESPERA_MAXIMA_MS} ms:\n${saida()}`);
}

// `apiUrl` aponta para onde o front acha que está a API; por padrão, uma porta fechada.
// P-56: `portaLivre()` solta a porta antes de o Next subir; se outro processo a ocupar no meio,
// o Next sai com `EADDRINUSE` e aqui tentamos outra porta.
const TENTATIVAS_PORTA = 5;

export async function iniciarNext({
  apiUrl = "http://127.0.0.1:9",
  env = {},
  escolherPorta = portaLivre,
} = {}) {
  for (let tentativa = 1; ; tentativa += 1) {
    const porta = await escolherPorta();
    const base = `http://127.0.0.1:${porta}`;
    let texto = "";
    const saida = () => texto;
    let pronto = false;
    const processo = spawn(process.execPath, ["--import", MARCADOR_ESCUTA, "server.js"], {
      cwd: STANDALONE,
      stdio: ["ignore", "pipe", "pipe", "ipc"],
      env: {
        ...process.env,
        NODE_ENV: "production",
        PORT: String(porta),
        HOSTNAME: "127.0.0.1",
        NEXT_TELEMETRY_DISABLED: "1",
        API_URL: apiUrl,
        ...env,
      },
    });
    processo.on("message", (mensagem) => {
      if (mensagem?.pronto === true) pronto = true;
    });
    processo.stdout.on("data", (pedaco) => (texto += pedaco));
    processo.stderr.on("data", (pedaco) => (texto += pedaco));
    try {
      await esperarNoAr(`${base}/saude/`, processo, saida, () => pronto);
      return { base, saida, parar: () => processo.kill() };
    } catch (erro) {
      processo.kill();
      const mensagem = erro instanceof Error ? erro.message : String(erro);
      if (tentativa >= TENTATIVAS_PORTA || !mensagem.includes("listen EADDRINUSE")) throw erro;
    }
  }
}

// API falsa. `chamadas` registra "MÉTODO caminho" de cada pedido recebido. Troque `resposta`
// em cada teste: devolve `{status, corpo}` (corpo objeto vira JSON) ou `{travar: true}`, que
// nunca responde (para testar o tempo limite).
export async function iniciarApiFalsa() {
  const api = {
    chamadas: [],
    resposta: () => ({ status: 200, corpo: {} }),
  };
  const servidor = criarServidorHttp(async (req, res) => {
    api.chamadas.push(`${req.method} ${req.url}`);
    const { status, corpo, travar } = await api.resposta(req);
    if (travar) return;
    res.writeHead(status, { "content-type": "application/json" });
    res.end(typeof corpo === "string" ? corpo : JSON.stringify(corpo));
  });
  await new Promise((resolve) => servidor.listen(0, "127.0.0.1", resolve));
  api.url = `http://127.0.0.1:${servidor.address().port}`;
  api.parar = () => {
    servidor.closeAllConnections();
    servidor.close();
  };
  return api;
}

// Níveis dos títulos na ordem do HTML. Só conta marcação: o payload do React repete o texto como
// JSON, sem `<hN`.
export function niveisDeTitulo(html) {
  return [...html.matchAll(/<h([1-6])[\s>]/g)].map(([, nivel]) => Number(nivel));
}

// Pares `[anterior, atual]` em que a hierarquia desce mais de um nível (h1 seguido de h3). Subir
// qualquer número de níveis é permitido. Lista vazia quer dizer sem salto.
export function saltosDeTitulo(html) {
  const niveis = niveisDeTitulo(html);
  return niveis.flatMap((nivel, i) =>
    i > 0 && nivel > niveis[i - 1] + 1 ? [[niveis[i - 1], nivel]] : [],
  );
}

// Nível do título de cada bloco de origem, na ordem da página.
export function niveisDasOrigens(html) {
  return [...html.matchAll(/<section(?=[^>]*\bclass="origem")[^>]*><h([1-6])>/g)].map(([, nivel]) =>
    Number(nivel),
  );
}

// Os títulos dos blocos de origem (`Atribuicao.js`: `<section class="origem" aria-label=T><hN>T`,
// com N 2 ou 3), na ordem em que aparecem. O `aria-label` e o título têm de dizer o mesmo: se um
// divergir, o helper falha em vez de devolver só um deles. Prova quantidade, texto e ordem de uma
// vez, o que uma contagem de "Origem dos dados" não prova (dois títulos trocados passam).
// `origensDaPagina` devolve `[título, conjunto de dados]` por bloco (o `<dd>` do `<dt>Conjunto de
// dados</dt>` da mesma seção), para provar também que cada título está sobre o dado que descreve:
// dois blocos com os dados trocados e os títulos na ordem certa passam numa lista só de títulos.
// Falha se achar menos blocos do que há `class="origem"` na página (marcação que o regex não lê,
// como um `<!-- -->` do React dentro do título), em vez de devolver uma lista menor sem aviso.
export function origensDaPagina(html) {
  const esperados = (html.match(/class="origem"/g) ?? []).length;
  const blocos = [
    ...html.matchAll(
      /<section(?=[^>]*\bclass="origem")([^>]*)><h([23])>([^<]*)<\/h\2>([\s\S]*?)<\/section>/g,
    ),
  ].map(([, atributos, , titulo, corpo]) => {
    const rotulo = /\baria-label="([^"]*)"/.exec(atributos)?.[1];
    if (rotulo !== titulo) throw new Error(`aria-label "${rotulo}" difere do título "${titulo}"`);
    const conjunto = /<dt>Conjunto de dados<\/dt><dd>([^<]*)<\/dd>/.exec(corpo)?.[1];
    return [titulo, conjunto];
  });
  if (blocos.length !== esperados) {
    throw new Error(`${esperados} blocos de origem na página, o helper leu ${blocos.length}`);
  }
  return blocos;
}

export function titulosDeOrigem(html) {
  return origensDaPagina(html).map(([titulo]) => titulo);
}
