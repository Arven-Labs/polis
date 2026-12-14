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
  ];
  const errados = casos
    .filter(([referer, esperado]) => destinoDaVolta(referer) !== esperado)
    .map(([referer, esperado]) => `${JSON.stringify(referer)}: esperava ${esperado}, deu ${destinoDaVolta(referer)}`);
  assert.deepEqual(errados, []);
});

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
    "http://x/%5Cevil.com",
    "http://x/%5cevil.com",
    "http://x/%2F%2Fevil.com",
    "http://x/%2f%2fevil.com",
    "http://x/%zz",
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

// ---------------------------------------------------------------- servidor de produção

let front;

before(async () => {
  front = await iniciarNext();
});

after(() => {
  front?.parar();
});

function pedir({ metodo = "GET", caminho, corpo, cabecalhos = {} }) {
  const { port } = new URL(front.base);
  return new Promise((resolve, reject) => {
    const req = request(
      {
        host: "127.0.0.1",
        port,
        method: metodo,
        path: caminho,
        headers: {
          ...(corpo === undefined
            ? {}
            : {
                "content-type": "application/x-www-form-urlencoded",
                "content-length": Buffer.byteLength(corpo),
              }),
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
    req.end(corpo);
  });
}

const postar = (corpo, cabecalhos = {}) =>
  pedir({ metodo: "POST", caminho: "/tema/", corpo, cabecalhos });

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
    "http://x/%5Cevil.com",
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

test("GET em /tema/ é recusado com 405 e não grava cookie", async () => {
  const controle = await postar("tema=claro", { referer: "http://x/busca/" });
  assert.equal(controle.status, 303, "controle: /tema/ existe e aceita POST");
  const r = await pedir({ caminho: "/tema/" });
  assert.equal(r.status, 405);
  assert.equal(r.cabecalhos["set-cookie"], undefined);
});
