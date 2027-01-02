// Lista de proposições da Câmara (`/camara/proposicoes/`, ADR 0040), contra o servidor de produção
// e uma API falsa. Dados sintéticos. O que mais importa: a página diz que a lista é só do que as
// votações coletadas citam (nunca promete o universo das proposições); filtro vazio do formulário
// não vai para a API; filtro fora do padrão mostra aviso e nada é consultado (a API o recusaria
// com 400, e ignorá-lo pareceria um filtro que funcionou); os filtros acompanham a paginação; e
// uma resposta fora do formato derruba a página sem vazar o texto dela.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { iniciarApiFalsa, iniciarNext, niveisDasOrigens, saltosDeTitulo } from "./helpers.mjs";

const CAMINHO_DA_LISTA = "/internal/v1/camara/proposicoes/";
const NOTA_DO_ESCOPO =
  "Só as proposições citadas em votações da Câmara que este site coletou; não é a lista de todas as proposições da Câmara.";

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
    fonte: "Câmara dos Deputados: Dados Abertos",
    conjunto: "Proposições das votações da Câmara (2026)",
    coletado_em: "2026-11-25T18:10:00+00:00",
    url_origem: "https://dados.example.org/arquivos/votacoesProposicoes/csv/votacoesProposicoes-2026.csv",
    licenca: { id: null, url: null },
    ...extra,
  };
}

// O item da lista: sem ementa (ADR 0040). `id_camara` é um número que não aparece em outro lugar.
function item(extra = {}) {
  return {
    id_camara: 2651254,
    titulo: "PL 11/2003",
    tipo: "PL",
    numero: 11,
    ano: 2003,
    ...extra,
  };
}

function lista({ proposicoes = [item()], pagina = 1, total_paginas = 1, atrib } = {}) {
  return {
    proposicoes,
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

const listaOk = (corpo = lista(), caminho = "/camara/proposicoes/") =>
  abrir(caminho, { status: 200, corpo });

// Conta só na marcação: o payload do React (`self.__next_f`) repete o texto no mesmo HTML.
function contar(html, padrao) {
  return (html.match(padrao) ?? []).length;
}

// --- Lista ---------------------------------------------------------------------------------------

test("lista: o título é o link para a proposição, pelo id da Câmara", async () => {
  const { status, html } = await listaOk(
    lista({
      proposicoes: [item(), item({ id_camara: 2651255, titulo: "PEC 5/2024", tipo: "PEC", numero: 5, ano: 2024 })],
    }),
  );

  assert.equal(status, 200);
  assert.match(html, /<a href="\/camara\/proposicoes\/2651254\/"[^>]*>PL 11\/2003<\/a>/);
  assert.match(html, /<a href="\/camara\/proposicoes\/2651255\/"[^>]*>PEC 5\/2024<\/a>/);
  assert.equal(contar(html, /<li>/g), 2, "um item por proposição");
});

test("lista: o h1 e a nota dizem que só entra o que as votações citam", async () => {
  const { html } = await listaOk();

  assert.match(html, /<h1>Proposições da Câmara<\/h1>/);
  assert.ok(html.includes(NOTA_DO_ESCOPO), "a nota do escopo sumiu");
});

test("lista: a nota do escopo aparece também com a lista vazia", async () => {
  const { html } = await listaOk(lista({ proposicoes: [], total_paginas: 0, atrib: null }));

  assert.ok(html.includes(NOTA_DO_ESCOPO));
});

test("lista: título com HTML aparece escapado", async () => {
  const { html } = await listaOk(
    lista({ proposicoes: [item({ titulo: "<script>alert(1)</script>" })] }),
  );

  assert.ok(!html.includes("<script>alert(1)</script>"));
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
});

test("lista: o validador aceita ano nulo da API e a proposição continua na lista", async () => {
  const { status, html } = await listaOk(
    lista({ proposicoes: [item({ ano: null, titulo: "PL 99" })] }),
  );

  assert.equal(status, 200);
  assert.match(html, /<a href="\/camara\/proposicoes\/2651254\/"[^>]*>PL 99<\/a>/);
});

test("lista: o id máximo que o banco guarda (2^31-1) vira link", async () => {
  const { status, html } = await listaOk(lista({ proposicoes: [item({ id_camara: 2 ** 31 - 1 })] }));

  assert.equal(status, 200);
  assert.ok(html.includes('href="/camara/proposicoes/2147483647/"'));
});

test("lista: a nota diz a ordem e que só as tramitações de 2026 foram coletadas", async () => {
  const { html } = await listaOk();

  assert.ok(html.includes("Ordenadas pelo ano e pelo número da proposição, não pela data da votação."));
  assert.ok(
    html.includes("Só as tramitações de 2026 foram coletadas; muitas proposições abrem sem tramitação."),
  );
});

test("filtros: o aviso de filtro inválido descreve o padrão do tipo (letras, dígitos e hífen)", async () => {
  const { html } = await listaOk(lista(), "/camara/proposicoes/?tipo=1PL");

  assert.ok(html.includes("começa por letra; letras, dígitos e hífen, até 10"));
});

test("lista: mostra a origem dos dados", async () => {
  const { html } = await listaOk();

  assert.ok(html.includes("Origem dos dados"));
  assert.ok(html.includes("Proposições das votações da Câmara (2026)"));
});

test("lista: a origem é um título de nível 2, sem salto depois do h1", async () => {
  const { html } = await listaOk();

  assert.deepEqual(niveisDasOrigens(html), [2]);
  assert.deepEqual(saltosDeTitulo(html), []);
});

test("navegação principal tem o link das proposições da Câmara", async () => {
  const { html } = await listaOk();

  assert.match(html, /<nav[^>]*>.*href="\/camara\/proposicoes\/"[^>]*>Proposições da Câmara<\/a>/s);
});

// --- Formulário e filtros ------------------------------------------------------------------------

test("filtros: o formulário é um GET para a própria página, com os três campos rotulados", async () => {
  const { html } = await listaOk();

  // O 1º `<form>` da página é o do botão de tema (no topo, fatia 3): o dos filtros é o `role="search"`.
  const formulario = html.match(/<form[^>]*role="search"[^>]*>/i)?.[0] ?? "";
  assert.ok(formulario.includes('method="get"'), `formulário: ${formulario}`);
  assert.ok(formulario.includes('action="/camara/proposicoes/"'), `formulário: ${formulario}`);
  for (const nome of ["tipo", "ano", "numero"]) {
    assert.match(html, new RegExp(`<input[^>]*name="${nome}"`), `campo ${nome}`);
  }
  assert.match(html, /<label[^>]*>Tipo/);
  assert.match(html, /<label[^>]*>Ano/);
  assert.match(html, /<label[^>]*>Número/);
});

test("filtros: os valores pedidos voltam preenchidos no formulário", async () => {
  const { html } = await listaOk(lista(), "/camara/proposicoes/?tipo=PL&ano=2024&numero=100");

  assert.match(html, /<input[^>]*name="tipo"[^>]*value="PL"/);
  assert.match(html, /<input[^>]*name="ano"[^>]*value="2024"/);
  assert.match(html, /<input[^>]*name="numero"[^>]*value="100"/);
});

test("filtros: vão para a API na ordem tipo, ano, numero e depois a página", async () => {
  await listaOk(lista({ pagina: 2, total_paginas: 3 }), "/camara/proposicoes/?pagina=2&numero=100&tipo=PL&ano=2024");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=PL&ano=2024&numero=100&pagina=2`]);
});

test("filtros: sem filtro, só a página vai para a API", async () => {
  await listaOk();

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?pagina=1`]);
});

test("filtros: campo vazio do formulário não vai para a API", async () => {
  await listaOk(lista(), "/camara/proposicoes/?tipo=&ano=2024&numero=");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?ano=2024&pagina=1`]);
});

test("filtros: espaços nas pontas são tirados antes de validar e de ir à API", async () => {
  const { html } = await listaOk(lista(), "/camara/proposicoes/?tipo=%20PL%20&ano=%202024");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=PL&ano=2024&pagina=1`]);
  assert.match(html, /<input[^>]*name="tipo"[^>]*value="PL"/);
  assert.match(html, /<input[^>]*name="ano"[^>]*value="2024"/);
});

test("filtros: campo só de espaços vale como vazio (sem filtro, sem aviso)", async () => {
  const { html } = await listaOk(lista(), "/camara/proposicoes/?tipo=%20%20&ano=+&numero=%09");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?pagina=1`]);
  assert.ok(!html.includes("Filtro inválido"));
});

test("filtros: espaço não separável (NBSP) nas pontas não é tirado: filtro inválido", async () => {
  const { html } = await listaOk(lista(), "/camara/proposicoes/?tipo=PL%C2%A0");

  assert.match(html, /role="alert"[^>]*>[^<]*Filtro inválido/);
  assert.deepEqual(api.chamadas, []);
});

test("filtros: quebra de linha no fim é tirada (a API a recusaria) e o valor vai sem ela", async () => {
  await listaOk(lista(), "/camara/proposicoes/?tipo=PL%0A&ano=2024%0A&numero=1%0A");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=PL&ano=2024&numero=1&pagina=1`]);
});

test("filtros: sigla com hífen e dígito vai para a API (o conjunto real não foi medido)", async () => {
  await listaOk(lista(), "/camara/proposicoes/?tipo=SBT-A");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=SBT-A&pagina=1`]);
});

test("filtros: número 0 é válido e vai para a API", async () => {
  await listaOk(lista(), "/camara/proposicoes/?numero=0");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?numero=0&pagina=1`]);
});

test("filtros: o tipo em minúsculas segue como foi pedido (a API ignora a caixa)", async () => {
  await listaOk(lista(), "/camara/proposicoes/?tipo=pl");

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?tipo=pl&pagina=1`]);
});

const filtrosInvalidos = {
  "ano com 2 dígitos": "ano=24",
  "ano com 5 dígitos": "ano=20245",
  "ano com letras": "ano=abcd",
  "número com zero à esquerda": "numero=0100",
  "número com 10 dígitos": "numero=1234567890",
  "número com letras": "numero=abc",
  "tipo começando por dígito": "tipo=1PL",
  "tipo com hífen no começo": "tipo=-PL",
  "tipo com quebra de linha no meio": "tipo=P%0AL",
  "ano com quebra de linha no meio": "ano=20%0A24",
  "ano com dígitos arábico-índicos": "ano=%D9%A2%D9%A0%D9%A2%D9%A4",
  "número com quebra de linha no meio": "numero=1%0A2",
  "número com dígito arábico-índico": "numero=%D9%A3",
  "tipo com espaço": "tipo=P%20L",
  "tipo com 11 letras": "tipo=PLPLPLPLPLP",
  "tipo acentuado": "tipo=%C3%89",
};

for (const [nome, consulta] of Object.entries(filtrosInvalidos)) {
  test(`filtros: ${nome} mostra aviso e não consulta a API`, async () => {
    const { status, html } = await listaOk(lista(), `/camara/proposicoes/?${consulta}`);

    assert.equal(status, 200);
    assert.match(html, /role="alert"[^>]*>[^<]*Filtro inválido/);
    assert.deepEqual(api.chamadas, []);
    assert.ok(!html.includes("PL 11/2003"), "a lista não aparece com filtro inválido");
    assert.ok(html.includes(NOTA_DO_ESCOPO));
  });
}

test("filtros: o aviso de filtro inválido tem o link para limpar os filtros", async () => {
  const { html } = await listaOk(lista(), "/camara/proposicoes/?ano=24");

  assert.match(html, /<a href="\/camara\/proposicoes\/"[^>]*>Limpar filtros<\/a>/);
});

// --- Navegação entre páginas ---------------------------------------------------------------------

test("página: primeira de duas tem 'Próxima' com os filtros e sem 'Anterior'", async () => {
  const { html } = await listaOk(
    lista({ pagina: 1, total_paginas: 2 }),
    "/camara/proposicoes/?tipo=PL&ano=2024",
  );

  assert.ok(html.includes('href="/camara/proposicoes/?tipo=PL&amp;ano=2024&amp;pagina=2"'));
  assert.ok(html.includes("Próxima"));
  assert.ok(!html.includes("Anterior"));
});

test("página: última de duas tem 'Anterior' e não tem 'Próxima'", async () => {
  const { html } = await listaOk(
    lista({ pagina: 2, total_paginas: 2 }),
    "/camara/proposicoes/?pagina=2&numero=100",
  );

  assert.ok(html.includes('href="/camara/proposicoes/?numero=100&amp;pagina=1"'));
  assert.ok(html.includes("Anterior"));
  assert.ok(!html.includes("Próxima"));
});

test("página: no meio de três, as duas setas e 'Página 2 de 3'", async () => {
  const { html } = await listaOk(lista({ pagina: 2, total_paginas: 3 }), "/camara/proposicoes/?pagina=2");

  assert.ok(html.includes('href="/camara/proposicoes/?pagina=1"'));
  assert.ok(html.includes('href="/camara/proposicoes/?pagina=3"'));
  assert.ok(html.includes("Página 2 de 3"));
});

test("página: uma só página não tem setas", async () => {
  const { html } = await listaOk();

  assert.ok(html.includes("PL 11/2003"), "premissa: a lista foi desenhada");
  assert.ok(!html.includes("Próxima") && !html.includes("Anterior"));
});

test("página: a de 4 dígitos (a maior) segue para a API; a malformada vira 1", async () => {
  await listaOk(lista({ pagina: 9999 }), "/camara/proposicoes/?pagina=9999");
  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?pagina=9999`]);

  await listaOk(lista(), "/camara/proposicoes/?pagina=0");
  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?pagina=1`]);
});

// --- Vazias --------------------------------------------------------------------------------------

test("vazia: sem nenhuma proposição coletada, aviso e nada de atribuição", async () => {
  const { status, html } = await listaOk(lista({ proposicoes: [], total_paginas: 0, atrib: null }));

  assert.equal(status, 200);
  assert.ok(html.includes("Nenhuma proposição coletada ainda"));
  assert.ok(!html.includes("Origem dos dados"));
});

test("vazia: com filtro e sem resultado, aviso próprio e link para limpar", async () => {
  const { html } = await listaOk(
    lista({ proposicoes: [], total_paginas: 0, atrib: null }),
    "/camara/proposicoes/?tipo=MPV",
  );

  assert.ok(html.includes("Nenhuma proposição com estes filtros"));
  assert.ok(!html.includes("Nenhuma proposição coletada ainda"));
  assert.match(html, /<a href="\/camara\/proposicoes\/"[^>]*>Limpar filtros<\/a>/);
});

test("vazia: além da última página, aviso e link para a primeira, sem setas", async () => {
  const { html } = await listaOk(
    lista({ proposicoes: [], pagina: 9, total_paginas: 2, atrib: null }),
    "/camara/proposicoes/?pagina=9&tipo=PL",
  );

  assert.ok(html.includes("Nenhuma proposição nesta página"));
  assert.ok(html.includes('href="/camara/proposicoes/?tipo=PL"'));
  assert.ok(!html.includes("Próxima") && !html.includes("Anterior"));
});

// --- Erros ---------------------------------------------------------------------------------------

const listasFora = {
  "id que não é número": () => lista({ proposicoes: [item({ id_camara: "2651254" })] }),
  "id zero": () => lista({ proposicoes: [item({ id_camara: 0 })] }),
  "id acima do int32": () => lista({ proposicoes: [item({ id_camara: 2 ** 31 })] }),
  "título vazio": () => lista({ proposicoes: [item({ titulo: "" })] }),
  "título que não é texto": () => lista({ proposicoes: [item({ titulo: 7 })] }),
  "número que não é inteiro": () => lista({ proposicoes: [item({ numero: 1.5 })] }),
  "ano que não é inteiro nem nulo": () => lista({ proposicoes: [item({ ano: "2003" })] }),
  "sem a chave proposicoes": () => ({ pagina: 1, total_paginas: 1, atribuicao: atribuicao() }),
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
  const { status, html } = await abrir("/camara/proposicoes/", { status: 500, corpo: { erro: "x" } });

  assert.equal(status, 500);
  assert.ok(!html.includes(api.url));
});

test("erro: resposta que não é JSON dá 500", async () => {
  const { status } = await abrir("/camara/proposicoes/", { status: 200, corpo: "<html>não é json" });

  assert.equal(status, 500);
});
