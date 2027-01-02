// Votos do deputado na página `/deputados/<legislatura>-<id>/`, contra o servidor de produção e uma
// API falsa. Dados todos sintéticos. O que mais importa: a página pede à API a rota e a página
// certas, `voto` nulo aparece como "sem posição registrada" (e não como vazio ou "null"), o partido
// é o da época do voto (não o do perfil), resposta fora do formato derruba a página sem vazar o
// texto dela, e o 404 do perfil continua sendo 404 sem chamar a rota de votos.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import {
  iniciarApiFalsa,
  iniciarNext,
  niveisDasOrigens,
  origensDaPagina,
  saltosDeTitulo,
} from "./helpers.mjs";

const ID = "57-204554";

// A legenda copia o que a documentação oficial diz, lida em 2026-11-26 em
// https://dadosabertos.camara.leg.br/howtouse/2020-02-07-dados-votacoes.html (ver o mesmo bloco em
// `votacoes-camara.test.mjs`).
const PREFIXO_DA_NOTA = "Códigos como a fonte os manda.";
const LEGENDA_DA_APROVACAO =
  "Aprovação, segundo a documentação da Câmara: 1 é votação que resultou em aprovação; 0, proposição não aprovada (rejeitada ou sem quórum); sem código, a Câmara não afirma o resultado.";
const LEGENDA_DAS_SIGLAS =
  "Votos: Abstenção, Obstrução (o parlamentar se abstém e não quer ser contado no quórum) e Artigo 17 (abstenção obrigatória do presidente, em referência ao Regimento da Câmara) entram em “outros” nos totais da Câmara.";
const LINK_DA_DOCUMENTACAO =
  '<a href="https://dadosabertos.camara.leg.br/howtouse/2020-02-07-dados-votacoes.html">documentação da Câmara</a>';

function semNota(html) {
  assert.ok(!html.includes(PREFIXO_DA_NOTA), "prefixo da nota fora de hora");
  assert.ok(!html.includes(LINK_DA_DOCUMENTACAO), "link da documentação fora de hora");
  assert.ok(!html.includes(LEGENDA_DA_APROVACAO) && !html.includes(LEGENDA_DAS_SIGLAS));
  assert.ok(!html.includes("não foi verificado"));
}
const CAMINHO_DO_PERFIL = `GET /internal/v1/deputados/${ID}/`;
const CAMINHO_DOS_VOTOS = `GET /internal/v1/deputados/${ID}/votos/`;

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

// O partido do perfil é "XYZ"; os dos votos, "ABC" e "DEF": nenhum teste pode passar por acaso
// porque o partido do voto coincide com o do perfil.
function perfil() {
  return {
    deputado: { legislatura: 57, id_camara: 204554, nome: "ANA DA CÂMARA", partido: "XYZ", uf: "SP" },
    pessoas_no_tse: [],
    partidos_nos_votos: [],
    atribuicao: atribuicaoPadrao(),
  };
}

function atribuicaoDosVotos(extra = {}) {
  return atribuicaoPadrao({
    conjunto: "Votos nominais em plenário",
    url_origem: "https://dados.example.org/api/v2/votacoes/votos.json",
    ...extra,
  });
}

// Data, órgão, descrição e aprovação de cada item vêm do conjunto das votações, outro arquivo que o
// dos votos: a página cita os dois.
function atribuicaoDasVotacoes(extra = {}) {
  return atribuicaoPadrao({
    conjunto: "Votações em plenário",
    coletado_em: "2026-11-10T12:00:00+00:00",
    url_origem: "https://dados.example.org/api/v2/votacoes/votacoes.json",
    ...extra,
  });
}

function itemDeVoto(extra = {}) {
  return {
    id: "2641546-7",
    data: "2026-11-12",
    orgao: "Plenário",
    descricao: "Aprovada a Medida Provisória nº 1/2026.",
    // A API só emite "1", "0" ou null aqui (significado: documentação da Câmara, ADR 0032 emenda 2).
    aprovacao: "1",
    id_proposicao: 9876543,
    partido: "ABC",
    voto: "Sim",
    ...extra,
  };
}

// Como a API: as duas atribuições existem juntas, e só quando a página tem votos.
function historico({
  votos = [itemDeVoto()],
  pagina = 1,
  total_paginas = 1,
  atribuicao_dos_votos,
  atribuicao_das_votacoes,
} = {}) {
  const temVotos = votos.length > 0;
  return {
    deputado: { legislatura: 57, id_camara: 204554, nome: "ANA DA CÂMARA" },
    votos,
    pagina,
    total_paginas,
    atribuicao_das_votacoes:
      atribuicao_das_votacoes === undefined
        ? temVotos
          ? atribuicaoDasVotacoes()
          : null
        : atribuicao_das_votacoes,
    atribuicao_dos_votos:
      atribuicao_dos_votos === undefined
        ? temVotos
          ? atribuicaoDosVotos()
          : null
        : atribuicao_dos_votos,
  };
}

// A página chama duas rotas da API: o perfil e os votos. `resposta` vale para o perfil e `votos`
// para a lista; `consulta` é a query string da página do front (ex.: "?pagina=2").
async function pagina(
  id = ID,
  resposta = { status: 200, corpo: perfil() },
  { votos = { status: 200, corpo: historico() }, consulta = "" } = {},
) {
  api.resposta = (req) => (req.url.startsWith(`/internal/v1/deputados/${id}/votos/`) ? votos : resposta);
  const retorno = await fetch(`${front.base}/deputados/${id}/${consulta}`);
  return { status: retorno.status, html: await retorno.text() };
}

const comVotos = (corpo, consulta = "") =>
  pagina(ID, { status: 200, corpo: perfil() }, { votos: { status: 200, corpo }, consulta });

// A linha da tabela que contém o texto dado, só até o `</tr>` (depois dela o HTML ainda tem o
// resto da página e o payload do Next, que repetiria o texto das outras linhas).
function linhaCom(html, texto) {
  return html.split("</tr>").find((trecho) => trecho.includes(texto));
}

// O texto de cada `<td>` da linha que contém `texto`, na ordem das colunas.
function celulas(html, texto) {
  const linha = linhaCom(html, texto);
  assert.ok(linha, `não achei a linha com "${texto}"`);
  return Array.from(linha.matchAll(/<td[^>]*>(.*?)<\/td>/gs), (achado) => achado[1]);
}

test("votos: cada dado cai na sua coluna (data, órgão, descrição, aprovação, partido, voto)", async () => {
  const { status, html } = await comVotos(
    historico({
      votos: [
        itemDeVoto({ id: "1-1", descricao: "Descrição A" }),
        itemDeVoto({
          id: "2-1",
          data: "2026-03-05",
          orgao: "Comissão de Teste",
          descricao: "Descrição B",
          aprovacao: "0",
          partido: "DEF",
          voto: "Não",
        }),
      ],
    }),
  );

  assert.equal(status, 200);
  assert.deepEqual(celulas(html, "Descrição A"), [
    "12/11/2026",
    "Plenário",
    "Descrição A",
    "1",
    "ABC",
    "Sim",
  ]);
  assert.deepEqual(celulas(html, "Descrição B"), [
    "05/03/2026",
    "Comissão de Teste",
    "Descrição B",
    "0",
    "DEF",
    "Não",
  ]);
  const cabecalho = Array.from(html.matchAll(/<th\s[^>]*>(.*?)<\/th>/g), (achado) => achado[1]);
  assert.deepEqual(cabecalho, [
    "Data",
    "Órgão",
    "Descrição",
    "Aprovação (código da fonte)",
    "Partido (à época)",
    "Voto",
  ]);
});

// P-28, tarefa 3, fatia 2b: a tabela de 6 colunas estoura a 375 px. A rolagem horizontal mora numa
// região rotulada e focável (o teclado só rola o que recebe foco); o `<caption>` não muda.
test("votos: a tabela fica numa região rolável, rotulada e focável, com a legenda de sempre", async () => {
  const legenda = "Votos registrados na Câmara dos Deputados";
  const { status, html } = await comVotos(historico());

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

test("votos: o código da fonte não é traduzido, e a nota traz as legendas da documentação da Câmara", async () => {
  const { status, html } = await comVotos(historico());

  assert.equal(status, 200);
  assert.ok(!/<th\s[^>]*>Resultado/.test(html), "a coluna ainda se chama Resultado");
  assert.ok(html.includes(PREFIXO_DA_NOTA));
  assert.ok(html.includes(LEGENDA_DA_APROVACAO));
  assert.ok(html.includes(LEGENDA_DAS_SIGLAS));
  assert.ok(html.includes(LINK_DA_DOCUMENTACAO));
  assert.ok(!html.includes("não foi verificado"), "a nota antiga não pode ficar ao lado da legenda");
});

test("votos: partidos diferentes na mesma página saem cada um na sua linha, não o do perfil", async () => {
  const { status, html } = await comVotos(
    historico({
      votos: [
        itemDeVoto({ id: "1-1", descricao: "Descrição A", partido: "ABC", voto: "Sim" }),
        itemDeVoto({ id: "2-1", descricao: "Descrição B", partido: "DEF", voto: "Não" }),
      ],
    }),
  );

  assert.equal(status, 200);
  const a = linhaCom(html, "Descrição A");
  const b = linhaCom(html, "Descrição B");
  assert.ok(a?.includes("ABC") && a.includes("Sim") && !a.includes("DEF"), "linha A");
  assert.ok(b?.includes("DEF") && b.includes("Não") && !b.includes("ABC"), "linha B");
  assert.ok(!a.includes("XYZ") && !b.includes("XYZ"), "o partido do perfil entrou na linha do voto");
});

test("votos: `voto` nulo aparece como 'sem posição registrada', nunca vazio nem 'null'", async () => {
  const controle = await comVotos(historico());
  assert.ok(!/sem posição registrada/i.test(controle.html), "controle: com voto a frase não aparece");

  const { status, html } = await comVotos(
    historico({
      votos: [
        itemDeVoto({ id: "1-1", descricao: "Descrição A", voto: "Sim" }),
        itemDeVoto({ id: "2-1", descricao: "Descrição B", voto: null }),
      ],
    }),
  );

  assert.equal(status, 200);
  assert.match(linhaCom(html, "Descrição B"), /sem posição registrada/i);
  assert.ok(!/sem posição registrada/i.test(linhaCom(html, "Descrição A")));
  assert.equal(celulas(html, "Descrição A")[5], "Sim");
  assert.equal(celulas(html, "Descrição B")[5], "Sem posição registrada");
});

test("votos: `aprovacao` nula deixa a célula vazia; a outra linha mantém o código", async () => {
  const { status, html } = await comVotos(
    historico({
      votos: [
        itemDeVoto({ id: "1-1", descricao: "Descrição A", aprovacao: "0" }),
        itemDeVoto({ id: "2-1", descricao: "Descrição B", aprovacao: null }),
      ],
    }),
  );

  assert.equal(status, 200);
  assert.equal(celulas(html, "Descrição A")[3], "0");
  assert.equal(celulas(html, "Descrição B")[3], "");
  assert.ok(!html.includes(">null<"));
});

test("votos: `partido` nulo não vira 'null' na tela", async () => {
  const { status, html } = await comVotos(historico({ votos: [itemDeVoto({ partido: null })] }));

  assert.equal(status, 200);
  const [, , descricao, , partido] = celulas(html, "Aprovada a Medida Provisória nº 1/2026.");
  assert.equal(descricao, "Aprovada a Medida Provisória nº 1/2026.");
  assert.equal(partido, "", "o partido nulo tem de deixar a célula vazia");
});

test("votos: sem link para proposição e sem mostrar o id da proposição", async () => {
  const { status, html } = await comVotos(historico());

  assert.equal(status, 200);
  assert.ok(html.includes("Aprovada a Medida Provisória nº 1/2026."), "controle: o voto aparece");
  assert.ok(!html.includes("9876543"), "mostrou id_proposicao");
  // Na página inteira, menos os links do menu (`/camara/votacoes/` e `/camara/proposicoes/`, que o
  // layout tem e que não são links por proposição): qualquer outro `/camara` é recusado, inclusive
  // `/camara/proposicoes/<id>/`.
  assert.ok(html.includes('href="/camara/votacoes/"'), "controle: o menu tem o link das votações");
  assert.ok(
    html.includes('href="/camara/proposicoes/"'),
    "controle: o menu tem o link das proposições",
  );
  assert.ok(
    !/href="\/camara(?!\/votacoes\/"|\/proposicoes\/")/.test(html),
    "criou link para /camara",
  );
});

test("votos: a API recebe o perfil e depois GET .../votos/?pagina=1", async () => {
  api.chamadas.length = 0;

  const { status } = await pagina();

  assert.equal(status, 200);
  assert.deepEqual(api.chamadas, [CAMINHO_DO_PERFIL, `${CAMINHO_DOS_VOTOS}?pagina=1`]);
});

test("votos: primeira de duas páginas tem 'Próxima' e não tem 'Anterior'", async () => {
  const { html } = await comVotos(historico({ pagina: 1, total_paginas: 2 }));

  assert.ok(html.includes(`href="/deputados/${ID}/?pagina=2"`));
  assert.ok(html.includes("Próxima"));
  assert.ok(!html.includes("Anterior"));
});

test("votos: última página tem 'Anterior' e não tem 'Próxima'", async () => {
  const { html } = await comVotos(historico({ pagina: 2, total_paginas: 2 }), "?pagina=2");

  assert.ok(html.includes(`href="/deputados/${ID}/?pagina=1"`));
  assert.ok(html.includes("Anterior"));
  assert.ok(!html.includes("Próxima"));
});

test("votos: página do meio de três tem as duas setas, com as páginas 2 e 4", async () => {
  const { html } = await comVotos(historico({ pagina: 3, total_paginas: 5 }), "?pagina=3");

  assert.ok(html.includes(`href="/deputados/${ID}/?pagina=2"`));
  assert.ok(html.includes(`href="/deputados/${ID}/?pagina=4"`));
  assert.ok(html.includes("Página 3 de 5"));
});

test("votos: a página pedida vai à API; página inválida vira 1", async () => {
  api.chamadas.length = 0;
  await comVotos(historico({ pagina: 2, total_paginas: 2 }), "?pagina=2");
  assert.deepEqual(api.chamadas, [CAMINHO_DO_PERFIL, `${CAMINHO_DOS_VOTOS}?pagina=2`]);

  // A regra do `?pagina=` é `[1-9][0-9]{0,3}` (sem zero à esquerda, ASCII).
  for (const invalida of ["0", "abc", "-1", "12345", "02", "0002", "٢"]) {
    api.chamadas.length = 0;
    const { status } = await comVotos(historico(), `?pagina=${invalida}`);

    assert.equal(status, 200, `a página não pode quebrar com ?pagina=${invalida}`);
    assert.deepEqual(
      api.chamadas,
      [CAMINHO_DO_PERFIL, `${CAMINHO_DOS_VOTOS}?pagina=1`],
      `?pagina=${invalida}`,
    );
  }
});

test("votos: sem nenhum voto coletado a página diz isso e o perfil continua", async () => {
  const { status, html } = await comVotos(
    historico({ votos: [], pagina: 1, total_paginas: 0 }),
  );

  assert.equal(status, 200);
  assert.ok(html.includes("Nenhum voto coletado"));
  assert.ok(!html.includes("Votos nominais em plenário"), "sem votos não há o que citar");
  assert.ok(!html.includes("Votações em plenário"), "sem votos não há o que citar");
  assert.ok(html.includes("ANA DA CÂMARA"));
  semNota(html); // sem tabela, as legendas dos códigos não fazem sentido
});

test("votos: página além da última volta para a primeira", async () => {
  const { status, html } = await comVotos(
    historico({ votos: [], pagina: 9, total_paginas: 2 }),
    "?pagina=9",
  );

  assert.equal(status, 200);
  assert.ok(html.includes("Nenhum voto nesta página"));
  assert.ok(html.includes(`href="/deputados/${ID}/"`));
  assert.ok(!html.includes("Anterior"), "não há setas na página vazia");
  assert.ok(!html.includes("Próxima"), "não há setas na página vazia");
  semNota(html); // sem tabela, as legendas dos códigos não fazem sentido
});

test("votos: a atribuição dos votos aparece com o conjunto e o link do original", async () => {
  const { html } = await comVotos(historico());

  assert.ok(html.includes("Votos nominais em plenário"));
  assert.ok(html.includes('href="https://dados.example.org/api/v2/votacoes/votos.json"'));
});

test("votos: a atribuição das votações aparece à parte, com o conjunto e o link do original", async () => {
  const { html } = await comVotos(historico());

  assert.ok(html.includes("Votações em plenário"));
  assert.ok(html.includes('href="https://dados.example.org/api/v2/votacoes/votacoes.json"'));
});

test("votos: as três origens da página (perfil, votações e votos) aparecem, cada uma uma vez", async () => {
  const { html } = await comVotos(historico());

  for (const conjunto of [
    "Deputados em exercício (legislatura atual)",
    "Votações em plenário",
    "Votos nominais em plenário",
  ]) {
    assert.equal(html.split(`<dd>${conjunto}</dd>`).length - 1, 1, conjunto);
  }
  assert.deepEqual(origensDaPagina(html), [
    ["Origem dos dados: perfil", "Deputados em exercício (legislatura atual)"],
    ["Origem dos dados: votações", "Votações em plenário"],
    ["Origem dos dados: votos", "Votos nominais em plenário"],
  ]);
});

test("votos: a origem dentro das seções do deputado continua nível 3, sem salto", async () => {
  const { html } = await comVotos(historico());

  assert.deepEqual(niveisDasOrigens(html), [3, 3, 3]);
  assert.deepEqual(saltosDeTitulo(html), []);
});

test("votos: a atribuição das votações fica dentro da seção de votos", async () => {
  const { html } = await comVotos(historico());

  // A seção de votos é a última da página: tudo o que vem depois do seu `aria-labelledby` é dela.
  const inicio = html.indexOf('aria-labelledby="deputado-votos"');
  assert.ok(inicio > 0, "não achei a seção de votos");
  const antes = html.slice(0, inicio);
  const depois = html.slice(inicio);
  assert.ok(antes.includes("<dd>Deputados em exercício (legislatura atual)</dd>"));
  assert.ok(!antes.includes("<dd>Votações em plenário</dd>"));
  assert.ok(depois.includes("<dd>Votações em plenário</dd>"));
  assert.ok(depois.includes("<dd>Votos nominais em plenário</dd>"));
  assert.ok(!depois.includes("<dd>Deputados em exercício"), "a origem do perfil fica na outra seção");
});

// Guarda de regressão, passa antes e depois da implementação (o `Atribuicao` já recusava o link).
test("votos: link da atribuição que não é http(s) vira texto, sem href", async () => {
  const perigosa = { url_origem: "javascript:alert(1)" };
  const { status, html } = await comVotos(
    historico({
      atribuicao_dos_votos: atribuicaoDosVotos(perigosa),
      atribuicao_das_votacoes: atribuicaoDasVotacoes(perigosa),
    }),
  );

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(!/href="javascript/i.test(html), "virou href");
});

test("votos: órgão, descrição, aprovação, partido e voto com HTML aparecem escapados", async () => {
  const { status, html } = await comVotos(
    historico({
      votos: [
        itemDeVoto({
          orgao: "<img src=x>",
          descricao: "<script>alert(1)</script>",
          aprovacao: "<s>1</s>",
          partido: "<u>ABC</u>",
          voto: "<b>Sim</b>",
        }),
      ],
    }),
  );

  assert.equal(status, 200);
  for (const cru of [
    "<script>alert(1)",
    "<img src=x>",
    "<s>1</s>",
    "<u>ABC</u>",
    "<b>Sim</b>",
  ]) {
    assert.ok(!html.includes(cru), `${cru} saiu sem escapar`);
  }
  for (const escapado of [
    "&lt;script&gt;alert(1)&lt;/script&gt;",
    "&lt;s&gt;1&lt;/s&gt;",
    "&lt;u&gt;ABC&lt;/u&gt;",
    "&lt;b&gt;Sim&lt;/b&gt;",
  ]) {
    assert.ok(html.includes(escapado), `faltou ${escapado}`);
  }
});

// Guarda de regressão, passa antes e depois da implementação (a página só mostra o que conhece).
test("votos: chave desconhecida que a API devolva não chega ao HTML", async () => {
  const corpo = historico({ votos: [itemDeVoto({ interno: "SEGREDO-NO-ITEM" })] });
  corpo.extra = "SEGREDO-NA-RAIZ";
  corpo.deputado.email = "SEGREDO-NO-DEPUTADO";
  corpo.atribuicao_dos_votos.interno = "SEGREDO-NA-ATRIBUICAO-DOS-VOTOS";
  corpo.atribuicao_das_votacoes.interno = "SEGREDO-NA-ATRIBUICAO-DAS-VOTACOES";

  const { status, html } = await comVotos(corpo);

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(!html.includes("SEGREDO"));
});

test("votos: estrutura: um h1 e a seção 'Votos'", async () => {
  const { status, html } = await comVotos(historico());

  assert.equal(status, 200);
  assert.equal((html.match(/<h1[ >]/g) ?? []).length, 1);
  assert.match(html, /<h2[^>]*>Votos<\/h2>/);
});

// Cada caso quebra uma única chave do formato; o controle (histórico íntegro) precisa dar 200.
const CORPOS_FORA_DO_FORMATO = {
  "voto de tipo errado": (c) => (c.votos[0].voto = 7),
  "voto ausente": (c) => delete c.votos[0].voto,
  "partido de tipo errado": (c) => (c.votos[0].partido = 7),
  "partido ausente": (c) => delete c.votos[0].partido,
  "aprovacao de tipo errado": (c) => (c.votos[0].aprovacao = 1),
  "id do voto numérico": (c) => (c.votos[0].id = 2641546),
  "data numérica": (c) => (c.votos[0].data = 20261112),
  "orgao nulo": (c) => (c.votos[0].orgao = null),
  "descricao nula": (c) => (c.votos[0].descricao = null),
  "id_proposicao em texto": (c) => (c.votos[0].id_proposicao = "9876543"),
  "item que não é objeto": (c) => (c.votos[0] = "SEGREDO-FORA-DO-FORMATO"),
  "votos que não é lista": (c) => (c.votos = "SEGREDO-FORA-DO-FORMATO"),
  "pagina em texto": (c) => (c.pagina = "1"),
  "total_paginas ausente": (c) => delete c.total_paginas,
  "atribuicao_dos_votos que não é objeto": (c) =>
    (c.atribuicao_dos_votos = "SEGREDO-FORA-DO-FORMATO"),
  "atribuicao_dos_votos sem conjunto": (c) => delete c.atribuicao_dos_votos.conjunto,
  "atribuicao_dos_votos ausente": (c) => delete c.atribuicao_dos_votos,
  "atribuicao_dos_votos nula com votos": (c) => (c.atribuicao_dos_votos = null),
  "atribuicao_das_votacoes que não é objeto": (c) =>
    (c.atribuicao_das_votacoes = "SEGREDO-FORA-DO-FORMATO"),
  "atribuicao_das_votacoes sem conjunto": (c) => delete c.atribuicao_das_votacoes.conjunto,
  "atribuicao_das_votacoes ausente": (c) => delete c.atribuicao_das_votacoes,
  "atribuicao_das_votacoes nula com votos": (c) => (c.atribuicao_das_votacoes = null),
  "só a chave antiga 'atribuicao'": (c) => {
    c.atribuicao = c.atribuicao_dos_votos;
    delete c.atribuicao_dos_votos;
    delete c.atribuicao_das_votacoes;
  },
  "atribuicao_dos_votos com a lista vazia": (c) => {
    c.votos = [];
    c.atribuicao_das_votacoes = null;
  },
  "atribuicao_das_votacoes com a lista vazia": (c) => {
    c.votos = [];
    c.atribuicao_dos_votos = null;
  },
  "deputado sem nome": (c) => delete c.deputado.nome,
  "deputado.legislatura em texto": (c) => (c.deputado.legislatura = "57"),
  "deputado.id_camara em texto": (c) => (c.deputado.id_camara = "204554"),
};

for (const [nome, estragar] of Object.entries(CORPOS_FORA_DO_FORMATO)) {
  test(`votos: resposta fora do formato (${nome}) vira 500 sem vazar o texto`, async () => {
    const controle = await comVotos(historico());
    assert.equal(controle.status, 200, "controle: o histórico íntegro precisa dar 200");

    const corpo = historico();
    estragar(corpo);
    const { status, html } = await comVotos(corpo);

    assert.equal(status, 500);
    assert.ok(!html.includes("SEGREDO"));
  });
}

// Data que o formato aceita mas que não existe no calendário: os votos são recusados inteiros. A API
// só emite o `isoformat()` de um `DateField` (defesa em profundidade; regra do processo do Senado,
// `dataValida`, Sessão 142). O controle usa um 29 de fevereiro de ano bissexto, que existe.
test("votos: data que existe no calendário (29/02 de ano bissexto) aparece formatada", async () => {
  const { status, html } = await comVotos(historico({ votos: [itemDeVoto({ data: "2028-02-29" })] }));

  assert.equal(status, 200);
  assert.ok(html.includes("29/02/2028"));
});

for (const data of ["2026-13-45", "2026-02-30", "2025-02-29"]) {
  test(`votos: data fora do calendário (${data}) é recusada inteira`, async () => {
    const controle = await comVotos(historico());
    assert.equal(controle.status, 200, "controle: com a data certa a página existe");

    const { status, html } = await comVotos(historico({ votos: [itemDeVoto({ data })] }));

    assert.equal(status, 500);
    assert.ok(!html.includes("Aprovada a Medida Provisória"));
  });
}

test("votos: corpo que não é JSON vira 500 sem vazar o texto", async () => {
  const { status, html } = await comVotos("SEGREDO-NAO-E-JSON");

  assert.equal(status, 500);
  assert.ok(!html.includes("SEGREDO"));
});

test("votos: API de votos com erro dá 500 genérico, sem o endereço da API", async () => {
  const controle = await comVotos(historico());
  assert.equal(controle.status, 200, "controle: com os votos a página precisa existir");

  const { status, html } = await pagina(
    ID,
    { status: 200, corpo: perfil() },
    { votos: { status: 500, corpo: { erro: "boom" } } },
  );

  assert.equal(status, 500);
  assert.ok(!html.includes(api.url));
  assert.ok(!html.includes(new URL(api.url).host));
});

test("votos: 404 dos votos com o perfil existente é incoerência da API e vira 500", async () => {
  const controle = await comVotos(historico());
  assert.equal(controle.status, 200, "controle: a página precisa existir");

  const { status } = await pagina(
    ID,
    { status: 200, corpo: perfil() },
    { votos: { status: 404, corpo: { erro: "não encontrado" } } },
  );

  assert.equal(status, 500);
});

// Guarda de regressão, passa antes e depois da implementação (sem ela a página nem chama os votos).
test("votos: perfil 404 continua 404 e não chama a API de votos", async () => {
  const controle = await comVotos(historico());
  assert.equal(controle.status, 200, "controle: a página precisa existir");
  api.chamadas.length = 0;

  const { status, html } = await pagina(ID, { status: 404, corpo: { erro: "não encontrado" } });

  assert.equal(status, 404);
  assert.match(html, /não encontrad/i);
  assert.deepEqual(api.chamadas, [CAMINHO_DO_PERFIL]);
});
