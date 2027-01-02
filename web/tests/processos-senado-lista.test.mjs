// Lista de processos do Senado (`/senado/processos/`, ADR 0041), contra o servidor de produção e
// uma API falsa. Dados sintéticos. O que mais importa: a página diz que a lista é só do que as
// votações coletadas citam (nunca promete o universo dos processos); filtro vazio do formulário
// não vai para a API; filtro fora do padrão mostra aviso e nada é consultado (a API o recusaria
// com 400, e ignorá-lo pareceria um filtro que funcionou); os filtros acompanham a paginação; e
// uma resposta fora do formato derruba a página sem vazar o texto dela.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { iniciarApiFalsa, iniciarNext, niveisDasOrigens, saltosDeTitulo } from "./helpers.mjs";

const CAMINHO_DA_LISTA = "/internal/v1/senado/processos/";
const NOTA_DO_ESCOPO =
  "Só os processos citados em votações do Senado que este site coletou; não é a lista de todos os processos do Senado.";
const NOTA_DA_ORDEM = "Ordenados pela data de apresentação, não pela data da votação.";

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

function atribuicao(extra = {}) {
  return {
    fonte: "Senado Federal: Dados Abertos Legislativos",
    conjunto: "Processos do Senado citados pelas votações",
    coletado_em: "2026-11-28T09:00:00+00:00",
    url_origem: "https://dados.example.org/dadosabertos/processo?idProcesso=1",
    licenca: { id: null, url: null },
    ...extra,
  };
}

// O item da lista: sem ementa (ADR 0038, decisão 2). `codigo` é um número que não aparece em
// outro lugar da página.
function item(extra = {}) {
  return {
    codigo: 9127383,
    identificacao: "PEC 1/2026",
    tipo: "Proposta de Emenda à Constituição",
    data_de_apresentacao: "2026-03-01",
    ...extra,
  };
}

function lista({ processos = [item()], pagina = 1, total_paginas = 1, atrib } = {}) {
  return {
    processos,
    pagina,
    total_paginas,
    atribuicao: atrib === undefined ? atribuicao() : atrib,
  };
}

async function abrir(caminho, resposta) {
  api.chamadas.length = 0;
  api.resposta = () => resposta;
  const retorno = await fetch(`${front.base}${caminho}`);
  return { status: retorno.status, html: await retorno.text() };
}

const listaOk = (corpo = lista(), caminho = "/senado/processos/") =>
  abrir(caminho, { status: 200, corpo });

// Conta só na marcação: o payload do React (`self.__next_f`) repete o texto no mesmo HTML.
function contar(html, padrao) {
  return (html.match(padrao) ?? []).length;
}

// --- Lista ---------------------------------------------------------------------------------------

test("lista: a identificação é o link para o processo, pelo código", async () => {
  const { status, html } = await listaOk(
    lista({
      processos: [item(), item({ codigo: 9127384, identificacao: "PL 5/2024", tipo: "Projeto de Lei" })],
    }),
  );

  assert.equal(status, 200);
  assert.match(html, /<a href="\/senado\/processos\/9127383\/"[^>]*>PEC 1\/2026<\/a>/);
  assert.match(html, /<a href="\/senado\/processos\/9127384\/"[^>]*>PL 5\/2024<\/a>/);
  assert.equal(contar(html, /<li>/g), 2, "um item por processo");
});

test("lista: cada item mostra o tipo do documento por extenso e a data de apresentação", async () => {
  const { html } = await listaOk(
    lista({
      processos: [
        item(),
        item({ codigo: 9127384, identificacao: "PL 5/2024", tipo: "Projeto de Lei", data_de_apresentacao: "2024-11-30" }),
      ],
    }),
  );

  assert.ok(html.includes("Proposta de Emenda à Constituição · apresentado em 01/03/2026"));
  assert.ok(html.includes("Projeto de Lei · apresentado em 30/11/2024"));
});

test("lista: o menor código (1) vira link", async () => {
  const { html } = await listaOk(lista({ processos: [item({ codigo: 1 })] }));

  assert.ok(html.includes('href="/senado/processos/1/"'));
});

test("lista: o h1 e a nota dizem que só entra o que as votações citam", async () => {
  const { html } = await listaOk();

  assert.match(html, /<h1>Processos do Senado<\/h1>/);
  assert.ok(html.includes(NOTA_DO_ESCOPO), "a nota do escopo sumiu");
});

test("lista: a nota do escopo aparece também com a lista vazia", async () => {
  const { html } = await listaOk(lista({ processos: [], total_paginas: 0, atrib: null }));

  assert.ok(html.includes(NOTA_DO_ESCOPO));
});

test("lista: a nota diz a ordem (pela apresentação, não pela votação)", async () => {
  const { html } = await listaOk();

  assert.ok(html.includes(NOTA_DA_ORDEM));
});

test("lista: identificação com HTML aparece escapada", async () => {
  const { html } = await listaOk(
    lista({ processos: [item({ identificacao: "<script>alert(1)</script>" })] }),
  );

  assert.ok(!html.includes("<script>alert(1)</script>"));
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
});

test("lista: o código máximo da rota (9 dígitos) vira link", async () => {
  const { status, html } = await listaOk(lista({ processos: [item({ codigo: 999999999 })] }));

  assert.equal(status, 200);
  assert.ok(html.includes('href="/senado/processos/999999999/"'));
});

test("lista: mostra a origem dos dados", async () => {
  const { html } = await listaOk();

  assert.ok(html.includes("Origem dos dados"));
  assert.ok(html.includes("Processos do Senado citados pelas votações"));
});

test("lista: a origem é um título de nível 2, sem salto depois do h1", async () => {
  const { html } = await listaOk();

  assert.deepEqual(niveisDasOrigens(html), [2]);
  assert.deepEqual(saltosDeTitulo(html), []);
});

test("navegação principal tem o link dos processos do Senado", async () => {
  const { html } = await listaOk();

  assert.match(html, /<nav[^>]*>.*href="\/senado\/processos\/"[^>]*>Processos do Senado<\/a>/s);
});

// --- Formulário e filtros ------------------------------------------------------------------------

test("filtros: o formulário é um GET para a própria página, com os dois campos rotulados", async () => {
  const { html } = await listaOk();

  // O 1º `<form>` da página é o do botão de tema (no topo, fatia 3): o dos filtros é o `role="search"`.
  const formulario = html.match(/<form[^>]*role="search"[^>]*>/i)?.[0] ?? "";
  assert.ok(formulario.includes('method="get"'), `formulário: ${formulario}`);
  assert.ok(formulario.includes('action="/senado/processos/"'), `formulário: ${formulario}`);
  for (const nome of ["tipo", "ano"]) {
    assert.match(html, new RegExp(`<input[^>]*name="${nome}"`), `campo ${nome}`);
  }
  assert.match(html, /<label[^>]*>Tipo/);
  assert.match(html, /<label[^>]*>Ano de apresentação/);
  assert.ok(!/<input[^>]*name="numero"/.test(html), "não há filtro por número (ADR 0041)");
});

test("filtros: os valores pedidos voltam preenchidos no formulário", async () => {
  const { html } = await listaOk(lista(), "/senado/processos/?tipo=PEC&ano=2024");

  assert.match(html, /<input[^>]*name="tipo"[^>]*value="PEC"/);
  assert.match(html, /<input[^>]*name="ano"[^>]*value="2024"/);
});

test("filtros: vão para a API na ordem tipo, ano e depois a página", async () => {
  await listaOk(lista({ pagina: 2, total_paginas: 3 }), "/senado/processos/?pagina=2&ano=2024&tipo=PEC");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=PEC&ano=2024&pagina=2`]);
});

test("filtros: sem filtro, só a página vai para a API", async () => {
  await listaOk();

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?pagina=1`]);
});

test("filtros: campo vazio do formulário não vai para a API", async () => {
  await listaOk(lista(), "/senado/processos/?tipo=&ano=2024");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?ano=2024&pagina=1`]);
});

test("filtros: o parâmetro numero não existe e não vai para a API", async () => {
  await listaOk(lista(), "/senado/processos/?numero=100&tipo=PL");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=PL&pagina=1`]);
});

test("filtros: espaços nas pontas são tirados antes de validar e de ir à API", async () => {
  const { html } = await listaOk(lista(), "/senado/processos/?tipo=%20PEC%20&ano=%202024");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=PEC&ano=2024&pagina=1`]);
  assert.match(html, /<input[^>]*name="tipo"[^>]*value="PEC"/);
  assert.match(html, /<input[^>]*name="ano"[^>]*value="2024"/);
});

test("filtros: campo só de espaços vale como vazio (sem filtro, sem aviso)", async () => {
  const { html } = await listaOk(lista(), "/senado/processos/?tipo=%20%20&ano=+");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?pagina=1`]);
  assert.ok(!html.includes("Filtro inválido"));
});

test("filtros: espaço não separável (NBSP) nas pontas não é tirado: filtro inválido", async () => {
  const { html } = await listaOk(lista(), "/senado/processos/?tipo=PL%C2%A0");

  assert.match(html, /role="alert"[^>]*>[^<]*Filtro inválido/);
  assert.deepEqual(api.chamadas, []);
});

test("filtros: quebra de linha no fim é tirada (a API a recusaria) e o valor vai sem ela", async () => {
  await listaOk(lista(), "/senado/processos/?tipo=PL%0A&ano=2024%0A");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=PL&ano=2024&pagina=1`]);
});

test("filtros: sigla com hífen e dígito vai para a API (o padrão aceita mais que as 27 medidas)", async () => {
  await listaOk(lista(), "/senado/processos/?tipo=SBT-A");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=SBT-A&pagina=1`]);
});

test("filtros: sigla com ponto (R.S, R.C) vai para a API", async () => {
  await listaOk(lista(), "/senado/processos/?tipo=R.S");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=R.S&pagina=1`]);
});

test("filtros: o tipo em minúsculas segue como foi pedido (a API ignora a caixa)", async () => {
  await listaOk(lista(), "/senado/processos/?tipo=pec");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=pec&pagina=1`]);
});

const filtrosInvalidos = {
  "ano com 2 dígitos": "ano=24",
  "ano com 5 dígitos": "ano=20245",
  "ano com letras": "ano=abcd",
  "ano com quebra de linha no meio": "ano=20%0A24",
  "ano com dígitos arábico-índicos": "ano=%D9%A2%D9%A0%D9%A2%D9%A4",
  "tipo começando por dígito": "tipo=1PL",
  "tipo com hífen no começo": "tipo=-PL",
  "tipo com quebra de linha no meio": "tipo=P%0AL",
  "tipo com espaço": "tipo=P%20L",
  "tipo com 11 letras": "tipo=PLPLPLPLPLP",
  "tipo acentuado": "tipo=%C3%89",
  "tipo com curinga": "tipo=P_L",
  "tipo começando por ponto": "tipo=.PL",
  "ano 0000 (a data não existe)": "ano=0000",
};

for (const [nome, consulta] of Object.entries(filtrosInvalidos)) {
  test(`filtros: ${nome} mostra aviso e não consulta a API`, async () => {
    const { status, html } = await listaOk(lista(), `/senado/processos/?${consulta}`);

    assert.equal(status, 200);
    assert.match(html, /role="alert"[^>]*>[^<]*Filtro inválido/);
    assert.deepEqual(api.chamadas, []);
    assert.ok(!html.includes("PEC 1/2026"), "a lista não aparece com filtro inválido");
    assert.ok(html.includes(NOTA_DO_ESCOPO));
  });
}

test("filtros: o aviso de filtro inválido descreve o padrão do tipo e do ano", async () => {
  const { html } = await listaOk(lista(), "/senado/processos/?tipo=1PL");

  assert.ok(html.includes("começa por letra; letras, dígitos, ponto e hífen, até 10"));
  assert.ok(html.includes("o ano de apresentação tem 4 dígitos, de 0001 a 9999"));
});

test("filtros: o aviso de filtro inválido tem o link para limpar os filtros", async () => {
  const { html } = await listaOk(lista(), "/senado/processos/?ano=24");

  assert.match(html, /<a href="\/senado\/processos\/"[^>]*>Limpar filtros<\/a>/);
});

// --- Navegação entre páginas ---------------------------------------------------------------------

test("página: primeira de duas tem 'Próxima' com os filtros e sem 'Anterior'", async () => {
  const { html } = await listaOk(
    lista({ pagina: 1, total_paginas: 2 }),
    "/senado/processos/?tipo=PEC&ano=2024",
  );

  assert.ok(html.includes('href="/senado/processos/?tipo=PEC&amp;ano=2024&amp;pagina=2"'));
  assert.ok(html.includes("Próxima"));
  assert.ok(!html.includes("Anterior"));
});

test("página: última de duas tem 'Anterior' e não tem 'Próxima'", async () => {
  const { html } = await listaOk(
    lista({ pagina: 2, total_paginas: 2 }),
    "/senado/processos/?pagina=2&ano=2024",
  );

  assert.ok(html.includes('href="/senado/processos/?ano=2024&amp;pagina=1"'));
  assert.ok(html.includes("Anterior"));
  assert.ok(!html.includes("Próxima"));
});

test("página: no meio de três, as duas setas e 'Página 2 de 3'", async () => {
  const { html } = await listaOk(lista({ pagina: 2, total_paginas: 3 }), "/senado/processos/?pagina=2");

  assert.ok(html.includes('href="/senado/processos/?pagina=1"'));
  assert.ok(html.includes('href="/senado/processos/?pagina=3"'));
  assert.ok(html.includes("Página 2 de 3"));
});

test("página: uma só página não tem setas", async () => {
  const { html } = await listaOk();

  assert.ok(html.includes("PEC 1/2026"), "premissa: a lista foi desenhada");
  assert.ok(!html.includes("Próxima") && !html.includes("Anterior"));
});

test("página: a de 4 dígitos (a maior) segue para a API; a malformada vira 1", async () => {
  await listaOk(lista({ pagina: 9999 }), "/senado/processos/?pagina=9999");
  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?pagina=9999`]);

  await listaOk(lista(), "/senado/processos/?pagina=0");
  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?pagina=1`]);
});

// --- Vazias --------------------------------------------------------------------------------------

test("vazia: sem nenhum processo coletado, aviso e nada de atribuição", async () => {
  const { status, html } = await listaOk(lista({ processos: [], total_paginas: 0, atrib: null }));

  assert.equal(status, 200);
  assert.ok(html.includes("Nenhum processo coletado ainda"));
  assert.ok(!html.includes("Origem dos dados"));
});

test("vazia: com filtro e sem resultado, aviso próprio e link para limpar", async () => {
  const { html } = await listaOk(
    lista({ processos: [], total_paginas: 0, atrib: null }),
    "/senado/processos/?tipo=MPV",
  );

  assert.ok(html.includes("Nenhum processo com estes filtros"));
  assert.ok(!html.includes("Nenhum processo coletado ainda"));
  assert.match(html, /<a href="\/senado\/processos\/"[^>]*>Limpar filtros<\/a>/);
});

test("vazia: além da última página, aviso e link para a primeira, sem setas", async () => {
  const { html } = await listaOk(
    lista({ processos: [], pagina: 9, total_paginas: 2, atrib: null }),
    "/senado/processos/?pagina=9&tipo=PEC",
  );

  assert.ok(html.includes("Nenhum processo nesta página"));
  assert.ok(html.includes('href="/senado/processos/?tipo=PEC"'));
  assert.ok(!html.includes("Próxima") && !html.includes("Anterior"));
});

// --- Erros ---------------------------------------------------------------------------------------

const listasFora = {
  "código que não é número": () => lista({ processos: [item({ codigo: "9127383" })] }),
  "código zero": () => lista({ processos: [item({ codigo: 0 })] }),
  "código negativo": () => lista({ processos: [item({ codigo: -1 })] }),
  "código fracionário": () => lista({ processos: [item({ codigo: 1.5 })] }),
  "código com 10 dígitos": () => lista({ processos: [item({ codigo: 1000000000 })] }),
  "identificação vazia": () => lista({ processos: [item({ identificacao: "" })] }),
  "identificação que não é texto": () => lista({ processos: [item({ identificacao: 7 })] }),
  "tipo que não é texto": () => lista({ processos: [item({ tipo: 7 })] }),
  "tipo vazio": () => lista({ processos: [item({ tipo: "" })] }),
  "data fora do formato": () => lista({ processos: [item({ data_de_apresentacao: "01/03/2026" })] }),
  "data que não existe": () => lista({ processos: [item({ data_de_apresentacao: "2026-02-30" })] }),
  "data no ano 0000": () => lista({ processos: [item({ data_de_apresentacao: "0000-01-01" })] }),
  "sem a chave atribuicao": () => ({ processos: [item()], pagina: 1, total_paginas: 1 }),
  "total de páginas que não é inteiro": () => lista({ total_paginas: "1" }),
  "sem a chave processos": () => ({ pagina: 1, total_paginas: 1, atribuicao: atribuicao() }),
  "página que não é inteira": () => lista({ pagina: "1" }),
  "atribuição sem fonte": () => lista({ atrib: { conjunto: "x" } }),
};

for (const [nome, corpo] of Object.entries(listasFora)) {
  test(`erro: lista com ${nome} dá 500 sem vazar o texto da resposta`, async () => {
    const { status, html } = await listaOk(corpo());

    assert.equal(status, 500);
    assert.ok(!html.includes(api.url), "o endereço da API vazou");
  });
}

test("erro: API com 500 dá 500 sem o endereço da API", async () => {
  const { status, html } = await abrir("/senado/processos/", { status: 500, corpo: { erro: "x" } });

  assert.equal(status, 500);
  assert.ok(!html.includes(api.url));
});

test("erro: resposta que não é JSON dá 500", async () => {
  const { status } = await abrir("/senado/processos/", { status: 200, corpo: "<html>não é json" });

  assert.equal(status, 500);
});
