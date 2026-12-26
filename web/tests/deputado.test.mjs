// Página do deputado (`/deputados/<legislatura>-<id>/`, ADR 0015, ADR 0021 decisão 4), contra o
// servidor de produção e uma API falsa. Dados todos sintéticos. O que mais importa: o que sai na
// tela é só o que a página conhece, link vindo da fonte só se for http(s), a Câmara aparece sem
// licença inventada e a falha da API não vaza.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { iniciarApiFalsa, iniciarNext } from "./helpers.mjs";

const ID = "57-204554";
const CAMINHO_DA_API = `GET /internal/v1/deputados/${ID}/`;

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

function atribuicaoPadrao(extra = {}) {
  return {
    fonte: "Câmara dos Deputados: Dados Abertos",
    conjunto: "Deputados em exercício (legislatura atual)",
    coletado_em: "2026-11-10T15:30:00+00:00",
    url_origem: "https://dados.example.org/api/v2/deputados?itens=100",
    licenca: { id: null, url: null },
    ...extra,
  };
}

function perfil({ nome = "ANA DA CÂMARA", partido = "XYZ", atribuicao, ...extra } = {}) {
  return {
    deputado: { legislatura: 57, id_camara: 204554, nome, partido, uf: "SP" },
    pessoas_no_tse: [],
    partidos_nos_votos: [],
    atribuicao: atribuicao ?? atribuicaoPadrao(),
    ...extra,
  };
}

// A página chama duas rotas da API: o perfil e os votos. Aqui os votos vêm vazios por padrão (a
// tabela de votos tem a coluna "Partido (à época)" e esconderia o que estes testes afirmam do
// perfil); `deputado-votos.test.mjs` cobre a lista.
const SEM_VOTOS = {
  status: 200,
  corpo: {
    deputado: { legislatura: 57, id_camara: 204554, nome: "ANA DA CÂMARA" },
    votos: [],
    pagina: 1,
    total_paginas: 0,
    atribuicao_das_votacoes: null,
    atribuicao_dos_votos: null,
  },
};

async function pagina(id = ID, resposta = { status: 200, corpo: perfil() }, votos = SEM_VOTOS) {
  api.resposta = (req) =>
    req.url.startsWith(`/internal/v1/deputados/${id}/votos/`) ? votos : resposta;
  const retorno = await fetch(`${front.base}/deputados/${id}/`);
  return { status: retorno.status, html: await retorno.text() };
}

test("deputado: nome, partido, UF e legislatura", async () => {
  const { status, html } = await pagina();

  assert.equal(status, 200);
  assert.match(html, /<h1[^>]*>ANA DA CÂMARA<\/h1>/);
  for (const trecho of ["XYZ", "SP", "57", "204554"]) {
    assert.ok(html.includes(trecho), `faltou "${trecho}" no HTML`);
  }
});

test("partido nulo some da página: nada de rótulo vazio nem 'null'", async () => {
  const controle = await pagina();
  assert.ok(controle.html.includes("Partido"), "controle: com partido o rótulo aparece");

  const { status, html } = await pagina(ID, { status: 200, corpo: perfil({ partido: null }) });

  assert.equal(status, 200);
  assert.ok(!html.includes("Partido"));
  assert.ok(!html.includes(">null<"));
});

test("atribuição: fonte, conjunto, coleta em horário de Brasília e link do original", async () => {
  const { html } = await pagina();

  assert.ok(html.includes("Câmara dos Deputados: Dados Abertos"));
  assert.ok(html.includes("Deputados em exercício (legislatura atual)"));
  // 2026-11-10T15:30Z é 10/11/2026 12:30 em Brasília.
  assert.match(html, /10\/11\/2026[^<]*12:30/);
  assert.ok(html.includes('href="https://dados.example.org/api/v2/deputados?itens=100"'));
});

test("sem licença declarada, a página não mostra licença nem inventa uma", async () => {
  const controle = await pagina();
  assert.equal(controle.status, 200, "controle: a página precisa existir");

  assert.ok(!controle.html.includes("Licença"));
  assert.ok(!/cc-by/i.test(controle.html));
});

test("licença que a API informe aparece (a página não presume que é sempre nula)", async () => {
  const atribuicao = atribuicaoPadrao({
    licenca: { id: "cc-by", url: "https://licencas.example.org/cc-by" },
  });

  const { html } = await pagina(ID, { status: 200, corpo: perfil({ atribuicao }) });

  assert.ok(html.includes("Licença"));
  assert.ok(html.includes('href="https://licencas.example.org/cc-by"'));
});

for (const perigoso of [
  "javascript:alert(1)",
  "data:text/html,<b>x</b>",
  "ftp://dados.example.org/x",
  "//evil.example.org/x",
  "vbscript:x",
]) {
  test(`link da fonte que não é http(s) vira texto, sem href: ${perigoso}`, async () => {
    const atribuicao = atribuicaoPadrao({ url_origem: perigoso });
    const { status, html } = await pagina(ID, { status: 200, corpo: perfil({ atribuicao }) });

    assert.equal(status, 200, "controle: a página precisa existir");
    assert.ok(!/href="(javascript|data|vbscript|ftp|\/\/)/i.test(html), "virou href");
  });
}

test("nome com HTML aparece escapado, sem tag ativa", async () => {
  const { status, html } = await pagina(ID, {
    status: 200,
    corpo: perfil({ nome: "<script>alert(1)</script>" }),
  });

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(!html.includes("<script>alert(1)</script>"));
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
});

const periodo = (partido, primeiro_voto, ultimo_voto) => ({ partido, primeiro_voto, ultimo_voto });
const DOIS_PERIODOS = [
  periodo("PL", "2026-02-03", "2026-03-12"),
  periodo("PP", "2026-04-05", "2026-04-05"),
];
const comPartidos = (partidos_nos_votos) => ({ status: 200, corpo: perfil({ partidos_nos_votos }) });

test("duas siglas nos votos: título, um item por período e a nota", async () => {
  const { status, html } = await pagina(ID, comPartidos(DOIS_PERIODOS));

  assert.equal(status, 200);
  assert.match(html, /<h2[^>]*>Partido nas votações nominais<\/h2>/);
  assert.match(
    html,
    /<li>PL: votações de 03\/02\/2026 a 12\/03\/2026<\/li><li>PP: votações em 05\/04\/2026<\/li>/,
  );
  assert.match(
    html,
    /<p class="nota">Sigla registrada em cada votação\. Não é a data de filiação\.<\/p>/,
  );
});

test("um período só, ou nenhum: a seção não aparece", async () => {
  const controle = await pagina(ID, comPartidos(DOIS_PERIODOS));
  assert.ok(controle.html.includes("Partido nas votações nominais"), "controle: com dois aparece");

  for (const partidos of [[], [periodo("PL", "2026-02-03", "2026-03-12")]]) {
    const { status, html } = await pagina(ID, comPartidos(partidos));

    assert.equal(status, 200);
    assert.ok(!html.includes("Partido nas votações nominais"));
    assert.ok(!html.includes("votações de 03/02/2026"));
  }
});

for (const [caso, partidos] of [
  ["ausente", undefined],
  ["não é lista", { partido: "PL" }],
  ["item nulo", [null]],
  ["partido vazio", [periodo("", "2026-02-03", "2026-03-12")]],
  ["partido que não é texto", [periodo(13, "2026-02-03", "2026-03-12")]],
  ["primeira data inexistente", [periodo("PL", "2026-02-30", "2026-03-12")]],
  ["última data fora do formato", [periodo("PL", "2026-02-03", "12/03/2026")]],
  ["período invertido", [periodo("PL", "2026-03-12", "2026-02-03")]],
]) {
  test(`partidos_nos_votos fora do formato recusa a resposta inteira (500): ${caso}`, async () => {
    const corpo = perfil();
    if (partidos === undefined) delete corpo.partidos_nos_votos;
    else corpo.partidos_nos_votos = partidos;

    const { status, html } = await pagina(ID, { status: 200, corpo });

    assert.equal(status, 500);
    assert.ok(!html.includes(api.url));
  });
}

test("pessoa no TSE confirmada aparece como link", async () => {
  const { status, html } = await pagina(ID, {
    status: 200,
    corpo: perfil({ pessoas_no_tse: [{ ciclo: 2026, id_tse: 40002532272 }] }),
  });

  assert.equal(status, 200);
  assert.ok(html.includes('href="/pessoas/2026-40002532272/"'));
  assert.ok(html.includes(">Pessoa no TSE (2026)<"));
});

test("sem pessoa no TSE: nenhum link nem rótulo", async () => {
  const controle = await pagina();
  assert.ok(controle.html.includes("Na Câmara dos Deputados"), "controle: a página existe");
  assert.ok(!controle.html.includes("Pessoa no TSE"));
  assert.ok(!controle.html.includes('href="/pessoas/'));
});

test("duas pessoas no TSE confirmadas: dois links, os dois ciclos", async () => {
  const { html } = await pagina(ID, {
    status: 200,
    corpo: perfil({
      pessoas_no_tse: [
        { ciclo: 2026, id_tse: 40002532272 },
        { ciclo: 2022, id_tse: 1000000001 },
      ],
    }),
  });

  assert.ok(html.includes('href="/pessoas/2026-40002532272/"'));
  assert.ok(html.includes(">Pessoa no TSE (2026)<"));
  assert.ok(html.includes('href="/pessoas/2022-1000000001/"'));
  assert.ok(html.includes(">Pessoa no TSE (2022)<"));
});

for (const [caso, pessoas] of [
  ["pessoas_no_tse ausente", undefined],
  ["pessoas_no_tse não é lista", { ciclo: 2026, id_tse: 40002532272 }],
  ["id_tse como texto", [{ ciclo: 2026, id_tse: "40002532272" }]],
  ["id_tse zero", [{ ciclo: 2026, id_tse: 0 }]],
  ["ciclo com 3 dígitos", [{ ciclo: 206, id_tse: 40002532272 }]],
  ["item com html", [{ ciclo: 2026, id_tse: "<script>alert(1)</script>" }]],
]) {
  test(`pessoas_no_tse fora do formato recusa a resposta inteira (500): ${caso}`, async () => {
    const corpo = perfil();
    if (pessoas === undefined) delete corpo.pessoas_no_tse;
    else corpo.pessoas_no_tse = pessoas;

    const { status, html } = await pagina(ID, { status: 200, corpo });

    assert.equal(status, 500);
    assert.ok(!html.includes(api.url));
    assert.ok(!html.includes("<script>alert(1)</script>"));
  });
}

test("chave desconhecida que a API devolva não chega ao HTML", async () => {
  const controle = await pagina();
  assert.equal(controle.status, 200, "controle: a página precisa existir");

  const corpo = perfil({ campo_extra: "SEGREDO-NA-RAIZ" });
  corpo.deputado.email = "SEGREDO-NO-DEPUTADO";
  corpo.atribuicao.interno = "SEGREDO-NA-ATRIBUICAO";
  const { html } = await pagina(ID, { status: 200, corpo });

  assert.ok(!html.includes("SEGREDO"));
});

test("API responde 404: página 404 em português", async () => {
  const { status, html } = await pagina(ID, { status: 404, corpo: { erro: "não encontrado" } });

  assert.equal(status, 404);
  assert.match(html, /não encontrad/i);
  assert.ok(api.chamadas.includes(CAMINHO_DA_API), "a API não foi chamada");
});

test("API responde 500: erro genérico, sem o endereço da API", async () => {
  const { status, html } = await pagina(ID, { status: 500, corpo: { erro: "boom" } });

  assert.equal(status, 500);
  assert.ok(api.chamadas.includes(CAMINHO_DA_API), "a API não foi chamada");
  assert.ok(!html.includes(api.url));
  assert.ok(!html.includes(new URL(api.url).host));
});

test("resposta fora do formato esperado: erro 500 genérico, sem o texto da resposta", async () => {
  const { status, html } = await pagina(ID, {
    status: 200,
    corpo: { deputado: { nome: 42 }, atribuicao: "SEGREDO-FORA-DO-FORMATO" },
  });

  assert.equal(status, 500);
  assert.ok(!html.includes("SEGREDO"));
});

test("API fora do ar: erro 500 sem o endereço da API", async () => {
  const porta = api.url.split(":").pop();
  const parado = await iniciarNext({ apiUrl: "http://127.0.0.1:9" });
  try {
    const controle = await fetch(`${parado.base}/saude/`);
    assert.equal(controle.status, 200, "controle: o front precisa estar no ar");

    const resposta = await fetch(`${parado.base}/deputados/${ID}/`);
    const html = await resposta.text();

    assert.equal(resposta.status, 500);
    assert.ok(!html.includes("127.0.0.1:9"));
    assert.ok(!html.includes(porta));
  } finally {
    parado.parar();
  }
});

test("API que não responde estoura o tempo limite e dá erro 500", async () => {
  const lento = await iniciarNext({ apiUrl: api.url, env: { API_TIMEOUT_MS: "400" } });
  try {
    api.resposta = () => ({ travar: true });
    const antes = Date.now();

    const resposta = await fetch(`${lento.base}/deputados/${ID}/`);

    assert.equal(resposta.status, 500);
    assert.ok(Date.now() - antes < 10_000, "não respeitou o tempo limite");
  } finally {
    lento.parar();
  }
});

// A rota do Django (`apps/legislature/urls.py`) só casa `[1-9][0-9]{0,8}-[1-9][0-9]{0,8}`: sem zero
// à esquerda, sem `0` e só dígitos ASCII. O front recusa o mesmo, sem gastar uma chamada à API.
// "057-204554" e "57-0204554" são o id da fixture com um zero na frente; "58-1" não tem nada a ver
// com ela. Os dígitos árabe-índicos (٥٧ = 57) são guarda de regressão: passam também com o código
// antigo (o `\d` do JS já era só ASCII), por isso não estão entre as falhas do controle.
const IDS_FORA_DA_ROTA = [
  "57-abc",
  "571",
  "57-",
  "-1",
  "57-1234567890",
  "1234567890-1",
  "abc-123",
  "057-204554",
  "57-0204554",
  "0-1",
  "57-0",
  "0-0",
  "00-1",
  "58-01",
  "٥٧-204554",
  "57-٢٠٤٥٥٤",
];

for (const invalido of IDS_FORA_DA_ROTA) {
  test(`id malformado dá 404 sem chamar a API: ${invalido}`, async () => {
    const controle = await pagina();
    assert.equal(controle.status, 200, "controle: a página precisa existir");
    const antes = api.chamadas.length;

    const { status } = await pagina(invalido);

    assert.equal(status, 404);
    assert.equal(api.chamadas.length, antes, "chamou a API com um id inválido");
  });
}

// Nenhum id que a rota aceita pode ser recusado pelo front: o menor, um de 9 dígitos em cada parte
// e um com zero no meio (zero só é proibido na frente).
for (const canonico of ["1-1", "58-10", "999999999-999999999", "57-100200"]) {
  test(`id canônico segue para a API: ${canonico}`, async () => {
    api.chamadas.length = 0;

    const { status } = await pagina(canonico);

    assert.equal(status, 200);
    assert.deepEqual(api.chamadas, [
      `GET /internal/v1/deputados/${canonico}/`,
      `GET /internal/v1/deputados/${canonico}/votos/?pagina=1`,
    ]);
  });
}

test("id válido: a API recebe exatamente o perfil e os votos (página 1)", async () => {
  api.chamadas.length = 0;

  await pagina();

  assert.deepEqual(api.chamadas, [
    CAMINHO_DA_API,
    `GET /internal/v1/deputados/${ID}/votos/?pagina=1`,
  ]);
});

test("estrutura: idioma pt-BR, um h1, título com o descritor e noindex", async () => {
  const { status, html } = await pagina();

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.match(html, /<html[^>]*lang="pt-BR"/);
  assert.equal((html.match(/<h1[ >]/g) ?? []).length, 1);
  assert.match(html, /<title>[^<]*transparência e inteligência cívica[^<]*<\/title>/);
  assert.match(html, /<meta name="robots" content="noindex/);
});
