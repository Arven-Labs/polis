// Parlamentares em exercício na `/busca/` (ADR 0046), contra o servidor de produção e uma API falsa.
// Dados todos sintéticos. O que mais importa: a seção vem entre o atalho e as pessoas; some com UF
// ou partido; um id só vira link se a rota do perfil o aceitar; e a falha dela não derruba a página.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { iniciarApiFalsa, iniciarNext, origensDaPagina } from "./helpers.mjs";

const CAMINHO_DOS_PARLAMENTARES = "/internal/v1/busca/parlamentares/";
const CAMINHO_DO_ATALHO = "/internal/v1/busca/proposicoes/";
const TITULO = '<h2 id="parlamentares">Parlamentares em exercício</h2>';
const CAMARA = "<h3>Câmara dos Deputados</h3>";
const SENADO = "<h3>Senado Federal</h3>";
const NOTA_DA_FALHA =
  "A busca de parlamentares não respondeu agora; as pessoas abaixo vêm das candidaturas.";
const NOTA_DA_FALHA_SEM_PESSOAS =
  "A busca de parlamentares não respondeu agora. Tente de novo em instantes.";
const SEM_CANDIDATURA = "Nenhuma candidatura encontrada com esse nome.";
const SEM_PESSOA = "Nenhuma pessoa encontrada. Digite pelo menos 2 letras ou números.";
const LINK_DE_DEPUTADO = /href="\/deputados\/[^"]+\/"/;
const LINK_DE_SENADOR = /href="\/senado\/senadores\/[^"/]+\/"/;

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

function atribuicao(conjunto) {
  return {
    fonte: "Fonte sintética de teste",
    conjunto,
    coletado_em: "2026-11-28T09:00:00+00:00",
    url_origem: "https://dados.example.org/origem",
    licenca: { id: null, url: null },
  };
}

function deputado(extra = {}) {
  return { legislatura: 57, id_camara: 204554, nome: "Ana Silva", partido: "ABC", uf: "BA", ...extra };
}

function senador(extra = {}) {
  return { id_senado: 5012, nome: "Bruno Silva", partido: "XYZ", uf: "CE", ...extra };
}

// O corpo da rota. A atribuição de cada casa acompanha a lista (`null` se ela vem vazia).
function parlamentares({ deputados = [deputado()], senadores = [senador()], ...extra } = {}) {
  return {
    status: 200,
    corpo: {
      deputados,
      senadores,
      atribuicao_dos_deputados: deputados.length > 0 ? atribuicao("Deputados sintéticos") : null,
      atribuicao_dos_senadores: senadores.length > 0 ? atribuicao("Senadores sintéticos") : null,
      ...extra,
    },
  };
}

const NINGUEM = () => parlamentares({ deputados: [], senadores: [] });

function pessoa(id = "2026-123") {
  return { id, nome: "MARIA SILVA", ciclo: 2026, uf: "SP", partido: "XYZ", aproximado: false };
}

function pessoas(...resultados) {
  return { status: 200, corpo: { resultados } };
}

function atalho() {
  return {
    status: 200,
    corpo: {
      proposicoes: [
        { id_camara: 2345678, titulo: "PL 100/2024", tipo: "PL", numero: 100, ano: 2024 },
      ],
      processos: [],
      proposicoes_truncado: false,
      processos_truncado: false,
      atribuicao_das_proposicoes: atribuicao("Proposições sintéticas"),
      atribuicao_dos_processos: null,
    },
  };
}

function limpo(html) {
  return html.replaceAll("<!-- -->", "");
}

async function buscar(
  query,
  { achados = parlamentares(), gente = pessoas(pessoa()), proposicoes = atalho() } = {},
) {
  api.resposta = (req) => {
    if (req.url.startsWith(CAMINHO_DOS_PARLAMENTARES)) return achados;
    if (req.url.startsWith(CAMINHO_DO_ATALHO)) return proposicoes;
    return gente;
  };
  api.chamadas.length = 0;
  const retorno = await fetch(`${front.base}/busca/${query}`);
  const chamadas = api.chamadas.filter((chamada) => chamada.includes(CAMINHO_DOS_PARLAMENTARES));
  return { status: retorno.status, html: limpo(await retorno.text()), chamadas };
}

function contar(html, trecho) {
  return html.split(trecho).length - 1;
}

// Conta a nota como elemento: o texto solto também vai no payload RSC do Next.
const notaDeFalha = (texto) => `<p class="nota">${texto}</p>`;

function semSecao({ html }) {
  assert.equal(contar(html, TITULO), 0);
  assert.ok(!LINK_DE_DEPUTADO.test(html), "link de deputado sem seção");
  assert.ok(!LINK_DE_SENADOR.test(html), "link de senador sem seção");
}

test("q=silva: as duas casas, com link para o perfil, UF, partido e o q certo na API", async () => {
  const { status, html, chamadas } = await buscar("?q=silva");

  assert.equal(status, 200);
  assert.deepEqual(chamadas, ["GET /internal/v1/busca/parlamentares/?q=silva"]);
  assert.equal(contar(html, TITULO), 1);
  assert.equal(contar(html, CAMARA), 1);
  assert.equal(contar(html, SENADO), 1);
  assert.match(
    html,
    /<a href="\/deputados\/57-204554\/">Ana Silva<\/a><span class="detalhe">BA · ABC<\/span>/,
  );
  assert.match(
    html,
    /<a href="\/senado\/senadores\/5012\/">Bruno Silva<\/a><span class="detalhe">CE · XYZ<\/span>/,
  );
});

test("o nome com HTML aparece escapado, sem tag ativa", async () => {
  const { html } = await buscar("?q=silva", {
    achados: parlamentares({ deputados: [deputado({ nome: "<b>x</b>" })] }),
  });

  assert.ok(html.includes("&lt;b&gt;x&lt;/b&gt;"));
  assert.ok(!html.includes("<b>x</b>"));
});

test("a ordem na página é atalho, parlamentares, pessoas", async () => {
  const { html } = await buscar("?q=PL+100%2F2024");
  const posicoes = [
    html.indexOf('<h2 id="identificacao">'),
    html.indexOf(TITULO),
    html.indexOf('<h2 id="resultados">'),
  ];

  assert.ok(!posicoes.includes(-1), `falta uma das três seções: ${posicoes}`);
  assert.deepEqual(posicoes, [...posicoes].sort((a, b) => a - b));
});

for (const filtro of ["uf=SP", "partido=PT"]) {
  test(`com ${filtro} a seção some e a rota não é chamada`, async () => {
    const controle = await buscar("?q=silva");
    assert.equal(contar(controle.html, TITULO), 1, "controle: sem filtro a seção aparece");

    const comFiltro = await buscar(`?q=silva&${filtro}`);

    assert.equal(comFiltro.status, 200);
    assert.deepEqual(comFiltro.chamadas, []);
    semSecao(comFiltro);
  });
}

test("uf que não existe é ignorada, então a seção aparece", async () => {
  const { html, chamadas } = await buscar("?q=silva&uf=XX");

  assert.equal(chamadas.length, 1);
  assert.equal(contar(html, TITULO), 1);
});

test("sem q a rota não é chamada", async () => {
  const resultado = await buscar("");

  assert.equal(resultado.status, 200);
  assert.deepEqual(resultado.chamadas, []);
  semSecao(resultado);
});

test("as duas listas vazias: sem seção, e os textos de pessoas são os de sempre", async () => {
  const comGente = await buscar("?q=silva", {
    achados: NINGUEM(),
    gente: pessoas(pessoa("2026-1"), pessoa("2026-2"), pessoa("2026-3")),
  });
  semSecao(comGente);
  assert.ok(comGente.html.includes('<h2 id="resultados">3 resultados</h2>'));

  const semGente = await buscar("?q=silva", { achados: NINGUEM(), gente: pessoas() });
  semSecao(semGente);
  assert.ok(semGente.html.includes(SEM_PESSOA));
  assert.ok(!semGente.html.includes(SEM_CANDIDATURA));
});

test("há parlamentar e nenhuma pessoa: diz que não há candidatura", async () => {
  const { html } = await buscar("?q=silva", { gente: pessoas() });

  assert.equal(contar(html, TITULO), 1);
  assert.equal(contar(html, `<p role="status">${SEM_CANDIDATURA}</p>`), 1);
  assert.ok(!html.includes("Nenhuma pessoa encontrada"));
});

test("com a seção na tela, a contagem de pessoas é de candidaturas", async () => {
  const uma = await buscar("?q=silva");
  assert.ok(uma.html.includes('<h2 id="resultados">1 candidatura</h2>'));

  const tres = await buscar("?q=silva", {
    gente: pessoas(pessoa("2026-1"), pessoa("2026-2"), pessoa("2026-3")),
  });
  assert.ok(tres.html.includes('<h2 id="resultados">3 candidaturas</h2>'));
});

test("a rota responde 500 e há pessoas: nota, e o resto da página como sem a seção", async () => {
  const resultado = await buscar("?q=silva", {
    achados: { status: 500, corpo: {} },
    gente: pessoas(pessoa("2026-1"), pessoa("2026-2"), pessoa("2026-3")),
  });

  assert.equal(resultado.status, 200);
  assert.equal(contar(resultado.html, notaDeFalha(NOTA_DA_FALHA)), 1);
  assert.equal(contar(resultado.html, NOTA_DA_FALHA_SEM_PESSOAS), 0);
  assert.ok(resultado.html.includes('<h2 id="resultados">3 resultados</h2>'));
  semSecao(resultado);
  assert.ok(!resultado.html.includes(api.url), "o endereço da API vazou");
});

test("a rota responde 500 e não há pessoas: a nota não as promete", async () => {
  const { status, html } = await buscar("?q=silva", {
    achados: { status: 500, corpo: {} },
    gente: pessoas(),
  });

  assert.equal(status, 200);
  assert.equal(contar(html, notaDeFalha(NOTA_DA_FALHA_SEM_PESSOAS)), 1);
  assert.equal(contar(html, NOTA_DA_FALHA), 0);
  assert.ok(html.includes(SEM_PESSOA));
  assert.ok(!html.includes(SEM_CANDIDATURA));
});

test("atalho e parlamentares falham juntos: as duas notas e as pessoas", async () => {
  const falha = { status: 500, corpo: {} };
  const { status, html } = await buscar("?q=PL+100%2F2024", {
    achados: falha,
    proposicoes: falha,
  });

  assert.equal(status, 200);
  assert.equal(contar(html, notaDeFalha(NOTA_DA_FALHA)), 1);
  assert.equal(contar(html, '<p class="nota">O atalho por identificação não respondeu agora;'), 1);
  assert.match(html, /href="\/pessoas\/2026-123\/"/);
});

for (const [descricao, achados] of Object.entries({
  "id de deputado em texto": parlamentares({ deputados: [deputado({ id_camara: "1/../x" })] }),
  "id de deputado zero": parlamentares({ deputados: [deputado({ id_camara: 0 })] }),
  "deputado sem nome": parlamentares({ deputados: [deputado({ nome: undefined })] }),
  "id de senador zero": parlamentares({ senadores: [senador({ id_senado: 0 })] }),
  "id de senador em texto": parlamentares({ senadores: [senador({ id_senado: "5012" })] }),
  "lista de deputados cheia sem origem": parlamentares({ atribuicao_dos_deputados: null }),
  "lista de senadores cheia sem origem": parlamentares({ atribuicao_dos_senadores: null }),
  "origem sem lista": parlamentares({
    deputados: [],
    atribuicao_dos_deputados: atribuicao("Deputados sintéticos"),
  }),
  "origem ausente": parlamentares({ atribuicao_dos_senadores: undefined }),
  "sem a lista de deputados": {
    status: 200,
    corpo: { senadores: [], atribuicao_dos_deputados: null, atribuicao_dos_senadores: null },
  },
  "sem a lista de senadores": {
    status: 200,
    corpo: { deputados: [], atribuicao_dos_deputados: null, atribuicao_dos_senadores: null },
  },
  "404 (a API nunca o faz)": { status: 404, corpo: {} },
  "resposta que não é JSON": { status: 200, corpo: "<html>" },
})) {
  test(`fora do formato (${descricao}): nota de falha e nenhum link de parlamentar`, async () => {
    const resultado = await buscar("?q=silva", { achados });

    assert.equal(resultado.status, 200);
    assert.equal(contar(resultado.html, notaDeFalha(NOTA_DA_FALHA)), 1);
    assert.match(resultado.html, /href="\/pessoas\/2026-123\/"/);
    semSecao(resultado);
  });
}

test("só senadores: só o subtítulo e a origem do Senado", async () => {
  const { html } = await buscar("?q=silva", { achados: parlamentares({ deputados: [] }) });

  assert.equal(contar(html, TITULO), 1);
  assert.equal(contar(html, SENADO), 1);
  assert.equal(contar(html, CAMARA), 0);
  assert.deepEqual(origensDaPagina(html), [
    ["Origem dos dados: senadores", "Senadores sintéticos"],
  ]);
});

test("só deputados: só o subtítulo e a origem da Câmara", async () => {
  const { html } = await buscar("?q=silva", { achados: parlamentares({ senadores: [] }) });

  assert.equal(contar(html, CAMARA), 1);
  assert.equal(contar(html, SENADO), 0);
  assert.deepEqual(origensDaPagina(html), [
    ["Origem dos dados: deputados da Câmara", "Deputados sintéticos"],
  ]);
});

test("as duas casas: cada origem com o título certo, deputados primeiro", async () => {
  const { html } = await buscar("?q=silva");

  assert.deepEqual(origensDaPagina(html), [
    ["Origem dos dados: deputados da Câmara", "Deputados sintéticos"],
    ["Origem dos dados: senadores", "Senadores sintéticos"],
  ]);
});

test("senador S/Partido aparece como Sem partido e deputado sem partido só com a UF", async () => {
  const { html } = await buscar("?q=silva", {
    achados: parlamentares({
      deputados: [deputado({ partido: null })],
      senadores: [senador({ partido: "S/Partido" })],
    }),
  });

  assert.ok(html.includes('<span class="detalhe">BA</span>'));
  assert.ok(html.includes('<span class="detalhe">CE · Sem partido</span>'));
});
