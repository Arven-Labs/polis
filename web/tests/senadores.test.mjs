// Página do senador (`/senado/senadores/<codigo>/`, ADR 0028), contra o servidor de produção e uma
// API falsa. Dados todos sintéticos. O que mais importa: quem saiu da lista de exercício aparece
// como "fora da lista" com a ressalva de que a data é a da COLETA (a fonte não diz o motivo), só
// sai o que a página conhece, link da fonte só se for http(s) e a falha da API não vaza.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import {
  iniciarApiFalsa,
  iniciarNext,
  niveisDasOrigens,
  origensDaPagina,
  saltosDeTitulo,
} from "./helpers.mjs";

const CODIGO = "5012";
const CAMINHO_DA_API = `GET /internal/v1/senadores/${CODIGO}/`;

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
    fonte: "Senado Federal: Dados Abertos",
    conjunto: "Senadores em exercício",
    coletado_em: "2026-11-13T09:00:00+00:00",
    url_origem: "https://dados.example.org/dadosabertos/senador/lista/atual.json",
    licenca: { id: null, url: null },
    ...extra,
  };
}

function perfil({ senador = {}, atribuicao, ...extra } = {}) {
  return {
    senador: {
      id_senado: 5012,
      nome: "Ana do Senado",
      partido: "XYZ",
      uf: "SP",
      em_exercicio: true,
      saiu_da_lista_em: null,
      ...senador,
    },
    pessoas_no_tse: [],
    partidos_nos_votos: [],
    atribuicao: atribuicao ?? atribuicaoPadrao(),
    ...extra,
  };
}

function atribuicaoDosVotos(extra = {}) {
  return atribuicaoPadrao({
    conjunto: "Votações do Senado",
    url_origem: "https://dados.example.org/dadosabertos/votacao.json",
    ...extra,
  });
}

function itemDeVoto(extra = {}) {
  return {
    codigo: 7001,
    data: "2026-11-12",
    identificacao: "PL 1/2026",
    ementa: "Dispõe sobre um assunto de teste.",
    resultado: "A",
    secreta: false,
    partido: "XYZ",
    uf: "SP",
    voto: "Sim",
    ...extra,
  };
}

// Votação secreta: a sigla vem em `participacao` e a chave `voto` não existe (ADR 0030, emenda 7).
function itemSecreto(extra = {}) {
  const item = itemDeVoto({
    codigo: 7002,
    identificacao: "MSF 9/2026",
    secreta: true,
    participacao: "Votou",
    ...extra,
  });
  delete item.voto;
  return item;
}

function historico({ votos = [itemDeVoto()], pagina = 1, total_paginas = 1, atribuicao } = {}) {
  return {
    senador: { id_senado: 5012, nome: "Ana do Senado" },
    votos,
    pagina,
    total_paginas,
    atribuicao: atribuicao === undefined ? atribuicaoDosVotos() : atribuicao,
  };
}

// A página chama duas rotas da API: o perfil e o histórico de votos. `resposta` vale para o perfil
// e `votos` para o histórico; `consulta` é a query string da página do front (ex.: "?pagina=2").
async function pagina(
  codigo = CODIGO,
  resposta = { status: 200, corpo: perfil() },
  { votos = { status: 200, corpo: historico() }, consulta = "" } = {},
) {
  api.resposta = (req) => (req.url.startsWith(`/internal/v1/senadores/${codigo}/votos/`) ? votos : resposta);
  const retorno = await fetch(`${front.base}/senado/senadores/${codigo}/${consulta}`);
  return { status: retorno.status, html: await retorno.text() };
}

test("senador: nome, partido, UF e código no Senado", async () => {
  const { status, html } = await pagina();

  assert.equal(status, 200);
  assert.match(html, /<h1[^>]*>Ana do Senado<\/h1>/);
  for (const trecho of ["XYZ", "SP", "5012"]) {
    assert.ok(html.includes(trecho), `faltou "${trecho}" no HTML`);
  }
});

// P-28, tarefa 3, fatia 2b: a tabela de 5 colunas estoura a 375 px; ver `deputado-votos.test.mjs`.
test("senador: a tabela de votos fica numa região rolável, rotulada e focável, com a legenda de sempre", async () => {
  const legenda = "Votos no Senado, da votação mais recente para a mais antiga";
  const { status, html } = await pagina();

  assert.equal(status, 200);
  assert.ok(
    html.includes(
      `<div class="rolagem" role="region" aria-label="${legenda}" tabindex="0">` +
        `<table class="tabela"><caption>${legenda}</caption>`,
    ),
    "a tabela de votos não está dentro da região rolável",
  );
  assert.equal((html.match(/role="region"/g) ?? []).length, 1);
});

test("origem: perfil e votos têm títulos distintos, cada um sobre o seu conjunto", async () => {
  const { status, html } = await pagina();

  assert.equal(status, 200);
  assert.deepEqual(origensDaPagina(html), [
    ["Origem dos dados: perfil", "Senadores em exercício"],
    ["Origem dos dados: votos", "Votações do Senado"],
  ]);
});

test("origem: sem votos só o bloco do perfil", async () => {
  const { status, html } = await pagina(CODIGO, undefined, {
    votos: { status: 200, corpo: historico({ votos: [], total_paginas: 0, atribuicao: null }) },
  });

  assert.equal(status, 200);
  assert.deepEqual(origensDaPagina(html), [["Origem dos dados: perfil", "Senadores em exercício"]]);
});

test("origem: dentro das seções do senador continua nível 3, sem salto", async () => {
  const { html } = await pagina();

  assert.deepEqual(niveisDasOrigens(html), [3, 3]);
  assert.deepEqual(saltosDeTitulo(html), []);
});

test("em exercício: a página diz isso e não fala de saída", async () => {
  const { status, html } = await pagina();

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(html.includes("Em exercício"));
  assert.ok(!html.includes("Fora da lista"));
});

test("fora da lista: mostra a data da coleta e a ressalva de que não é o fim do mandato", async () => {
  const controle = await pagina();
  assert.equal(controle.status, 200, "controle: a página precisa existir");

  const { html } = await pagina(CODIGO, {
    status: 200,
    corpo: perfil({
      senador: { em_exercicio: false, saiu_da_lista_em: "2026-11-12T20:00:00+00:00" },
    }),
  });

  assert.ok(html.includes("Fora da lista"));
  // 2026-11-12T20:00Z é 12/11/2026 17:00 em Brasília.
  assert.match(html, /12\/11\/2026[^<]*17:00/);
  assert.match(html, /coleta/i);
  assert.match(html, /não diz o motivo/i);
  assert.ok(!html.includes("Em exercício"));
});

test("partido nulo some da página; 'S/Partido' vira 'Sem partido'", async () => {
  // Sem votos: a tabela de votos tem a coluna "Partido (à época)" e esconderia o que se testa aqui.
  const semVotos = {
    votos: { status: 200, corpo: historico({ votos: [], total_paginas: 0, atribuicao: null }) },
  };
  const controle = await pagina(CODIGO, undefined, semVotos);
  assert.ok(controle.html.includes("Partido"), "controle: com partido o rótulo aparece");

  const nulo = await pagina(
    CODIGO,
    { status: 200, corpo: perfil({ senador: { partido: null } }) },
    semVotos,
  );
  assert.equal(nulo.status, 200);
  assert.ok(!nulo.html.includes("Partido"));
  assert.ok(!nulo.html.includes(">null<"));

  const sem = await pagina(
    CODIGO,
    { status: 200, corpo: perfil({ senador: { partido: "S/Partido" } }) },
    semVotos,
  );
  assert.ok(sem.html.includes("Sem partido"));
  assert.ok(!sem.html.includes("S/Partido"));
});

test("atribuição: fonte, conjunto, coleta em horário de Brasília e link do original", async () => {
  const { html } = await pagina();

  assert.ok(html.includes("Senado Federal: Dados Abertos"));
  assert.ok(html.includes("Senadores em exercício"));
  // 2026-11-13T09:00Z é 13/11/2026 06:00 em Brasília.
  assert.match(html, /13\/11\/2026[^<]*06:00/);
  assert.ok(
    html.includes('href="https://dados.example.org/dadosabertos/senador/lista/atual.json"'),
  );
});

for (const perigoso of ["javascript:alert(1)", "data:text/html,<b>x</b>", "//evil.example.org/x"]) {
  test(`link da fonte que não é http(s) vira texto, sem href: ${perigoso}`, async () => {
    const atribuicao = atribuicaoPadrao({ url_origem: perigoso });
    const { status, html } = await pagina(CODIGO, { status: 200, corpo: perfil({ atribuicao }) });

    assert.equal(status, 200, "controle: a página precisa existir");
    assert.ok(!/href="(javascript|data|vbscript|ftp|\/\/)/i.test(html), "virou href");
  });
}

test("nome com HTML aparece escapado, sem tag ativa", async () => {
  const { status, html } = await pagina(CODIGO, {
    status: 200,
    corpo: perfil({ senador: { nome: "<script>alert(1)</script>" } }),
  });

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(!html.includes("<script>alert(1)</script>"));
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
});

const periodo = (partido, primeiro_voto, ultimo_voto) => ({ partido, primeiro_voto, ultimo_voto });
const DOIS_PERIODOS = [
  periodo("PL", "2026-02-24", "2026-10-07"),
  periodo("S/Partido", "2026-10-14", "2026-10-14"),
];
const comPartidos = (partidos_nos_votos) => ({ status: 200, corpo: perfil({ partidos_nos_votos }) });

test("duas siglas nos votos: título, períodos, 'Sem partido' e a nota", async () => {
  const { status, html } = await pagina(CODIGO, comPartidos(DOIS_PERIODOS));

  assert.equal(status, 200);
  assert.match(html, /<h2[^>]*>Partido nas votações nominais<\/h2>/);
  assert.match(
    html,
    /<li>PL: votações de 24\/02\/2026 a 07\/10\/2026<\/li><li>Sem partido: votações em 14\/10\/2026<\/li>/,
  );
  assert.match(
    html,
    /<p class="nota">Sigla registrada em cada votação\. Não é a data de filiação\.<\/p>/,
  );
});

test("um período só, ou nenhum: a seção de partidos não aparece", async () => {
  const controle = await pagina(CODIGO, comPartidos(DOIS_PERIODOS));
  assert.ok(controle.html.includes("Partido nas votações nominais"), "controle: com dois aparece");

  for (const partidos of [[], [periodo("PL", "2026-02-24", "2026-10-07")]]) {
    const { status, html } = await pagina(CODIGO, comPartidos(partidos));

    assert.equal(status, 200);
    assert.ok(!html.includes("Partido nas votações nominais"));
    assert.ok(!html.includes("votações de 24/02/2026"));
  }
});

for (const [caso, partidos] of [
  ["ausente", undefined],
  ["não é lista", "PL"],
  ["partido vazio", [periodo("", "2026-02-24", "2026-10-07")]],
  ["primeira data inexistente", [periodo("PL", "2026-02-30", "2026-10-07")]],
  ["período invertido", [periodo("PL", "2026-10-07", "2026-02-24")]],
]) {
  test(`partidos_nos_votos fora do formato recusa a resposta inteira (500): ${caso}`, async () => {
    const corpo = perfil();
    if (partidos === undefined) delete corpo.partidos_nos_votos;
    else corpo.partidos_nos_votos = partidos;

    const { status, html } = await pagina(CODIGO, { status: 200, corpo });

    assert.equal(status, 500);
    assert.ok(!html.includes(api.url));
  });
}

test("pessoa no TSE confirmada aparece como link", async () => {
  const { status, html } = await pagina(CODIGO, {
    status: 200,
    corpo: perfil({ pessoas_no_tse: [{ ciclo: 2026, id_tse: 40002532272 }] }),
  });

  assert.equal(status, 200);
  assert.ok(html.includes('href="/pessoas/2026-40002532272/"'));
  assert.ok(html.includes(">Pessoa no TSE (2026)<"));
});

test("sem pessoa no TSE: nenhum link nem rótulo", async () => {
  const controle = await pagina();
  assert.ok(controle.html.includes("No Senado Federal"), "controle: a página existe");
  assert.ok(!controle.html.includes("Pessoa no TSE"));
  assert.ok(!controle.html.includes('href="/pessoas/'));
});

for (const [caso, pessoas] of [
  ["pessoas_no_tse ausente", undefined],
  ["pessoas_no_tse não é lista", "2026-40002532272"],
  ["id_tse como texto", [{ ciclo: 2026, id_tse: "40002532272" }]],
  ["id_tse zero", [{ ciclo: 2026, id_tse: 0 }]],
  ["ciclo com 3 dígitos", [{ ciclo: 206, id_tse: 40002532272 }]],
  ["item com html", [{ ciclo: 2026, id_tse: "<script>alert(1)</script>" }]],
]) {
  test(`pessoas_no_tse fora do formato recusa a resposta inteira (500): ${caso}`, async () => {
    const corpo = perfil();
    if (pessoas === undefined) delete corpo.pessoas_no_tse;
    else corpo.pessoas_no_tse = pessoas;

    const { status, html } = await pagina(CODIGO, { status: 200, corpo });

    assert.equal(status, 500);
    assert.ok(!html.includes(api.url));
    assert.ok(!html.includes("<script>alert(1)</script>"));
  });
}

test("chave desconhecida que a API devolva não chega ao HTML", async () => {
  const controle = await pagina();
  assert.equal(controle.status, 200, "controle: a página precisa existir");

  const corpo = perfil({ campo_extra: "SEGREDO-NA-RAIZ" });
  corpo.senador.email = "SEGREDO-NO-SENADOR";
  corpo.atribuicao.interno = "SEGREDO-NA-ATRIBUICAO";
  const { html } = await pagina(CODIGO, { status: 200, corpo });

  assert.ok(!html.includes("SEGREDO"));
});

test("API responde 404: página 404 em português", async () => {
  const controle = await pagina();
  assert.equal(controle.status, 200, "controle: sem a rota, o 404 viria do Next e não da API");
  api.chamadas.length = 0;

  const { status, html } = await pagina(CODIGO, { status: 404, corpo: { erro: "não encontrado" } });

  assert.equal(status, 404);
  assert.match(html, /não encontrad/i);
  assert.deepEqual(api.chamadas, [CAMINHO_DA_API], "a API não foi chamada");
});

test("API responde 500: erro genérico, sem o endereço da API", async () => {
  const controle = await pagina();
  assert.equal(controle.status, 200, "controle: a página precisa existir");

  const { status, html } = await pagina(CODIGO, { status: 500, corpo: { erro: "boom" } });

  assert.equal(status, 500);
  assert.ok(!html.includes(api.url));
  assert.ok(!html.includes(new URL(api.url).host));
});

test("resposta fora do formato esperado: erro 500 genérico, sem o texto da resposta", async () => {
  const { status, html } = await pagina(CODIGO, {
    status: 200,
    corpo: { senador: { nome: 42 }, atribuicao: "SEGREDO-FORA-DO-FORMATO" },
  });

  assert.equal(status, 500);
  assert.ok(!html.includes("SEGREDO"));
});

// Data que o formato aceita mas que não existe no calendário: o histórico é recusado inteiro. A API
// só emite o `isoformat()` de um `DateField` (defesa em profundidade; regra do processo do Senado,
// `dataValida`, Sessão 142). O controle usa um 29 de fevereiro de ano bissexto, que existe.
const comHistorico = (votos) =>
  pagina(CODIGO, undefined, { votos: { status: 200, corpo: historico({ votos }) } });

test("histórico: data que existe no calendário (29/02 de ano bissexto) aparece formatada", async () => {
  const { status, html } = await comHistorico([itemDeVoto({ data: "2028-02-29" })]);

  assert.equal(status, 200);
  assert.ok(html.includes("29/02/2028"));
});

for (const data of ["2026-13-45", "2026-02-30", "2025-02-29"]) {
  test(`histórico: data fora do calendário (${data}) é recusada inteira`, async () => {
    const controle = await comHistorico([itemDeVoto()]);
    assert.equal(controle.status, 200, "controle: com a data certa a página existe");

    const { status, html } = await comHistorico([itemDeVoto({ data })]);

    assert.equal(status, 500);
    assert.ok(!html.includes("PL 1/2026"));
  });
}

test("`em_exercicio` que não é booleano é recusado", async () => {
  const controle = await pagina();
  assert.equal(controle.status, 200, "controle: com booleano a página existe");

  const { status } = await pagina(CODIGO, {
    status: 200,
    corpo: perfil({ senador: { em_exercicio: "true" } }),
  });

  assert.equal(status, 500);
});

// A rota do Django (`apps/legislature/urls.py`) só casa `[1-9][0-9]{0,8}`: sem zero à esquerda, sem
// `0` e só dígitos ASCII. O front recusa o mesmo, sem chamar a API. "05012" é o código da fixture
// com um zero na frente; "0042" não tem relação com ela. "٥٠١٢" (5012 em dígitos árabe-índicos) é
// guarda de regressão: passa também com o código antigo (o `\d` do JS já era só ASCII).
for (const invalido of [
  "abc",
  "1234567890",
  "-1",
  "5012x",
  "50.12",
  "05012",
  "0042",
  "0",
  "00",
  "٥٠١٢",
]) {
  test(`código malformado dá 404 sem chamar a API: ${invalido}`, async () => {
    const controle = await pagina();
    assert.equal(controle.status, 200, "controle: o código válido precisa dar 200");
    api.chamadas.length = 0;

    const { status } = await pagina(encodeURIComponent(invalido));

    assert.equal(status, 404);
    assert.deepEqual(api.chamadas, [], "o front chamou a API com código inválido");
  });
}

// Nenhum código que a rota aceita pode ser recusado: o menor, o de 9 dígitos e um com zero no meio.
for (const canonico of ["1", "5895", "100200", "999999999"]) {
  test(`código canônico segue para a API (perfil e votos): ${canonico}`, async () => {
    api.chamadas.length = 0;

    const { status } = await pagina(canonico);

    assert.equal(status, 200);
    assert.deepEqual(api.chamadas, [
      `GET /internal/v1/senadores/${canonico}/`,
      `GET /internal/v1/senadores/${canonico}/votos/?pagina=1`,
    ]);
  });
}

test("estrutura: um h1, título com o descritor e noindex", async () => {
  const { status, html } = await pagina();

  assert.equal(status, 200, "controle: a 404 do Next também tem h1, título e noindex");
  assert.equal((html.match(/<h1[ >]/g) ?? []).length, 1);
  assert.match(html, /<title>[^<]*transparência e inteligência cívica[^<]*<\/title>/);
  assert.match(html, /<meta name="robots" content="noindex/);
});

// --- Votos do senador (ADR 0030, emenda 7) -------------------------------------------------------

const CAMINHO_DOS_VOTOS = `GET /internal/v1/senadores/${CODIGO}/votos/`;

const comVotos = (corpo, consulta = "") =>
  pagina(CODIGO, { status: 200, corpo: perfil() }, { votos: { status: 200, corpo }, consulta });

// A paginação aponta para a própria página: usa o código da rota, não o que a API devolve no corpo.
test("votos: a paginação usa o código da rota, mesmo se o perfil trouxer outro `id_senado`", async () => {
  const { status, html } = await pagina(
    CODIGO,
    { status: 200, corpo: perfil({ senador: { id_senado: 0 } }) },
    {
      votos: {
        status: 200,
        corpo: { ...historico({ total_paginas: 2 }), senador: { id_senado: 0, nome: "Ana do Senado" } },
      },
    },
  );

  assert.equal(status, 200);
  assert.ok(html.includes(`href="/senado/senadores/${CODIGO}/?pagina=2"`));
  assert.ok(!html.includes('href="/senado/senadores/0/'));
});

test("votos: o 'voltar para a primeira página' também usa o código da rota", async () => {
  const { html } = await pagina(
    CODIGO,
    { status: 200, corpo: perfil({ senador: { id_senado: 0 } }) },
    { votos: { status: 200, corpo: historico({ votos: [], total_paginas: 2 }) } },
  );

  assert.ok(html.includes(`<a href="/senado/senadores/${CODIGO}/">Voltar para a primeira página</a>`));
});

test("votos: votação aberta mostra identificação, data, voto e link para a votação", async () => {
  const { status, html } = await comVotos(historico());

  assert.equal(status, 200);
  assert.ok(html.includes("PL 1/2026"));
  assert.ok(html.includes("12/11/2026"));
  assert.ok(html.includes("Sim"));
  assert.ok(html.includes("Dispõe sobre um assunto de teste."));
  assert.ok(html.includes('href="/senado/votacoes/7001/"'));
});

test("votos: votação secreta mostra 'Votou (voto secreto)' e nunca um voto Sim/Não", async () => {
  const { status, html } = await comVotos(historico({ votos: [itemSecreto()] }));

  assert.equal(status, 200);
  assert.ok(html.includes("Votou (voto secreto)"));
  assert.ok(html.includes("MSF 9/2026"));
  assert.ok(!/>Sim</.test(html) && !/>Não</.test(html), "a secreta não pode parecer um voto");
});

test("votos: item que traz `voto` e `participacao` juntos é recusado", async () => {
  const controle = await comVotos(historico());
  assert.equal(controle.status, 200, "controle: o histórico válido precisa dar 200");

  const misto = itemDeVoto({ participacao: "Votou" });
  const { status } = await comVotos(historico({ votos: [misto] }));

  assert.equal(status, 500);
});

test("votos: votação secreta com `voto` em vez de `participacao` é recusada", async () => {
  const controle = await comVotos(historico({ votos: [itemSecreto()] }));
  assert.equal(controle.status, 200, "controle: a secreta com `participacao` precisa dar 200");

  const errado = itemDeVoto({ secreta: true });
  const { status, html } = await comVotos(historico({ votos: [errado] }));

  assert.equal(status, 500);
  assert.ok(!html.includes("Sim"));
});

test("votos: votação aberta com `participacao` em vez de `voto` é recusada", async () => {
  const errado = itemDeVoto({ participacao: "Votou" });
  delete errado.voto;

  const { status } = await comVotos(historico({ votos: [errado] }));

  assert.equal(status, 500);
});

test("votos: partido e UF saem rotulados como os da época do voto", async () => {
  const { html } = await comVotos(historico({ votos: [itemDeVoto({ partido: "S/Partido" })] }));

  assert.ok(html.includes("à época"));
  assert.ok(html.includes("Sem partido"));
  assert.ok(!html.includes("S/Partido"));
});

test("votos: sigla conhecida ganha o significado da legenda; desconhecida sai crua com a nota", async () => {
  const conhecida = await comVotos(historico({ votos: [itemDeVoto({ voto: "LS" })] }));
  assert.ok(conhecida.html.includes("Licença saúde (LS)"));
  assert.ok(!conhecida.html.includes("ainda não verificou"));

  const nova = await comVotos(historico({ votos: [itemDeVoto({ voto: "XPTO" })] }));
  assert.ok(nova.html.includes("XPTO"));
  assert.ok(nova.html.includes("ainda não verificou"));
});

test("votos: primeira de duas páginas tem 'Próxima' e não tem 'Anterior'", async () => {
  const { html } = await comVotos(historico({ pagina: 1, total_paginas: 2 }));

  assert.ok(html.includes(`href="/senado/senadores/${CODIGO}/?pagina=2"`));
  assert.ok(html.includes("Próxima"));
  assert.ok(!html.includes("Anterior"));
});

test("votos: última página tem 'Anterior' e não tem 'Próxima'", async () => {
  const { html } = await comVotos(historico({ pagina: 2, total_paginas: 2 }), "?pagina=2");

  assert.ok(html.includes(`href="/senado/senadores/${CODIGO}/?pagina=1"`));
  assert.ok(html.includes("Anterior"));
  assert.ok(!html.includes("Próxima"));
});

test("votos: a página pedida vai à API; página inválida vira 1", async () => {
  await comVotos(historico({ pagina: 2, total_paginas: 2 }), "?pagina=2");
  assert.ok(api.chamadas.includes(`${CAMINHO_DOS_VOTOS}?pagina=2`));

  // "02" e "0002" valiam 2 com o `[0-9]{1,4}`; a regra do `?pagina=` é `[1-9][0-9]{0,3}` (sem zero
  // à esquerda), então o front manda a 1. "٢" (2 em dígito árabe-índico) é guarda de regressão:
  // passa também com o código antigo.
  for (const invalida of ["0", "abc", "-1", "12345", "02", "0002", "٢"]) {
    api.chamadas.length = 0;
    const { status } = await comVotos(historico(), `?pagina=${invalida}`);

    assert.equal(status, 200, `a página não pode quebrar com ?pagina=${invalida}`);
    assert.ok(api.chamadas.includes(`${CAMINHO_DOS_VOTOS}?pagina=1`), invalida);
  }
});

test("votos: sem nenhum voto coletado a página diz isso e o perfil continua", async () => {
  const { status, html } = await comVotos(
    historico({ votos: [], pagina: 1, total_paginas: 0, atribuicao: null }),
  );

  assert.equal(status, 200);
  assert.ok(html.includes("Nenhum voto coletado"));
  assert.ok(html.includes("Ana do Senado"));
});

test("votos: página além da última volta para a primeira", async () => {
  const { status, html } = await comVotos(
    historico({ votos: [], pagina: 9, total_paginas: 2, atribuicao: null }),
    "?pagina=9",
  );

  assert.equal(status, 200);
  assert.ok(html.includes("Nenhum voto nesta página"));
  assert.ok(html.includes(`href="/senado/senadores/${CODIGO}/"`));
});

test("votos: a atribuição dos votos aparece com o conjunto de votações", async () => {
  const { html } = await comVotos(historico());

  assert.ok(html.includes("Votações do Senado"));
  assert.ok(html.includes("https://dados.example.org/dadosabertos/votacao.json"));
});

test("votos: ementa e identificação com HTML aparecem escapadas", async () => {
  const { html } = await comVotos(
    historico({
      votos: [itemDeVoto({ ementa: "<script>alert(1)</script>", identificacao: "<img src=x>" })],
    }),
  );

  assert.ok(!html.includes("<script>alert(1)"));
  assert.ok(!html.includes("<img src=x>"));
});

test("votos: chave desconhecida que a API devolva não chega ao HTML", async () => {
  const corpo = historico({ votos: [itemDeVoto({ interno: "SEGREDO-NO-ITEM" })] });
  corpo.extra = "SEGREDO-NA-RAIZ";
  corpo.senador.email = "SEGREDO-NO-SENADOR";

  const { html } = await comVotos(corpo);

  assert.ok(!html.includes("SEGREDO"));
});

test("votos: API de votos com erro dá 500 genérico, sem o endereço da API", async () => {
  const controle = await comVotos(historico());
  assert.equal(controle.status, 200, "controle: com os votos a página precisa existir");

  const { status, html } = await pagina(
    CODIGO,
    { status: 200, corpo: perfil() },
    { votos: { status: 500, corpo: { erro: "boom" } } },
  );

  assert.equal(status, 500);
  assert.ok(!html.includes(api.url));
});

test("votos: 404 dos votos com o perfil existente é incoerência da API e vira 500", async () => {
  const { status } = await pagina(
    CODIGO,
    { status: 200, corpo: perfil() },
    { votos: { status: 404, corpo: { erro: "não encontrado" } } },
  );

  assert.equal(status, 500);
});

test("votos: resposta fora do formato esperado é recusada sem vazar o texto", async () => {
  const { status, html } = await comVotos({ votos: "SEGREDO-FORA-DO-FORMATO" });

  assert.equal(status, 500);
  assert.ok(!html.includes("SEGREDO"));
});

// O `codigo` da votação vira `href` na tabela; a rota do detalhe só casa `[1-9][0-9]{0,8}`.
// Fora dela, o histórico é recusado inteiro.
for (const codigo of [0, -1, 1000000000, 2147483647]) {
  test(`votos: código de votação fora da rota é recusado: ${codigo}`, async () => {
    const controle = await comVotos(historico());
    assert.equal(controle.status, 200, "controle: o histórico válido precisa dar 200");

    const { status, html } = await comVotos(historico({ votos: [itemDeVoto({ codigo })] }));

    assert.equal(status, 500);
    assert.ok(!html.includes("PL 1/2026"));
  });
}

test("votos: maior código de votação da rota (999999999) vira link", async () => {
  const { status, html } = await comVotos(
    historico({ votos: [itemDeVoto({ codigo: 999999999 })] }),
  );

  assert.equal(status, 200);
  assert.ok(html.includes('href="/senado/votacoes/999999999/"'));
});

test("votos: perfil 404 não chama a API de votos", async () => {
  const controle = await comVotos(historico());
  assert.equal(controle.status, 200, "controle: a página precisa existir");
  api.chamadas.length = 0;

  const { status } = await pagina(CODIGO, { status: 404, corpo: { erro: "não encontrado" } });

  assert.equal(status, 404);
  assert.deepEqual(api.chamadas, [CAMINHO_DA_API]);
});
