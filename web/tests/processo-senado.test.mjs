// Página de um processo do Senado (`/senado/processos/<id>/`, ADR 0038), contra o servidor de
// produção e uma API falsa. Dados todos sintéticos. O que mais importa: a hora do informe aparece em
// Brasília a partir do instante que a API manda, e 00:00 aparece COM a hora (decisão do dono,
// 2026-11-29, não verificado; a regra de "só a data" é da Câmara, P-23); os informes saem na ordem
// da API; a ementa longa sai recolhida; o documento só é link quando a API manda o endereço; a nota
// conta os informes deste processo sem situação; a hora vem com a nota de fuso; texto da fonte sai
// escapado; id inválido é 404 sem chamar a API; e uma resposta fora do formato derruba a página
// sem mostrar nada dela, e pelo motivo certo (a mensagem do `ErroDaApi` no log do Next).
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import {
  iniciarApiFalsa,
  iniciarNext,
  niveisDasOrigens,
  origensDaPagina,
  saltosDeTitulo,
  titulosDeOrigem,
} from "./helpers.mjs";

const NOTA_DA_SITUACAO =
  "Informes sem situação neste processo: 2 de 3. A fonte nem sempre traz a situação do informe.";
const NOTA_DO_FUSO = "A hora é a da fonte, gravada como horário de Brasília (não verificado).";
const SEM_INFORME = "Nenhum informe coletado para este processo.";
const ERRO_DO_FORMATO = "a API devolveu um processo do Senado fora do formato esperado";
const ID_DO_PROCESSO = 9127383;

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

function atribuicaoDoProcesso(extra = {}) {
  return {
    fonte: "Senado Federal: Dados Abertos",
    conjunto: "Processos do Senado (sintético)",
    coletado_em: "2026-11-29T12:00:00+00:00",
    url_origem: "https://dados.example.org/senado/processo/9127383.json",
    licenca: { id: null, url: null },
    ...extra,
  };
}

function atribuicaoDosInformes(extra = {}) {
  return {
    fonte: "Senado Federal: Dados Abertos",
    conjunto: "Informes dos processos do Senado (sintético)",
    coletado_em: "2026-11-29T15:30:00+00:00",
    url_origem: "https://dados.example.org/senado/informes/9127383.json",
    licenca: { id: null, url: null },
    ...extra,
  };
}

function atribuicaoDasVotacoes(extra = {}) {
  return {
    fonte: "Senado Federal: Dados Abertos",
    conjunto: "Votações do Senado (sintético)",
    coletado_em: "2026-11-28T10:00:00+00:00",
    url_origem: "https://dados.example.org/senado/votacoes/2026.json",
    licenca: { id: null, url: null },
    ...extra,
  };
}

function votacao(extra = {}) {
  return {
    codigo: 7003,
    data: "2026-11-12",
    identificacao: "REQ 210/2026 (votação 7003)",
    resultado: "A",
    secreta: false,
    ...extra,
  };
}

function informe(extra = {}) {
  return {
    codigo: 880021,
    data_hora: "2026-05-07T16:58:00-03:00",
    ente: "SGM",
    colegiado: "PLEN",
    situacao: "AGDELIB",
    ...extra,
  };
}

function processo(extra = {}) {
  return {
    codigo: ID_DO_PROCESSO,
    codigo_da_materia: 7766554,
    identificacao: "REQ 210/2026",
    tipo: "Requerimento",
    ementa: "Requer a realização de sessão de debates sobre o tema sintético.",
    data_de_apresentacao: "2026-03-18",
    situacao: "Aguardando deliberação",
    data_da_situacao: "2026-04-02",
    ultima_atualizacao_na_fonte: "2026-11-27T09:41:00-03:00",
    endereco_do_documento: "https://legis.senado.gov.br/sdleg-getter/documento?dm=123456",
    ...extra,
  };
}

// Os três informes não são monótonos em nada que a página poderia ordenar: data e hora (07/05 16:58,
// 01/03 10:15, 07/05 00:00: desce e sobe), código (880021, 7000003, 12: sobe e desce) e ente (SGM,
// SLSF, SEXPE: sobe e desce). Ordenar no front, em qualquer sentido, muda a tabela. Dois dos três
// vêm sem situação (a nota conta 2 de 3).
function resposta(extra = {}) {
  return {
    processo: processo(),
    informes: [
      informe(),
      informe({
        codigo: 7000003,
        data_hora: "2026-03-01T10:15:00-03:00",
        ente: "SLSF",
        colegiado: "CE",
        situacao: null,
      }),
      informe({
        codigo: 12,
        data_hora: "2026-05-07T00:00:00-03:00",
        ente: "SEXPE",
        colegiado: null,
        situacao: null,
      }),
    ],
    // As votações também não são monótonas em nada que a página poderia ordenar: data (12/11, 03/10,
    // 20/11: desce e sobe) e código (7003, 7001, 7002: sobe e desce). A segunda é secreta e o
    // resultado da terceira é uma letra que o polis não conhece (sai como veio).
    votacoes: [
      votacao(),
      votacao({
        codigo: 7001,
        data: "2026-10-03",
        identificacao: "REQ 210/2026 (votação 7001)",
        resultado: "R",
        secreta: true,
      }),
      votacao({
        codigo: 7002,
        data: "2026-11-20",
        identificacao: "REQ 210/2026 (votação 7002)",
        resultado: "X",
      }),
    ],
    atribuicao_do_processo: atribuicaoDoProcesso(),
    atribuicao_dos_informes: atribuicaoDosInformes(),
    atribuicao_das_votacoes: atribuicaoDasVotacoes(),
    ...extra,
  };
}

async function abrir(caminho, corpoDaApi) {
  api.resposta = () => corpoDaApi;
  const retorno = await fetch(`${front.base}${caminho}`);
  return { status: retorno.status, html: await retorno.text() };
}

const pagina = (corpo = resposta(), id = ID_DO_PROCESSO) =>
  abrir(`/senado/processos/${id}/`, { status: 200, corpo });

// A tabela cuja legenda (`<caption>`) é `legenda`: cabeçalho e linhas, cada célula em texto.
function tabela(html, legenda) {
  const corpo = Array.from(html.matchAll(/<table[^>]*>(.*?)<\/table>/gs), (achado) => achado[1]).find(
    (conteudo) => conteudo.includes(`<caption>${legenda}</caption>`),
  );
  if (corpo === undefined) return null;
  const celulas = (linha, marca) =>
    Array.from(linha.matchAll(new RegExp(`<${marca}[^>]*>(.*?)</${marca}>`, "gs")), (a) => a[1]);
  const linhas = Array.from(corpo.matchAll(/<tr[^>]*>(.*?)<\/tr>/gs), (achado) => achado[1]);
  return {
    cabecalho: linhas.flatMap((linha) => celulas(linha, "th")),
    linhas: linhas.map((linha) => celulas(linha, "td")).filter((c) => c.length > 0),
  };
}

// Só a marcação: o payload do React (`<script>`) tem `null` e `undefined` de sobra.
const semScripts = (html) => html.replace(/<script[\s\S]*?<\/script>/g, "");

const ementas = (html) =>
  Array.from(html.matchAll(/<p class="ementa">(.*?)<\/p>/gs), (achado) => achado[1]);

// --- A página ----------------------------------------------------------------------------------

test("processo: cada origem é um título de nível 2, sem salto depois do h1", async () => {
  const { html } = await pagina();

  assert.deepEqual(niveisDasOrigens(html), [2, 2, 2]);
  assert.deepEqual(saltosDeTitulo(html), []);
});

// P-28, tarefa 3: só a tabela de 5 colunas (Votações) estoura a 375 px e tem região rolável,
// rotulada e focável. Informes (4 colunas) cabe a 375 px nas fotos do CI (dado sintético; a 320
// px o reflow da página é medido em `web/e2e/reflow-320.e2e.test.mjs`; zoom e fonte ampliada não
// medidos) e é uma tabela simples, sem parada de Tab que não rola nada (decisão do dono, Sessão
// 223).
test("processo: Votações fica na região rolável; Informes é tabela simples, sem região", async () => {
  const { status, html } = await pagina(resposta({ votacoes: [votacao()] }));

  assert.equal(status, 200);
  assert.ok(
    html.includes(
      `<div class="rolagem" role="region" aria-label="Votações" tabindex="0">` +
        `<table class="tabela"><caption>Votações</caption>`,
    ),
    "a tabela Votações não está dentro da região rolável",
  );
  assert.ok(html.includes('<table class="tabela tabela-larga"><caption>Informes</caption>'));
  assert.ok(!html.includes('aria-label="Informes"'), "Informes não deve ter região rotulada");
  assert.ok(
    !/<div[^>]*class="rolagem"[^>]*>\s*<table[^>]*><caption>Informes<\/caption>/.test(html),
    "Informes não pode estar dentro de um wrapper .rolagem",
  );
  assert.equal((html.match(/role="region"/g) ?? []).length, 1);
});

test("processo: identificação no h1, os campos e a ementa", async () => {
  const { status, html } = await pagina();

  assert.equal(status, 200);
  assert.match(html, /<h1[^>]*>REQ 210\/2026<\/h1>/);
  for (const [rotulo, valor] of [
    ["Tipo", "Requerimento"],
    ["Apresentação", "18/03/2026"],
    ["Situação", "Aguardando deliberação"],
    ["Data da situação", "02/04/2026"],
    ["Última atualização na fonte", "27/11/2026 às 09:41"],
  ]) {
    assert.ok(html.includes(`<dt>${rotulo}</dt><dd>${valor}</dd>`), `faltou: ${rotulo}: ${valor}`);
  }
  assert.deepEqual(ementas(html), ["Requer a realização de sessão de debates sobre o tema sintético."]);
  assert.ok(!html.includes("<details"), "ementa curta não é recolhida");
});

test("processo: chama a API uma vez, na rota do id da URL (e não do código da resposta)", async () => {
  api.chamadas.length = 0;

  const { status } = await pagina(resposta(), 5001);

  assert.equal(status, 200, "controle: a página existe");
  assert.deepEqual(api.chamadas, ["GET /internal/v1/senado/processos/5001/"]);
});

test("processo: tabela de informes na ordem da API, cada dado na sua coluna, hora em Brasília", async () => {
  const { html } = await pagina();

  const informes = tabela(html, "Informes");
  assert.ok(informes, "não achei a tabela de informes");
  assert.deepEqual(informes.cabecalho, [
    "Data e hora",
    "Ente",
    "Colegiado",
    "Situação iniciada (sigla)",
  ]);
  assert.deepEqual(informes.linhas, [
    ["07/05/2026 às 16:58", "SGM", "PLEN", "AGDELIB"],
    ["01/03/2026 às 10:15", "SLSF", "CE", ""],
    ["07/05/2026 às 00:00", "SEXPE", "", ""],
  ]);
});

test("processo: informe em 00:00 de Brasília mostra a hora (decisão do dono, não verificado)", async () => {
  const { html } = await pagina(
    resposta({
      informes: [informe({ data_hora: "2026-01-02T00:00:00-03:00", ente: "SOMENTE_MEIA_NOITE" })],
    }),
  );

  assert.deepEqual(tabela(html, "Informes").linhas, [
    ["02/01/2026 às 00:00", "SOMENTE_MEIA_NOITE", "PLEN", "AGDELIB"],
  ]);
});

test("processo: a ementa com mais de 300 caracteres sai recolhida, com o texto inteiro no details", async () => {
  const longa = `Requer ${"palavra ".repeat(60)}FINAL`;
  assert.ok(longa.length > 300);

  const { status, html } = await pagina(resposta({ processo: processo({ ementa: longa }) }));

  assert.equal(status, 200);
  assert.deepEqual(ementas(html), [`Requer ${"palavra ".repeat(36)}palav…`, longa]);
  assert.equal((html.match(/<details>/g) ?? []).length, 1);
  assert.ok(html.includes("<summary>Ler a ementa inteira</summary>"));
});

test("processo com documento: link para o endereço, com rel noopener noreferrer", async () => {
  const { html } = await pagina();

  const link = Array.from(html.matchAll(/<a [^>]*>/g), (achado) => achado[0]).find((tag) =>
    tag.includes("legis.senado.gov.br"),
  );
  assert.ok(link, "não achei o link do documento");
  assert.ok(link.includes('href="https://legis.senado.gov.br/sdleg-getter/documento?dm=123456"'));
  assert.ok(link.includes('rel="noopener noreferrer"'));
});

test("processo sem documento: nenhum link e nenhum rótulo do documento", async () => {
  const controle = await pagina();
  assert.ok(controle.html.includes("legis.senado.gov.br"), "controle: com o endereço há link");

  const { status, html } = await pagina(
    resposta({ processo: processo({ endereco_do_documento: null }) }),
  );

  assert.equal(status, 200);
  assert.ok(!html.includes("legis.senado.gov.br"));
  assert.ok(!html.includes("<dt>Documento</dt>"));
});

// A API só manda `https` do host do Senado (ADR 0038, decisão 3) e a página confia nisso: ela só
// passa o endereço por `linkSeguro`, que recusa o que não é http(s).
test("processo com endereço que não é http(s) (javascript:): 200, sem link e sem rótulo do documento", async () => {
  const controle = await pagina();
  assert.ok(controle.html.includes("legis.senado.gov.br"), "controle: com o endereço certo há link");

  const { status, html } = await pagina(
    resposta({ processo: processo({ endereco_do_documento: "javascript:alert(1)" }) }),
  );

  assert.equal(status, 200);
  const marcacao = semScripts(html);
  assert.ok(!marcacao.includes("javascript:"));
  assert.ok(!marcacao.includes("Documento no site do Senado"));
  assert.ok(!marcacao.includes("<dt>Documento</dt>"));
});

test("processo: campos nulos somem, sem 'null' nem 'undefined' na página", async () => {
  const { status, html } = await pagina(
    resposta({
      processo: processo({
        ementa: null,
        situacao: null,
        data_da_situacao: null,
        ultima_atualizacao_na_fonte: null,
        endereco_do_documento: null,
      }),
      informes: [informe({ colegiado: null, situacao: null })],
    }),
  );

  assert.equal(status, 200);
  const marcacao = semScripts(html);
  assert.ok(!marcacao.includes("null"));
  assert.ok(!marcacao.includes("undefined"));
  for (const rotulo of ["Situação", "Data da situação", "Última atualização na fonte", "Documento"]) {
    assert.ok(!marcacao.includes(`<dt>${rotulo}</dt>`), `rótulo sem valor: ${rotulo}`);
  }
  assert.deepEqual(ementas(marcacao), []);
  assert.deepEqual(tabela(html, "Informes").linhas, [["07/05/2026 às 16:58", "SGM", "", ""]]);
  assert.ok(marcacao.includes("Informes sem situação neste processo: 1 de 1."));
});

// A "Última atualização na fonte" também é hora da fonte, de fuso não verificado: a nota de fuso
// aparece enquanto houver alguma hora na página (informes ou essa data); a da situação, só com informes.
test("processo sem informe e com última atualização: aviso, nenhuma tabela, só a nota de fuso e só a atribuição do processo", async () => {
  const { status, html } = await pagina(
    resposta({
      informes: [],
      atribuicao_dos_informes: null,
      votacoes: [],
      atribuicao_das_votacoes: null,
    }),
  );

  assert.equal(status, 200);
  assert.ok(html.includes(SEM_INFORME));
  assert.equal(tabela(html, "Informes"), null);
  assert.ok(html.includes("<dt>Última atualização na fonte</dt><dd>27/11/2026 às 09:41</dd>"));
  assert.ok(html.includes(`<p class="nota">${NOTA_DO_FUSO}</p>`));
  assert.ok(!html.includes("Informes sem situação neste processo"));
  assert.ok(html.includes("Processos do Senado (sintético)"));
  assert.ok(!html.includes("Informes dos processos do Senado (sintético)"));
  assert.deepEqual(titulosDeOrigem(html), ["Origem dos dados: processo"]);
});

test("processo sem informe e sem última atualização: nenhuma hora na página, nenhuma das duas notas", async () => {
  const { status, html } = await pagina(
    resposta({
      processo: processo({ ultima_atualizacao_na_fonte: null }),
      informes: [],
      atribuicao_dos_informes: null,
    }),
  );

  assert.equal(status, 200);
  assert.ok(html.includes(SEM_INFORME));
  assert.ok(!html.includes("<dt>Última atualização na fonte</dt>"));
  assert.ok(!html.includes(NOTA_DO_FUSO));
  assert.ok(!html.includes("Informes sem situação neste processo"));
});

// O caso que isola a metade "há informes" da condição da nota de fuso: sem "Última atualização na
// fonte" a única hora da página é a dos informes, e a nota tem de aparecer só por causa deles.
test("processo com informes e sem última atualização: a nota de fuso aparece, pela hora dos informes", async () => {
  const { status, html } = await pagina(
    resposta({ processo: processo({ ultima_atualizacao_na_fonte: null }) }),
  );

  assert.equal(status, 200);
  assert.ok(!html.includes("<dt>Última atualização na fonte</dt>"));
  assert.ok(html.includes(`<p class="nota">${NOTA_DO_FUSO}</p>`));
});

test("processo com informes: a nota conta os informes deste processo sem situação (2 de 3)", async () => {
  const { html } = await pagina();

  assert.ok(html.includes(`<p class="nota">${NOTA_DA_SITUACAO}</p>`));
});

// Sem informe sem situação a nota não tem o que contar e some (o aviso da fonte ficaria sem objeto).
test("processo com informes, todos com situação: sem a nota da situação", async () => {
  const controle = await pagina();
  assert.ok(controle.html.includes("Informes sem situação neste processo"), "controle: a nota existe");

  const { status, html } = await pagina(
    resposta({
      informes: [
        informe(),
        informe({ codigo: 7000003, ente: "SLSF", situacao: "RELATADA" }),
        informe({ codigo: 12, ente: "SEXPE", situacao: "ARQUIVADA" }),
      ],
    }),
  );

  assert.equal(status, 200);
  assert.ok(!html.includes("Informes sem situação neste processo"));
  assert.equal(tabela(html, "Informes").linhas.length, 3);
});

test("processo com informes: a nota de fuso diz que a hora é a da fonte, como horário de Brasília", async () => {
  const { html } = await pagina();

  assert.ok(html.includes(`<p class="nota">${NOTA_DO_FUSO}</p>`));
});

// A API manda `ultima_atualizacao_na_fonte` com fração de segundo quando a fonte a traz (o parser
// aceita 1 a 6 dígitos e `isoformat` escreve 6): `.956000` já derrubou a página com 500.
for (const [texto, esperado] of [
  ["2026-10-21T17:09:43-03:00", "21/10/2026 às 17:09"],
  ["2026-10-21T17:09:43.956-03:00", "21/10/2026 às 17:09"],
  ["2026-10-21T17:09:43.956000-03:00", "21/10/2026 às 17:09"],
  ["2026-10-21T17:09:43.123456-03:00", "21/10/2026 às 17:09"],
]) {
  test(`processo: última atualização ${texto} é aceita e mostrada em Brasília`, async () => {
    const { status, html } = await pagina(
      resposta({ processo: processo({ ultima_atualizacao_na_fonte: texto }) }),
    );

    assert.equal(status, 200);
    assert.ok(html.includes(`<dt>Última atualização na fonte</dt><dd>${esperado}</dd>`));
  });
}

test("processo com informes e votações: as três atribuições, cada uma com o conjunto e o endereço de origem", async () => {
  const { html } = await pagina();

  for (const texto of [
    "Processos do Senado (sintético)",
    "https://dados.example.org/senado/processo/9127383.json",
    "Informes dos processos do Senado (sintético)",
    "https://dados.example.org/senado/informes/9127383.json",
    "Votações do Senado (sintético)",
    "https://dados.example.org/senado/votacoes/2026.json",
  ]) {
    assert.ok(html.includes(texto), `faltou: ${texto}`);
  }
  assert.deepEqual(origensDaPagina(html), [
    ["Origem dos dados: processo", "Processos do Senado (sintético)"],
    ["Origem dos dados: informes", "Informes dos processos do Senado (sintético)"],
    ["Origem dos dados: votações", "Votações do Senado (sintético)"],
  ]);
});

// --- Votações que citam o processo -------------------------------------------------------------

test("processo: tabela de votações na ordem da API, com link para a votação, resultado e marca de secreta", async () => {
  const { html } = await pagina();

  const votacoes = tabela(html, "Votações");
  assert.ok(votacoes, "não achei a tabela de votações");
  assert.deepEqual(votacoes.cabecalho, ["Data", "Votação", "Código", "Resultado", "Secreta"]);
  assert.deepEqual(votacoes.linhas, [
    ["12/11/2026", '<a href="/senado/votacoes/7003/">REQ 210/2026 (votação 7003)</a>', "7003", "Aprovada", ""],
    ["03/10/2026", '<a href="/senado/votacoes/7001/">REQ 210/2026 (votação 7001)</a>', "7001", "Rejeitada", "Sim"],
    ["20/11/2026", '<a href="/senado/votacoes/7002/">REQ 210/2026 (votação 7002)</a>', "7002", "X", ""],
  ]);
});

test("processo sem votação: nenhuma tabela, nenhum aviso e só as atribuições que existem", async () => {
  const controle = await pagina();
  assert.ok(tabela(controle.html, "Votações"), "controle: com votações a tabela existe");

  const { status, html } = await pagina(
    resposta({ votacoes: [], atribuicao_das_votacoes: null }),
  );

  assert.equal(status, 200);
  assert.equal(tabela(html, "Votações"), null);
  assert.ok(!html.includes("Votações do Senado (sintético)"));
  assert.deepEqual(titulosDeOrigem(html), [
    "Origem dos dados: processo",
    "Origem dos dados: informes",
  ]);
  // `{votacoes.length && ...}` imprimiria um `0` solto na página: nenhum texto "0" entre tags.
  assert.ok(!/(?:>|-->)0(?:<|<!--)/.test(semScripts(html)), "um 0 solto na página");
});

// A palavra "Aprovada"/"Rejeitada" é leitura do placar, não texto da fonte (só vem a letra): a nota
// sai uma vez sob a tabela, e só quando há linha lida assim. Conta só na marcação: o payload do React
// repete o texto no mesmo HTML.
const NOTA_DO_RESULTADO_NA_MARCACAO = /<p class="nota">O Senado informa só a letra;/g;
const notasDoResultado = (html) => (semScripts(html).match(NOTA_DO_RESULTADO_NA_MARCACAO) ?? []).length;

test("processo: a nota do resultado lido pelo placar sai uma vez só, com linhas A, R e X", async () => {
  const { html } = await pagina();

  assert.ok(tabela(html, "Votações"), "controle: a tabela existe");
  assert.equal(notasDoResultado(html), 1);
});

test("processo: com só uma linha A a nota do resultado sai (e sai uma vez)", async () => {
  const { html } = await pagina(resposta({ votacoes: [votacao()] }));

  assert.equal(notasDoResultado(html), 1);
});

test("processo: só resultado que o polis não conhece (X) não leva a nota do resultado", async () => {
  const { html } = await pagina(
    resposta({
      votacoes: [votacao({ resultado: "X" }), votacao({ codigo: 7002, resultado: "Y" })],
    }),
  );

  const votacoes = tabela(html, "Votações");
  assert.ok(votacoes, "controle: a tabela existe");
  assert.deepEqual(
    votacoes.linhas.map((linha) => linha[3]),
    ["X", "Y"],
  );
  assert.equal(notasDoResultado(html), 0);
});

test("processo: X antes e A depois: a nota do resultado sai (basta uma linha lida pelo placar)", async () => {
  const { html } = await pagina(
    resposta({ votacoes: [votacao({ resultado: "X" }), votacao({ codigo: 7002 })] }),
  );

  assert.equal(notasDoResultado(html), 1);
});

test("processo sem votação: nenhuma nota do resultado", async () => {
  const { html } = await pagina(resposta({ votacoes: [], atribuicao_das_votacoes: null }));

  assert.equal(notasDoResultado(html), 0);
});

// Cada bloco depende só do seu próprio dado: sem informe, a tabela de votações e a atribuição delas
// continuam aparecendo (e o aviso dos informes também).
test("processo com votações e sem informes: a tabela e as duas origens (processo e votações)", async () => {
  const { status, html } = await pagina(
    resposta({ informes: [], atribuicao_dos_informes: null }),
  );

  assert.equal(status, 200);
  assert.equal(tabela(html, "Informes"), null);
  assert.ok(html.includes(SEM_INFORME));
  assert.equal(tabela(html, "Votações").linhas.length, 3);
  assert.ok(html.includes("Votações do Senado (sintético)"));
  assert.ok(!html.includes("Informes dos processos do Senado (sintético)"));
  assert.deepEqual(titulosDeOrigem(html), [
    "Origem dos dados: processo",
    "Origem dos dados: votações",
  ]);
});

// A rota da votação só aceita 1 a 9 dígitos (`[1-9][0-9]{0,8}`), e a coleta aceita códigos até
// 2147483647: fora da faixa o link daria 404, então a identificação sai como texto, sem `<a>`.
// O 999999999 é o maior que ainda vira link (controle do limite).
test("processo: votação com código fora da faixa da rota sai sem link, e o maior código da faixa tem link", async () => {
  const { status, html } = await pagina(
    resposta({
      votacoes: [
        votacao({ codigo: 999999999, identificacao: "NO LIMITE" }),
        votacao({ codigo: 1000000000, identificacao: "ACIMA DO LIMITE" }),
        votacao({ codigo: 2147483647, identificacao: "MAIOR INT32" }),
        votacao({ codigo: 0, identificacao: "ZERO" }),
      ],
    }),
  );

  assert.equal(status, 200);
  assert.deepEqual(
    tabela(html, "Votações").linhas.map((linha) => [linha[1], linha[2]]),
    [
      ['<a href="/senado/votacoes/999999999/">NO LIMITE</a>', "999999999"],
      ["ACIMA DO LIMITE", "1000000000"],
      ["MAIOR INT32", "2147483647"],
      ["ZERO", "0"],
    ],
  );
});

test("processo: a identificação da votação com HTML aparece escapada, sem virar marcação", async () => {
  const { status, html } = await pagina(
    resposta({ votacoes: [votacao({ identificacao: "<b>x</b> & <script>v</script>" })] }),
  );

  assert.equal(status, 200);
  assert.deepEqual(tabela(html, "Votações").linhas, [
    [
      "12/11/2026",
      '<a href="/senado/votacoes/7003/">&lt;b&gt;x&lt;/b&gt; &amp; &lt;script&gt;v&lt;/script&gt;</a>',
      "7003",
      "Aprovada",
      "",
    ],
  ]);
  const marcacao = semScripts(html);
  assert.ok(!marcacao.includes("<b>x</b>") && !marcacao.includes("<script>v</script>"));
});

test("processo: identificação, ementa, tipo, ente e colegiado com HTML aparecem escapados", async () => {
  const corpo = resposta({
    processo: processo({
      identificacao: "<b>t</b>",
      ementa: "<script>e</script> e &lt;u&gt;",
      tipo: "<i>tipo</i>",
    }),
    informes: [informe({ ente: "<i>o</i>", colegiado: "<script>c</script>", situacao: "&lt;s&gt;" })],
  });

  const { status, html } = await pagina(corpo);

  assert.equal(status, 200);
  assert.ok(html.includes("&lt;b&gt;t&lt;/b&gt;"));
  assert.ok(html.includes("&lt;script&gt;e&lt;/script&gt; e &amp;lt;u&amp;gt;"));
  assert.ok(html.includes("<dd>&lt;i&gt;tipo&lt;/i&gt;</dd>"));
  assert.deepEqual(tabela(html, "Informes").linhas[0].slice(1), [
    "&lt;i&gt;o&lt;/i&gt;",
    "&lt;script&gt;c&lt;/script&gt;",
    "&amp;lt;s&amp;gt;",
  ]);
  const marcacao = semScripts(html);
  for (const bruto of ["<b>t</b>", "<script>e</script>", "<i>tipo</i>", "<i>o</i>", "<script>c</script>"]) {
    assert.ok(!marcacao.includes(bruto), `HTML bruto na página: ${bruto}`);
  }
});

test("estrutura: um h1, título com a identificação e o descritor, e noindex", async () => {
  const { status, html } = await pagina();

  assert.equal(status, 200, "controle: a 404 do Next também tem h1, título e noindex");
  assert.equal((html.match(/<h1[ >]/g) ?? []).length, 1);
  assert.match(html, /<title>REQ 210\/2026 \| polis: transparência e inteligência cívica<\/title>/);
  assert.match(html, /<meta name="robots" content="noindex/);
});

// --- Atribuições -------------------------------------------------------------------------------

test("atribuição dos informes nula (processo sem informe) não quebra a página", async () => {
  const { status, html } = await pagina(resposta({ informes: [], atribuicao_dos_informes: null }));

  assert.equal(status, 200);
  assert.match(html, /<h1[^>]*>REQ 210\/2026<\/h1>/);
});

// --- 404, erro e formato -----------------------------------------------------------------------

test("processo que a API não conhece é 404", async () => {
  const controle = await pagina();
  assert.equal(controle.status, 200, "controle: a página existe");

  const { status } = await abrir(`/senado/processos/${ID_DO_PROCESSO}/`, {
    status: 404,
    corpo: { erro: "não encontrado" },
  });

  assert.equal(status, 404);
});

for (const id of ["0123", "0", "abc", "1x", "1234567890"]) {
  test(`id inválido (${id}) é 404 sem chamar a API`, async () => {
    const controle = await pagina();
    assert.equal(controle.status, 200, "controle: a página existe");
    api.chamadas.length = 0;

    const { status } = await abrir(`/senado/processos/${id}/`, { status: 200, corpo: resposta() });

    assert.equal(status, 404);
    assert.deepEqual(api.chamadas, []);
  });
}

test("id de 9 dígitos é válido e chega à API", async () => {
  api.chamadas.length = 0;

  const { status } = await pagina(resposta(), 999999999);

  assert.equal(status, 200, "controle: a página existe");
  assert.deepEqual(api.chamadas, ["GET /internal/v1/senado/processos/999999999/"]);
});

test("API com erro dá 500 sem o endereço da API", async () => {
  const { status, html } = await abrir(`/senado/processos/${ID_DO_PROCESSO}/`, {
    status: 500,
    corpo: { erro: "falha" },
  });

  assert.equal(status, 500);
  assert.ok(!html.includes(new URL(api.url).host));
});

test("resposta que não é JSON dá 500", async () => {
  const { status } = await abrir(`/senado/processos/${ID_DO_PROCESSO}/`, {
    status: 200,
    corpo: "isto não é json",
  });

  assert.equal(status, 500);
});

function comProcesso(mudanca) {
  const corpo = resposta();
  mudanca(corpo.processo);
  return corpo;
}

const foraDoFormato = {
  "processo ausente": () => {
    const corpo = resposta();
    delete corpo.processo;
    return corpo;
  },
  "identificação vazia": () => resposta({ processo: processo({ identificacao: "" }) }),
  "codigo em texto": () => resposta({ processo: processo({ codigo: "9127383" }) }),
  "codigo_da_materia ausente": () => comProcesso((p) => delete p.codigo_da_materia),
  "tipo que não é texto": () => resposta({ processo: processo({ tipo: 7 }) }),
  "situação com tipo errado": () => resposta({ processo: processo({ situacao: 7 }) }),
  "ementa vazia em vez de null": () => resposta({ processo: processo({ ementa: "" }) }),
  "ementa ausente (null é 'sem ementa', ausente não)": () => comProcesso((p) => delete p.ementa),
  "data_de_apresentacao nula": () => resposta({ processo: processo({ data_de_apresentacao: null }) }),
  "data_de_apresentacao que não é data": () =>
    resposta({ processo: processo({ data_de_apresentacao: "ontem" }) }),
  "data_da_situacao que não é data": () =>
    resposta({ processo: processo({ data_da_situacao: "02/04/2026" }) }),
  "ultima_atualizacao_na_fonte sem deslocamento": () =>
    resposta({ processo: processo({ ultima_atualizacao_na_fonte: "2026-11-27T09:41:00" }) }),
  "endereco_do_documento vazio em vez de null": () =>
    resposta({ processo: processo({ endereco_do_documento: "" }) }),
  "endereco_do_documento que não é texto": () =>
    resposta({ processo: processo({ endereco_do_documento: 5 }) }),
  "informes ausente": () => {
    const corpo = resposta();
    delete corpo.informes;
    return corpo;
  },
  "informes que não é lista": () => resposta({ informes: { a: 1 } }),
  "informe sem ente": () => {
    const item = informe();
    delete item.ente;
    return resposta({ informes: [item] });
  },
  "ente que não é texto": () => resposta({ informes: [informe({ ente: 7 })] }),
  "colegiado com tipo errado": () => resposta({ informes: [informe({ colegiado: 5 })] }),
  "situação do informe com tipo errado": () => resposta({ informes: [informe({ situacao: 5 })] }),
  "situação do informe vazia em vez de null": () =>
    resposta({ informes: [informe({ situacao: "" })] }),
  "codigo do informe em texto": () => resposta({ informes: [informe({ codigo: "880021" })] }),
  "data_hora sem deslocamento": () =>
    resposta({ informes: [informe({ data_hora: "2026-05-07T16:58:00" })] }),
  "data_hora que não é data": () =>
    resposta({ informes: [informe({ data_hora: "ontem às três" })] }),
  "informes com dados mas sem a atribuição dos informes": () =>
    resposta({ atribuicao_dos_informes: null }),
  "sem informes mas com a atribuição dos informes": () => resposta({ informes: [] }),
  "atribuicao_do_processo ausente": () => {
    const corpo = resposta();
    delete corpo.atribuicao_do_processo;
    return corpo;
  },
  "atribuicao_do_processo nula": () => resposta({ atribuicao_do_processo: null }),
  "atribuicao_dos_informes que não é objeto": () => resposta({ atribuicao_dos_informes: "x" }),
  "codigo_da_materia em texto": () =>
    resposta({ processo: processo({ codigo_da_materia: "7766554" }) }),
  "colegiado vazio em vez de null": () => resposta({ informes: [informe({ colegiado: "" })] }),
  "data_hora no formato certo e valor impossível": () =>
    resposta({ informes: [informe({ data_hora: "2026-13-45T99:99:99-03:00" })] }),
  "votacoes ausente": () => {
    const corpo = resposta();
    delete corpo.votacoes;
    return corpo;
  },
  "votacoes que não é lista": () => resposta({ votacoes: { a: 1 } }),
  "votação sem codigo": () => {
    const item = votacao();
    delete item.codigo;
    return resposta({ votacoes: [item] });
  },
  "codigo da votação em texto": () => resposta({ votacoes: [votacao({ codigo: "7003" })] }),
  "data da votação que não é data": () => resposta({ votacoes: [votacao({ data: "ontem" })] }),
  "data da votação nula": () => resposta({ votacoes: [votacao({ data: null })] }),
  // Data com o formato certo e fora do calendário: o formato sozinho não basta.
  "data da votação com mês 13": () => resposta({ votacoes: [votacao({ data: "2026-13-01" })] }),
  "data da votação com dia 00": () => resposta({ votacoes: [votacao({ data: "2026-11-00" })] }),
  "data da votação com dia 31 em mês de 30": () =>
    resposta({ votacoes: [votacao({ data: "2026-11-31" })] }),
  "data da votação 29 de fevereiro em ano comum": () =>
    resposta({ votacoes: [votacao({ data: "2026-02-29" })] }),
  // O ano separa as checagens: o `date.fromisoformat` da coleta recusa só o ano 0000, e a regra dos
  // séculos faz 1900 e 0100 anos comuns.
  "data da votação com ano 0000": () => resposta({ votacoes: [votacao({ data: "0000-01-01" })] }),
  "data da votação 29 de fevereiro de 1900 (século comum)": () =>
    resposta({ votacoes: [votacao({ data: "1900-02-29" })] }),
  "data da votação 29 de fevereiro do ano 0100 (século comum)": () =>
    resposta({ votacoes: [votacao({ data: "0100-02-29" })] }),
  "data_de_apresentacao com dia 30 de fevereiro": () =>
    resposta({ processo: processo({ data_de_apresentacao: "2026-02-30" }) }),
  "data_da_situacao com mês 00": () =>
    resposta({ processo: processo({ data_da_situacao: "2026-00-10" }) }),
  "identificação da votação vazia": () => resposta({ votacoes: [votacao({ identificacao: "" })] }),
  "identificação da votação que não é texto": () =>
    resposta({ votacoes: [votacao({ identificacao: 7 })] }),
  "resultado da votação que não é texto": () => resposta({ votacoes: [votacao({ resultado: 7 })] }),
  "resultado da votação vazio": () => resposta({ votacoes: [votacao({ resultado: "" })] }),
  "secreta da votação em texto": () => resposta({ votacoes: [votacao({ secreta: "false" })] }),
  "secreta da votação ausente": () => {
    const item = votacao();
    delete item.secreta;
    return resposta({ votacoes: [item] });
  },
  "votações com dados mas sem a atribuição das votações": () =>
    resposta({ atribuicao_das_votacoes: null }),
  "sem votações mas com a atribuição das votações": () => resposta({ votacoes: [] }),
  "atribuicao_das_votacoes ausente": () => {
    const corpo = resposta();
    delete corpo.atribuicao_das_votacoes;
    return corpo;
  },
  "atribuicao_das_votacoes que não é objeto": () => resposta({ atribuicao_das_votacoes: "x" }),
};

// A causa do 500: a mensagem do `ErroDaApi` (`lib/api.js`) vai ao log do Next, que os helpers
// expõem em `front.saida()`. Sem isto, "processo ausente" e parecidos passariam por qualquer erro
// (a página quebraria sozinha ao ler `processo.identificacao`). Só olha o que saiu depois de `desde`.
async function saidaComAMensagem(desde) {
  for (let tentativa = 0; tentativa < 40; tentativa++) {
    const nova = front.saida().slice(desde);
    if (nova.includes(ERRO_DO_FORMATO)) return nova;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  return front.saida().slice(desde);
}

// A coleta grava o que o `date.fromisoformat` aceita (anos 0001 a 9999, `senate_voting_parsing.py`),
// e a API o repassa: o front não pode dar 500 para um ano baixo que o backend guardou. 0004 e 2000
// são bissextos; 0001 é o menor ano que a coleta aceita. (Se a fonte já mandou uma data assim, não
// foi medido: o teste só garante que o front não derruba a página por um dado que o backend guarda.)
test("processo: anos baixos e bissextos que o backend aceita não derrubam a página (0001, 0004-02-29, 2000-02-29)", async () => {
  const { status, html } = await pagina(
    resposta({
      processo: processo({ data_de_apresentacao: "0004-02-29", data_da_situacao: "2000-02-29" }),
      votacoes: [votacao({ data: "0001-01-01" })],
    }),
  );

  assert.equal(status, 200);
  assert.deepEqual(tabela(html, "Votações").linhas.map((linha) => linha[0]), ["01/01/0001"]);
});

// Controle do calendário: o limite que as recusas acima não podem apertar demais. 29 de fevereiro
// de ano bissexto e o último dia de cada tipo de mês são datas reais: cada limite é testado em uma
// das três datas (as recusas acima já cobrem as três).
test("processo: datas válidas no limite do calendário são aceitas (29/02 bissexto, 31/12, 30/04)", async () => {
  const { status, html } = await pagina(
    resposta({
      processo: processo({ data_de_apresentacao: "2028-02-29", data_da_situacao: "2026-12-31" }),
      votacoes: [votacao({ data: "2026-04-30" })],
    }),
  );

  assert.equal(status, 200);
  assert.deepEqual(tabela(html, "Votações").linhas.map((linha) => linha[0]), ["30/04/2026"]);
});

for (const [nome, montar] of Object.entries(foraDoFormato)) {
  test(`resposta fora do formato é recusada inteira: ${nome}`, async () => {
    const controle = await pagina();
    assert.equal(controle.status, 200, "controle: com o formato certo a página existe");
    const desde = front.saida().length;

    const { status, html } = await pagina(montar());

    assert.equal(status, 500);
    assert.ok(!html.includes("REQ 210/2026"));
    assert.ok(!html.includes("Requer a realização de sessão de debates"));
    assert.ok(
      (await saidaComAMensagem(desde)).includes(ERRO_DO_FORMATO),
      "o 500 não veio da recusa do formato (a mensagem do ErroDaApi não está no log do Next)",
    );
  });
}
