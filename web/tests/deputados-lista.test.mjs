// Lista dos deputados em exercício (`/deputados/`, ADR 0044), contra o servidor de produção e uma API
// falsa. Dados sintéticos. O que mais importa: a nota diz o que fica de fora; filtro fora do padrão
// mostra aviso e nada é consultado; o padrão do partido é o mesmo da API (lido de `views.py`); e uma
// resposta fora do formato derruba a página sem vazar o endereço da API.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, test } from "node:test";

import { iniciarApiFalsa, iniciarNext, niveisDasOrigens, saltosDeTitulo } from "./helpers.mjs";

const CAMINHO = "/deputados/";
const NOTA =
  "Só quem consta na lista de deputados em exercício da Câmara que este site coletou. Quem saiu dessa lista não aparece aqui.";
const INVALIDO = "Filtro inválido: a UF é uma das 27 siglas e o partido é a sigla, até 20 caracteres.";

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

function atribuicao() {
  return {
    fonte: "Câmara dos Deputados: Dados Abertos",
    conjunto: "Deputados em exercício",
    coletado_em: "2026-11-25T18:10:00+00:00",
    url_origem: "https://dados.example.org/api/v2/deputados",
    licenca: { id: null, url: null },
  };
}

function item(extra = {}) {
  return {
    legislatura: 57,
    id_camara: 7100001,
    nome: "Deputada Sintética A",
    partido: "PT",
    uf: "SP",
    ...extra,
  };
}

function lista({ deputados = [item()], pagina = 1, total_paginas = 1, atrib } = {}) {
  return { deputados, pagina, total_paginas, atribuicao: atrib === undefined ? atribuicao() : atrib };
}

const VAZIA = { deputados: [], total_paginas: 0, atrib: null };

async function abrir(caminho, resposta = { status: 200, corpo: lista() }) {
  api.chamadas.length = 0;
  api.resposta = () => resposta;
  const retorno = await fetch(`${front.base}${caminho}`);
  return { status: retorno.status, html: await retorno.text() };
}

const com = (corpo, caminho = CAMINHO) => abrir(caminho, { status: 200, corpo });

// Só a marcação: o payload do React (`self.__next_f`) repete o texto no mesmo HTML.
const marcacao = (html) => html.replace(/<script[\s\S]*?<\/script>/g, "").replace(/<!-- -->/g, "");

// --- Lista ---------------------------------------------------------------------------------------

test("lista: nome com link para o perfil, UF e partido; sem partido, só a UF", async () => {
  const { status, html } = await com(
    lista({
      deputados: [
        item(),
        item({ legislatura: 56, id_camara: 7100002, nome: "Deputado Sintético B", partido: null, uf: "RJ" }),
      ],
    }),
  );
  const pagina = marcacao(html);

  assert.equal(status, 200);
  assert.match(pagina, /<a href="\/deputados\/57-7100001\/"[^>]*>Deputada Sintética A<\/a><span class="detalhe">SP · PT<\/span>/);
  assert.match(pagina, /<a href="\/deputados\/56-7100002\/"[^>]*>Deputado Sintético B<\/a><span class="detalhe">RJ<\/span>/);
  assert.equal((pagina.match(/<li>/g) ?? []).length, 2);
});

test("lista: título, nota de escopo, origem dos dados e a dica do partido", async () => {
  const { html } = await abrir(CAMINHO);
  const pagina = marcacao(html);

  assert.match(pagina, /<title>Deputados em exercício \| polis: transparência e inteligência cívica<\/title>/);
  assert.match(pagina, /<h1>Deputados em exercício<\/h1>/);
  assert.ok(pagina.includes(`<p class="nota">${NOTA}</p>`), "nota de escopo");
  assert.ok(pagina.includes("Ex.: PT, UNIÃO (o acento conta)"), "dica do partido");
  assert.ok(pagina.includes('class="origem"'), "origem dos dados");
  assert.deepEqual(api.chamadas, ["GET /internal/v1/deputados/?pagina=1"]);
});

test("lista: a origem é um título de nível 2, sem salto depois do h1", async () => {
  const { html } = await abrir(CAMINHO);

  assert.deepEqual(niveisDasOrigens(html), [2]);
  assert.deepEqual(saltosDeTitulo(html), []);
});

test("menu: 'Deputados' vem logo depois de 'Buscar'", async () => {
  const { html } = await abrir(CAMINHO);

  assert.match(marcacao(html), /<a href="\/busca\/">Buscar<\/a>\s*<a href="\/deputados\/">Deputados<\/a>/);
});

// --- Filtros ---------------------------------------------------------------------------------------

test("filtros: vão à API (UF em maiúscula) e voltam preenchidos no formulário", async () => {
  const { html } = await com(
    lista({ pagina: 2, total_paginas: 3 }),
    `${CAMINHO}?uf=sp&partido=UNI%C3%83O&pagina=2`,
  );
  const pagina = marcacao(html);

  assert.deepEqual(api.chamadas, ["GET /internal/v1/deputados/?uf=SP&partido=UNI%C3%83O&pagina=2"]);
  assert.match(pagina, /<option value="SP" selected="">SP<\/option>/);
  assert.match(pagina, /<input[^>]*name="partido"[^>]*value="UNIÃO"/);
  assert.match(pagina, /<form[^>]*role="search"/);
});

// O padrão do partido é o da API: montado a partir do texto de `views.py`, para que mudar um lado
// sem o outro derrube este teste.
function padraoDaApi() {
  const fonte = readFileSync(new URL("../../apps/legislature/views.py", import.meta.url), "utf8");
  const letra = fonte.match(/^_LETTER = r"(.+)"$/m)?.[1];
  const padrao = fonte.match(/^_PARTY_FILTER = re\.compile\(rf"(.+)"\)$/m)?.[1];
  assert.ok(letra && padrao, "premissa: _LETTER e _PARTY_FILTER em views.py");
  const corpo = padrao.replaceAll("{_LETTER}", letra).replaceAll("{{", "{").replaceAll("}}", "}");
  return new RegExp(`^(?:${corpo})$`, "u");
}

const PARTIDOS = [
  "PT", "pt", "UNIÃO", "MISSÃO", "PC do B", "PC.do-B", "S.PART", "A1", "A".repeat(20),
  "A".repeat(21), "S/Partido", "1PT", "-PT", "PT  B", "P_T", "Pſ", "a×b", "<b>", "PT&uf=RJ",
  // Por escape, para o editor não normalizar: NFD, o sinal Kelvin, ÷, inicial e minúscula acentuadas.
  "UNIA\u0303O", "PT\u212a", "a\u00f7b", "\u00c9T", "uni\u00e3o",
];

test("partido: o front aceita e recusa exatamente o que a API aceita e recusa", async () => {
  const daApi = padraoDaApi();
  const aceitos = PARTIDOS.filter((texto) => daApi.test(texto));
  assert.ok(aceitos.length >= 8 && aceitos.length < PARTIDOS.length, "premissa: há dos dois lados");
  assert.equal(new Set(PARTIDOS).size, PARTIDOS.length, "premissa: não há caso repetido");

  const errados = [];
  for (const partido of PARTIDOS) {
    const { html } = await abrir(`${CAMINHO}?partido=${encodeURIComponent(partido)}`);
    const aceitou = api.chamadas.length === 1;
    const avisou = marcacao(html).includes(INVALIDO);
    if (aceitou !== daApi.test(partido) || avisou === aceitou) {
      errados.push(`${JSON.stringify(partido)}: consultou=${aceitou} avisou=${avisou}`);
    }
  }
  assert.deepEqual(errados, []);
});

test("formulário: GET para a própria lista, com os dois campos rotulados e o botão", async () => {
  const pagina = marcacao((await abrir(CAMINHO)).html);
  const formulario = pagina.match(/<form[^>]*role="search"[\s\S]*?<\/form>/)?.[0] ?? "";

  assert.match(formulario, /<form[^>]*method="get"/);
  assert.match(formulario, /<form[^>]*action="\/deputados\/"/);
  assert.match(formulario, /<label for="uf">UF<\/label><select[^>]*name="uf"/);
  assert.ok(formulario.includes('<option value="" selected="">Todas as UFs</option>'), formulario);
  assert.match(formulario, /<label for="partido">Partido \(sigla\)<\/label><input[^>]*name="partido"/);
  assert.match(formulario, /<button type="submit">Filtrar<\/button>/);
});

test("UF fora das 27 mostra o aviso e não consulta a API", async () => {
  const errados = [];
  // `ſp` (s longo) vira `SP` no `toUpperCase()`: o teste de ASCII vem antes.
  for (const uf of ["XX", "S", "SPP", "S1", "ZZ", "%C5%BFp"]) {
    const { status, html } = await abrir(`${CAMINHO}?uf=${uf}`);
    const pagina = marcacao(html);
    if (status !== 200 || api.chamadas.length !== 0 || !pagina.includes(INVALIDO)) errados.push(uf);
    if (!/role="alert"[\s\S]*?<a href="\/deputados\/">Limpar filtros<\/a>/.test(pagina)) errados.push(`${uf}: sem limpar`);
  }
  assert.deepEqual(errados, []);
});

test("campos vazios do formulário não vão à API", async () => {
  await abrir(`${CAMINHO}?uf=&partido=%20`);

  assert.deepEqual(api.chamadas, ["GET /internal/v1/deputados/?pagina=1"]);
});

// --- Vazios e páginas ------------------------------------------------------------------------------

test("vazio com filtro, sem filtro e além da última página: cada um diz o seu", async () => {
  const comFiltro = marcacao((await com(lista(VAZIA), `${CAMINHO}?uf=AC`)).html);
  assert.ok(comFiltro.includes("Nenhum deputado com estes filtros."));
  assert.ok(comFiltro.includes('<a href="/deputados/">Limpar filtros</a>'));

  const soPartido = marcacao((await com(lista(VAZIA), `${CAMINHO}?partido=uniao`)).html);
  assert.ok(soPartido.includes("Nenhum deputado com estes filtros."));

  const semFiltro = marcacao((await com(lista(VAZIA))).html);
  assert.ok(semFiltro.includes("Nenhum deputado coletado ainda."));
  assert.ok(!semFiltro.includes("com estes filtros"));

  const alem = marcacao(
    (await com(lista({ deputados: [], pagina: 9, total_paginas: 2, atrib: null }), `${CAMINHO}?uf=AC&pagina=9`)).html,
  );
  assert.ok(alem.includes("Nenhum deputado nesta página."));
  assert.ok(alem.includes('<a href="/deputados/?uf=AC">Voltar para a primeira página</a>'));
});

test("páginas: anterior e próxima levam os filtros; nas pontas, só uma", async () => {
  const em = async (pagina) =>
    marcacao(
      (await com(lista({ pagina, total_paginas: 3 }), `${CAMINHO}?uf=SP&partido=UNI%C3%83O&pagina=${pagina}`)).html,
    );
  const link = (pagina, texto) =>
    `<a href="/deputados/?uf=SP&amp;partido=UNI%C3%83O&amp;pagina=${pagina}">${texto}</a>`;

  const primeira = await em(1);
  assert.ok(primeira.includes(link(2, "Próxima")) && !primeira.includes("Anterior</a>"));
  const meio = await em(2);
  assert.ok(meio.includes(link(1, "Anterior")) && meio.includes(link(3, "Próxima")));
  assert.ok(meio.includes("Página 2 de 3"));
  const ultima = await em(3);
  assert.ok(ultima.includes(link(2, "Anterior")) && !ultima.includes("Próxima</a>"));
});

// --- Resposta fora do formato ----------------------------------------------------------------------

test("resposta fora do formato ou erro da API dá 500, sem o endereço da API", async () => {
  const casos = {
    "id zero": { status: 200, corpo: lista({ deputados: [item({ id_camara: 0 })] }) },
    "id texto": { status: 200, corpo: lista({ deputados: [item({ id_camara: "1/../x" })] }) },
    "legislatura longa": { status: 200, corpo: lista({ deputados: [item({ legislatura: 1234567890 })] }) },
    "sem nome": { status: 200, corpo: lista({ deputados: [item({ nome: null })] }) },
    "partido número": { status: 200, corpo: lista({ deputados: [item({ partido: 13 })] }) },
    "uf nula": { status: 200, corpo: lista({ deputados: [item({ uf: null })] }) },
    "página texto": { status: 200, corpo: lista({ pagina: "1" }) },
    "sem total de páginas": { status: 200, corpo: { deputados: [item()], pagina: 1, atribuicao: null } },
    "sem lista": { status: 200, corpo: { pagina: 1, total_paginas: 1, atribuicao: null } },
    "atribuição torta": { status: 200, corpo: lista({ atrib: {} }) },
    "erro 500": { status: 500, corpo: { erro: "x" } },
    "não é JSON": { status: 200, corpo: "<html>não é json" },
  };
  const errados = [];
  for (const [nome, resposta] of Object.entries(casos)) {
    const { status, html } = await abrir(CAMINHO, resposta);
    if (status !== 500 || html.includes(api.url)) errados.push(`${nome}: ${status}`);
  }
  assert.deepEqual(errados, []);
});
