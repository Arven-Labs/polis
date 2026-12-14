// Alternância de tema claro/escuro sem JavaScript (ADR 0014, Atualização da Sessão 213, fatia 3).
// O botão do topo faz POST em /tema/ com o tema que a pessoa QUER; a rota grava o cookie `tema` e
// responde 303 de volta para a página de origem (lida do `Referer`, só `pathname + search`). O
// layout lê o cookie no servidor e põe `data-tema` no <html>. Valores do `Referer` abaixo foram
// lidos de `new URL(...)` no Node 24, não escritos de memória.
import assert from "node:assert/strict";
import { request } from "node:http";
import { after, before, test } from "node:test";

import {
  cabecalhoDoCookie,
  destinoDaVolta,
  temaDoCookie,
  temaValido,
} from "../lib/tema.js";
import { iniciarNext } from "./helpers.mjs";

// ---------------------------------------------------------------- funções puras (lib/tema.js)

// Só o texto exato "claro" vale claro: o padrão é escuro (a pessoa nunca clicou, ou o cookie veio
// adulterado). Acumula os casos errados em vez de parar no primeiro.
test("temaDoCookie: só 'claro' é claro; ausente ou qualquer outro valor é escuro", () => {
  const casos = [
    ["claro", "claro"],
    ["escuro", "escuro"],
    [undefined, "escuro"],
    [null, "escuro"],
    ["", "escuro"],
    ["CLARO", "escuro"],
    ["Claro", "escuro"],
    ["claro ", "escuro"],
    [" claro", "escuro"],
    ["roxo", "escuro"],
    ["claro,escuro", "escuro"],
  ];
  const errados = casos
    .filter(([entrada, esperado]) => temaDoCookie(entrada) !== esperado)
    .map(([entrada, esperado]) => `${JSON.stringify(entrada)}: esperava ${esperado}, deu ${temaDoCookie(entrada)}`);
  assert.deepEqual(errados, []);
});

test("temaValido: só 'claro' e 'escuro' (a lista de 2 valores que a rota aceita)", () => {
  const casos = [
    ["claro", true],
    ["escuro", true],
    ["CLARO", false],
    ["Escuro", false],
    ["claro ", false],
    ["roxo", false],
    ["", false],
    [undefined, false],
    [null, false],
    ["claro&tema=escuro", false],
  ];
  const errados = casos
    .filter(([entrada, esperado]) => temaValido(entrada) !== esperado)
    .map(([entrada, esperado]) => `${JSON.stringify(entrada)}: esperava ${esperado}`);
  assert.deepEqual(errados, []);
});

// O caminho legítimo volta com `pathname + search`; o fragmento e a origem NUNCA entram.
test("destinoDaVolta: caminho do próprio site volta com pathname e query, sem origem nem fragmento", () => {
  const casos = [
    ["http://x/busca/?q=ana", "/busca/?q=ana"],
    ["https://polis.exemplo/camara/votacoes/9000001/", "/camara/votacoes/9000001/"],
    ["http://x/busca/?q=a&uf=SP&partido=PT", "/busca/?q=a&uf=SP&partido=PT"],
    ["http://x/busca/?q=ana#resultados", "/busca/?q=ana"],
    ["http://x/a//b/", "/a//b/"],
    ["http://x/%C3%A1gua/", "/%C3%A1gua/"],
    ["http://x/", "/"],
    ["http://x", "/"],
    // Caminho com `%5C`, `%2F%2F`, `%zz` ou espaço fica CODIFICADO no pathname e o navegador não o
    // decodifica ao resolver a `Location`: é um caminho comum do mesmo site (lido por `new URL`, e
    // conferido pela invariante de origem do teste seguinte). Por isso é aceito, não recusado.
    ["http://x/%5Cevil.com", "/%5Cevil.com"],
    ["http://x/%2F%2Fevil.com", "/%2F%2Fevil.com"],
    ["http://x/%zz", "/%zz"],
    ["http://x/ //evil.com", "/%20//evil.com"],
    ["http://x/\0/evil.com", "/%00/evil.com"],
  ];
  const errados = casos
    .filter(([referer, esperado]) => destinoDaVolta(referer) !== esperado)
    .map(([referer, esperado]) => `${JSON.stringify(referer)}: esperava ${esperado}, deu ${destinoDaVolta(referer)}`);
  assert.deepEqual(errados, []);
});

// Oráculo independente da regra: resolvida como o navegador resolve (contra a URL da rota), a
// `Location` fica SEMPRE na origem do site. Vale para o aceito e para o recusado.
const ORIGEM = "https://polis.example";
const naMesmaOrigem = (destino) => new URL(destino, `${ORIGEM}/tema/`).origin === ORIGEM;

// Redirecionamento aberto: `Location: //evil.com` (ou `/\evil.com`, que o navegador lê como `//`)
// manda a pessoa para OUTRO site. `new URL()` entrega `//evil.com/p` como pathname para todas as
// formas abaixo (lido no Node 24). Cada recusa volta para "/" e o resultado nunca começa com `//`
// nem `/\`. A premissa vem primeiro: um caminho legítimo é aceito (a função não recusa tudo).
test("destinoDaVolta: Referer hostil ou ilegível volta para '/', nunca para '//...' ou '/\\...'", () => {
  assert.equal(destinoDaVolta("http://x/busca/?q=ana"), "/busca/?q=ana", "premissa: caminho legítimo passa");
  const hostis = [
    "http://x//evil.com/p",
    "http://x/\\evil.com",
    "http://x/.//evil.com",
    "http://x/a/../..//evil.com",
    "http://x/\t/evil.com",
    "http://x/\r\n/evil.com",
    // Esquema que não é http(s): o parser NÃO troca `\` por `/`, então o pathname é `/\evil.com`.
    // É o único caso que separa a checagem da barra invertida da checagem de `//`.
    "foo:/\\evil.com",
    "foo://x/\\evil.com",
    "javascript:alert(1)",
    "data:text/html,x",
    "not a url",
    "",
    undefined,
    null,
  ];
  const errados = hostis
    .filter((referer) => destinoDaVolta(referer) !== "/")
    .map((referer) => `${JSON.stringify(referer)} => ${destinoDaVolta(referer)}`);
  assert.deepEqual(errados, []);
});

test("destinoDaVolta: a Location, resolvida como o navegador faz, fica sempre na origem do site", () => {
  const entradas = [
    "http://x/busca/?q=ana",
    "http://x/%5Cevil.com",
    "http://x/%2F%2Fevil.com",
    "http://x/ //evil.com",
    "http://x//evil.com/p",
    "http://x/\\evil.com",
    "http://x/.//evil.com",
    "http://x/a/../..//evil.com",
    "foo:/\\evil.com",
    "javascript:alert(1)",
    "https://evil.com/busca/",
    undefined,
  ];
  const fora = entradas.filter((referer) => !naMesmaOrigem(destinoDaVolta(referer)));
  assert.deepEqual(fora, []);
});

test("cabecalhoDoCookie: nome, valor, caminho, 1 ano, SameSite=Lax, HttpOnly; Secure só quando pedido", () => {
  assert.equal(
    cabecalhoDoCookie("claro", false),
    "tema=claro; Path=/; Max-Age=31536000; SameSite=Lax; HttpOnly",
  );
  assert.equal(
    cabecalhoDoCookie("escuro", true),
    "tema=escuro; Path=/; Max-Age=31536000; SameSite=Lax; HttpOnly; Secure",
  );
});

// Defesa em profundidade: o valor vai para um cabeçalho, então tema fora da lista nunca chega a ele
// (a rota já valida antes; isto prende a guarda da própria função).
test("cabecalhoDoCookie: tema fora da lista lança erro (nada vai para o cabeçalho)", () => {
  assert.doesNotThrow(() => cabecalhoDoCookie("claro", false), "premissa: tema válido não lança");
  const naoLancou = ["roxo", "", undefined, "claro; Path=/x", "claro\r\nSet-Cookie: a=b"].filter((valor) => {
    try {
      cabecalhoDoCookie(valor, false);
      return true;
    } catch {
      return false;
    }
  });
  assert.deepEqual(naoLancou, []);
});

// ---------------------------------------------------------------- servidor de produção

let front;

before(async () => {
  front = await iniciarNext();
});

after(() => {
  front?.parar();
});

// `tipo`: Content-Type do corpo (padrão: formulário urlencoded; `null` não manda Content-Type).
// `emPedacos`: sem Content-Length (Transfer-Encoding: chunked), para o teto valer pelo total lido.
function pedir({ metodo = "GET", caminho, corpo, cabecalhos = {}, tipo, emPedacos = false }) {
  const { port } = new URL(front.base);
  return new Promise((resolve, reject) => {
    const req = request(
      {
        host: "127.0.0.1",
        port,
        method: metodo,
        path: caminho,
        headers: {
          // `req.end(dados)` sem `Content-Length` faz o Node CALCULAR o cabeçalho sozinho; por isso o
          // modo em pedaços declara `Transfer-Encoding: chunked` e escreve em duas partes (abaixo).
          ...(corpo === undefined ? {} : emPedacos ? { "transfer-encoding": "chunked" } : { "content-length": Buffer.byteLength(corpo) }),
          ...(corpo === undefined || tipo === null
            ? {}
            : { "content-type": tipo ?? "application/x-www-form-urlencoded" }),
          ...cabecalhos,
        },
      },
      (res) => {
        let texto = "";
        res.setEncoding("utf8");
        res.on("data", (pedaco) => (texto += pedaco));
        res.on("end", () => resolve({ status: res.statusCode, cabecalhos: res.headers, texto }));
      },
    );
    req.on("error", reject);
    if (emPedacos && corpo !== undefined) {
      const meio = Math.floor(corpo.length / 2);
      req.write(corpo.slice(0, meio));
      req.end(corpo.slice(meio));
    } else {
      req.end(corpo);
    }
  });
}

const postar = (corpo, cabecalhos = {}, tipo, emPedacos = false) =>
  pedir({ metodo: "POST", caminho: "/tema/", corpo, cabecalhos, tipo, emPedacos });

// Uma página qualquer que renderiza o layout sem chamar a API (404).
const lerPagina = (cookie) =>
  pedir({ caminho: "/nao-existe/", cabecalhos: cookie === undefined ? {} : { cookie } });

// O formulário e o botão, como elementos inteiros (o payload RSC do Next repete textos soltos).
function formulario(html) {
  const tags = html.match(/<form\b[^>]*>/g) ?? [];
  const botoes = html.match(/<button\b[^>]*>[^<]*<\/button>/g) ?? [];
  return { tags, botoes };
}

test("sem cookie a página é escura e o botão oferece 'Fundo claro' (POST /tema/ com tema=claro)", async () => {
  const { status, texto } = await lerPagina();
  assert.equal(status, 404, "premissa: a rota inexistente renderiza o layout com 404");
  assert.match(texto, /<html\b[^>]*\bdata-tema="escuro"/);
  const { tags, botoes } = formulario(texto);
  assert.equal(tags.length, 1, `deve haver um só <form>: ${tags}`);
  assert.match(tags[0], /\baction="\/tema\/"/);
  assert.match(tags[0], /\bmethod="post"/);
  assert.equal(botoes.length, 1, `deve haver um só <button>: ${botoes}`);
  assert.match(botoes[0], /\bname="tema"/);
  assert.match(botoes[0], /\bvalue="claro"/);
  assert.match(botoes[0], /\btype="submit"/);
  assert.match(botoes[0], />Fundo claro<\/button>$/);
});

test("com o cookie tema=claro a página é clara e o botão oferece 'Fundo escuro'", async () => {
  const { texto } = await lerPagina("tema=claro");
  assert.match(texto, /<html\b[^>]*\bdata-tema="claro"/);
  const { botoes } = formulario(texto);
  assert.equal(botoes.length, 1, `deve haver um só <button>: ${botoes}`);
  assert.match(botoes[0], /\bvalue="escuro"/);
  assert.match(botoes[0], />Fundo escuro<\/button>$/);
});

test("cookie com valor que não é exatamente 'claro' deixa a página escura", async () => {
  const controle = await lerPagina("tema=claro");
  assert.match(controle.texto, /\bdata-tema="claro"/, "controle: 'claro' vale");
  const errados = [];
  for (const cookie of ["tema=CLARO", "tema=roxo", "tema=", "tema=claro%20", "tema=escuro", "outro=claro"]) {
    const { texto } = await lerPagina(cookie);
    if (!/<html\b[^>]*\bdata-tema="escuro"/.test(texto)) errados.push(cookie);
  }
  assert.deepEqual(errados, []);
});

// Ler cookie no layout raiz torna a página dinâmica. Sem isto uma página estática, com o tema de
// quem a gerou, poderia ser servida a outra pessoa. O valor observado vai na mensagem.
test("a página que depende do cookie não é guardada em cache", async () => {
  const { cabecalhos } = await lerPagina("tema=claro");
  const valor = cabecalhos["cache-control"] ?? "(ausente)";
  assert.match(valor, /no-store|private/, `Cache-Control observado: ${valor}`);
});

test("POST tema=claro grava o cookie e responde 303 de volta para a página de origem", async () => {
  const resposta = await postar("tema=claro", { referer: "http://x/busca/?q=ana" });
  assert.equal(resposta.status, 303);
  assert.equal(resposta.cabecalhos.location, "/busca/?q=ana");
  assert.equal(
    resposta.cabecalhos["set-cookie"]?.join?.("|") ?? resposta.cabecalhos["set-cookie"],
    "tema=claro; Path=/; Max-Age=31536000; SameSite=Lax; HttpOnly",
  );
});

test("POST tema=escuro grava o cookie escuro (o valor pedido, não uma alternância)", async () => {
  const uma = await postar("tema=escuro", { referer: "http://x/busca/" });
  const outra = await postar("tema=escuro", { referer: "http://x/busca/" });
  assert.equal(uma.status, 303);
  const cookie = (r) => String(r.cabecalhos["set-cookie"]);
  assert.match(cookie(uma), /^tema=escuro;/);
  assert.equal(cookie(outra), cookie(uma), "o mesmo POST repetido não inverte o tema");
});

test("POST com tema fora da lista, repetido ou sem tema é recusado com 400, sem cookie nem Location", async () => {
  const controle = await postar("tema=claro", { referer: "http://x/busca/" });
  assert.equal(controle.status, 303, "controle: o POST válido grava");
  assert.ok(controle.cabecalhos["set-cookie"], "controle: o POST válido manda Set-Cookie");
  const errados = [];
  for (const corpo of ["tema=roxo", "", "tema=", "tema=claro&tema=escuro", "outro=claro", "tema=CLARO"]) {
    const r = await postar(corpo, { referer: "http://x/busca/" });
    if (r.status !== 400 || r.cabecalhos["set-cookie"] || r.cabecalhos.location) {
      errados.push(`${JSON.stringify(corpo)}: ${r.status} cookie=${r.cabecalhos["set-cookie"]} location=${r.cabecalhos.location}`);
    }
  }
  assert.deepEqual(errados, []);
});

test("POST com Referer ausente ou hostil volta para '/', nunca para '//...'", async () => {
  const controle = await postar("tema=claro", { referer: "http://x/camara/votacoes/" });
  assert.equal(controle.cabecalhos.location, "/camara/votacoes/", "premissa: Referer legítimo é usado");
  const errados = [];
  const casos = [
    undefined,
    "",
    "not a url",
    "http://x",
    "http://x//evil.com/p",
    "http://x/\\evil.com",
    "foo:/\\evil.com",
    "javascript:alert(1)",
  ];
  for (const referer of casos) {
    const r = await postar("tema=claro", referer === undefined ? {} : { referer });
    if (r.status !== 303 || r.cabecalhos.location !== "/") {
      errados.push(`${JSON.stringify(referer)}: ${r.status} ${r.cabecalhos.location}`);
    }
  }
  assert.deepEqual(errados, []);
});

test("o cookie leva Secure só quando o proxy diz que a conexão original é HTTPS", async () => {
  const sem = await postar("tema=claro", { referer: "http://x/busca/" });
  const com = await postar("tema=claro", { referer: "http://x/busca/", "x-forwarded-proto": "https" });
  assert.match(String(com.cabecalhos["set-cookie"]), /; Secure$/);
  assert.doesNotMatch(String(sem.cabecalhos["set-cookie"]), /Secure/);
});

test("GET e HEAD em /tema/ são recusados com 405 e OPTIONS não grava cookie", async () => {
  const controle = await postar("tema=claro", { referer: "http://x/busca/" });
  assert.equal(controle.status, 303, "controle: /tema/ existe e aceita POST");
  const errados = [];
  for (const metodo of ["GET", "HEAD", "OPTIONS"]) {
    const r = await pedir({ metodo, caminho: "/tema/" });
    if (r.cabecalhos["set-cookie"] !== undefined) errados.push(`${metodo}: gravou cookie`);
    if (metodo !== "OPTIONS" && r.status !== 405) errados.push(`${metodo}: ${r.status}`);
  }
  assert.deepEqual(errados, []);
});

// O corpo do POST é só um formulário urlencoded pequeno (`tema=claro`): outro tipo (multipart,
// texto, sem tipo) e corpo grande são recusados ANTES de gravar, sem ler o corpo inteiro (a rota é o
// 1º ponto do front que lê corpo; sem teto, POSTs grandes e repetidos pressionariam a memória).
test("POST com Content-Type que não é urlencoded é recusado com 415, sem cookie", async () => {
  const controle = await postar("tema=claro", { referer: "http://x/busca/" });
  assert.equal(controle.status, 303, "controle: o POST urlencoded grava");
  const errados = [];
  const casos = [
    ["text/plain", "tema=claro"],
    ["multipart/form-data; boundary=x", '--x\r\nContent-Disposition: form-data; name="tema"\r\n\r\nclaro\r\n--x--\r\n'],
    ["application/json", '{"tema":"claro"}'],
    [null, "tema=claro"],
  ];
  for (const [tipo, corpo] of casos) {
    const r = await postar(corpo, { referer: "http://x/busca/" }, tipo);
    if (r.status !== 415 || r.cabecalhos["set-cookie"] || r.cabecalhos.location) {
      errados.push(`${tipo}: ${r.status} cookie=${r.cabecalhos["set-cookie"]}`);
    }
  }
  assert.deepEqual(errados, []);
});

test("POST com corpo acima de 1 KB é recusado com 413, sem cookie; o limite exato ainda passa", async () => {
  const preenche = (total) => `tema=claro&x=${"a".repeat(total - "tema=claro&x=".length)}`;
  const noLimite = await postar(preenche(1024), { referer: "http://x/busca/" });
  assert.equal(noLimite.status, 303, "controle: 1024 bytes ainda passam");
  const grande = await postar(preenche(1025), { referer: "http://x/busca/" });
  assert.equal(grande.status, 413);
  assert.equal(grande.cabecalhos["set-cookie"], undefined);
});

// Sem Content-Length (corpo em pedaços) a checagem do cabeçalho não existe: vale o total lido.
test("POST em pedaços (sem Content-Length): 1 KB passa e acima disso é recusado com 413", async () => {
  const preenche = (total) => `tema=claro&x=${"a".repeat(total - "tema=claro&x=".length)}`;
  const referer = { referer: "http://x/busca/" };
  const noLimite = await postar(preenche(1024), referer, undefined, true);
  assert.equal(noLimite.status, 303, "controle: 1024 bytes em pedaços passam");
  const grande = await postar(preenche(4096), referer, undefined, true);
  assert.equal(grande.status, 413);
  assert.equal(grande.cabecalhos["set-cookie"], undefined);
});

// POST de OUTRO site (formulário que se envia sozinho) gravaria o cookie e escolheria a página de
// volta: o navegador manda `Sec-Fetch-Site`, e a rota só aceita `same-origin` (ou a ausência dele:
// clientes sem o cabeçalho, como o `curl`).
test("POST com Sec-Fetch-Site de outro site é recusado com 403, sem cookie", async () => {
  const mesmo = await postar("tema=claro", { referer: "http://x/busca/", "sec-fetch-site": "same-origin" });
  assert.equal(mesmo.status, 303, "controle: same-origin passa");
  const errados = [];
  for (const valor of ["cross-site", "same-site", "none"]) {
    const r = await postar("tema=claro", { referer: "http://x/busca/", "sec-fetch-site": valor });
    if (r.status !== 403 || r.cabecalhos["set-cookie"] || r.cabecalhos.location) {
      errados.push(`${valor}: ${r.status} cookie=${r.cabecalhos["set-cookie"]}`);
    }
  }
  assert.deepEqual(errados, []);
});
