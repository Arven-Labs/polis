// Lista dos senadores em exercício (`/senado/senadores/`, ADR 0045), contra o servidor de produção e
// uma API falsa. Dados sintéticos. O que mais importa: a nota diz o que fica de fora; "Sem partido"
// vale como o `S/Partido` da fonte, na ida (filtro) e na volta (tela); o padrão do partido é o mesmo
// da API (lido de `views.py`); e uma resposta fora do formato derruba a página sem vazar o endereço.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, test } from "node:test";

import { iniciarApiFalsa, iniciarNext, niveisDasOrigens, saltosDeTitulo } from "./helpers.mjs";

const CAMINHO = "/senado/senadores/";
const NOTA =
  "Só quem consta na lista de senadores em exercício do Senado que este site coletou. Quem saiu dessa lista não aparece aqui.";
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
    fonte: "Senado Federal: Dados Abertos",
    conjunto: "Senadores em exercício",
    coletado_em: "2026-11-25T18:10:00+00:00",
    url_origem: "https://dados.example.org/dadosabertos/senador/lista/atual",
    licenca: { id: null, url: null },
  };
}

function item(extra = {}) {
  return { id_senado: 9100001, nome: "Senadora Sintética A", partido: "PT", uf: "SP", ...extra };
}

function lista({ senadores = [item()], pagina = 1, total_paginas = 1, atrib } = {}) {
  return { senadores, pagina, total_paginas, atribuicao: atrib === undefined ? atribuicao() : atrib };
}

const VAZIA = { senadores: [], total_paginas: 0, atrib: null };

async function abrir(caminho, resposta = { status: 200, corpo: lista() }) {
  api.chamadas.length = 0;
  api.resposta = () => resposta;
  const retorno = await fetch(`${front.base}${caminho}`);
  return { status: retorno.status, html: await retorno.text() };
}

const com = (corpo, caminho = CAMINHO) => abrir(caminho, { status: 200, corpo });

// Só a marcação: o payload do React (`self.__next_f`) repete o texto no mesmo HTML.
const marcacao = (html) => html.replace(/<script[\s\S]*?<\/script>/g, "").replace(/<!-- -->/g, "");

const campoPartido = (pagina) => pagina.match(/<input[^>]*name="partido"[^>]*>/)?.[0] ?? "";

// --- Lista ---------------------------------------------------------------------------------------

test("lista de senadores: nome com link para o perfil, UF e partido; S/Partido vira 'Sem partido'", async () => {
  const { status, html } = await com(
    lista({
      senadores: [
        item(),
        item({ id_senado: 9100002, nome: "Senador Sintético B", partido: null, uf: "RJ" }),
        item({ id_senado: 9100003, nome: "Senador Sintético C", partido: "S/Partido", uf: "MG" }),
      ],
    }),
  );
  const pagina = marcacao(html);
  const linha = (id, nome, detalhe) =>
    new RegExp(`<a href="/senado/senadores/${id}/"[^>]*>${nome}</a><span class="detalhe">${detalhe}</span>`);

  assert.equal(status, 200);
  assert.match(pagina, linha(9100001, "Senadora Sintética A", "SP · PT"));
  assert.match(pagina, linha(9100002, "Senador Sintético B", "RJ"));
  assert.match(pagina, linha(9100003, "Senador Sintético C", "MG · Sem partido"));
  assert.equal((pagina.match(/<li>/g) ?? []).length, 3);
});

test("lista de senadores: título, nota de escopo, origem dos dados e a dica do partido", async () => {
  const { html } = await abrir(CAMINHO);
  const pagina = marcacao(html);

  assert.match(pagina, /<title>Senadores em exercício \| polis: transparência e inteligência cívica<\/title>/);
  assert.match(pagina, /<h1>Senadores em exercício<\/h1>/);
  assert.ok(pagina.includes(`<p class="nota">${NOTA}</p>`), "nota de escopo");
  assert.ok(pagina.includes("Ex.: PT, UNIÃO (o acento conta)"), "dica do partido");
  assert.ok(pagina.includes('class="origem"'), "origem dos dados");
  assert.deepEqual(api.chamadas, ["GET /internal/v1/senadores/?pagina=1"]);
});

test("lista de senadores: a origem é um título de nível 2, sem salto depois do h1", async () => {
  const { html } = await abrir(CAMINHO);

  assert.deepEqual(niveisDasOrigens(html), [2]);
  assert.deepEqual(saltosDeTitulo(html), []);
});

test("menu: 'Senadores' vem logo depois de 'Deputados'", async () => {
  const { html } = await abrir(CAMINHO);

  assert.match(
    marcacao(html),
    /<a href="\/deputados\/">Deputados<\/a>\s*<a href="\/senado\/senadores\/">Senadores<\/a>/,
  );
});

// --- Filtros ---------------------------------------------------------------------------------------

test("formulário de senadores: GET para a própria lista, com os dois campos rotulados e o botão", async () => {
  const pagina = marcacao((await abrir(CAMINHO)).html);
  const formulario = pagina.match(/<form[^>]*role="search"[\s\S]*?<\/form>/)?.[0] ?? "";

  assert.match(formulario, /<form[^>]*method="get"/);
  assert.match(formulario, /<form[^>]*action="\/senado\/senadores\/"/);
  assert.match(formulario, /<label for="uf">UF<\/label><select[^>]*name="uf"/);
  assert.ok(formulario.includes('<option value="" selected="">Todas as UFs</option>'), formulario);
  assert.match(formulario, /<label for="partido">Partido \(sigla\)<\/label><input[^>]*name="partido"/);
  assert.match(formulario, /<button type="submit">Filtrar<\/button>/);
});

test("filtros de senadores: vão à API (UF em maiúscula) e voltam preenchidos", async () => {
  const { html } = await com(lista(), `${CAMINHO}?uf=sp&partido=S%2FPartido`);
  const pagina = marcacao(html);

  assert.deepEqual(api.chamadas, ["GET /internal/v1/senadores/?uf=SP&partido=S%2FPartido&pagina=1"]);
  assert.match(pagina, /<option value="SP" selected="">SP<\/option>/);
  assert.match(campoPartido(pagina), /value="S\/Partido"/);
});

test("'Sem partido' digitado vai à API como S/Partido e continua no campo", async () => {
  const errados = [];
  for (const [digitado, noCampo] of [
    ["Sem partido", "Sem partido"],
    ["SEM PARTIDO", "SEM PARTIDO"],
    ["  sem partido ", "sem partido"],
  ]) {
    const { html } = await abrir(`${CAMINHO}?partido=${encodeURIComponent(digitado)}`);
    const chamadas = api.chamadas.join();
    if (chamadas !== "GET /internal/v1/senadores/?partido=S%2FPartido&pagina=1") {
      errados.push(`${digitado}: ${chamadas}`);
    }
    if (!campoPartido(marcacao(html)).includes(`value="${noCampo}"`)) errados.push(`${digitado}: campo`);
  }
  // Só o texto exato é traduzido.
  await abrir(`${CAMINHO}?partido=Sem%20partidos`);
  assert.deepEqual(api.chamadas, ["GET /internal/v1/senadores/?partido=Sem+partidos&pagina=1"]);
  assert.deepEqual(errados, []);
});

// O padrão do partido é o da API: montado a partir do texto de `views.py`, para que mudar um lado
// sem o outro derrube este teste.
function padraoDaApi() {
  const fonte = readFileSync(new URL("../../apps/legislature/views.py", import.meta.url), "utf8");
  const letra = fonte.match(/^_LETTER = r"(.+)"$/m)?.[1];
  const trecho = fonte.match(/^_SENATE_SEGMENT = rf"(.+)"$/m)?.[1];
  const padrao = fonte.match(/^_SENATE_PARTY_FILTER = re\.compile\(rf"(.+)"\)$/m)?.[1];
  assert.ok(letra && trecho && padrao, "premissa: os três padrões em views.py");
  const corpo = padrao
    .replaceAll("{_SENATE_SEGMENT}", () => trecho)
    .replaceAll("{_LETTER}", () => letra)
    .replaceAll("{{", "{")
    .replaceAll("}}", "}")
    .replace("\\Z", () => "$");
  return new RegExp(`^(?:${corpo})$`, "u");
}

const PARTIDOS = [
  "PT", "pt", "UNIÃO", "PC do B", "PC.do-B", "S.PART", "A1", "A".repeat(20), "A".repeat(21),
  "S/Partido", `${"A".repeat(9)}/${"B".repeat(10)}`, `${"A".repeat(10)}/${"B".repeat(10)}`, "PT/\u00c9",
  "S/1", "S/.", "S//Partido", "S/", "/Partido", "S /Partido", "S/ Partido", "A/B/C",
  "1PT", "PT  B", "P_T", "<b>", "PT&uf=RJ",
  // O trecho depois da barra, cláusula por cláusula.
  "S/-A", "S/A  B", "PC/do B", "S/A1", "S/A-B.C", "a\u00d7b",
  // Por escape, para o editor não normalizar: NFD, o sinal Kelvin, ÷ e inicial acentuada.
  "UNIA\u0303O", "PT\u212a", "a\u00f7b", "\u00c9T",
];

test("partido do Senado: o front aceita e recusa exatamente o que a API aceita e recusa", async () => {
  const daApi = padraoDaApi();
  const aceitos = PARTIDOS.filter((texto) => daApi.test(texto));
  assert.ok(aceitos.length >= 10 && aceitos.length < PARTIDOS.length, "premissa: há dos dois lados");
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

test("senadores: UF fora das 27 mostra o aviso e não consulta a API", async () => {
  const errados = [];
  for (const uf of ["XX", "S", "SPP", "S1", "%C5%BFp"]) {
    const { status, html } = await abrir(`${CAMINHO}?uf=${uf}`);
    const pagina = marcacao(html);
    if (status !== 200 || api.chamadas.length !== 0 || !pagina.includes(INVALIDO)) errados.push(uf);
    if (!/role="alert"[\s\S]*?<a href="\/senado\/senadores\/">Limpar filtros<\/a>/.test(pagina)) {
      errados.push(`${uf}: sem limpar`);
    }
  }
  assert.deepEqual(errados, []);
});

test("senadores: campos vazios do formulário não vão à API", async () => {
  await abrir(`${CAMINHO}?uf=&partido=%20`);

  assert.deepEqual(api.chamadas, ["GET /internal/v1/senadores/?pagina=1"]);
});

// --- Vazios e páginas ------------------------------------------------------------------------------

test("senadores: vazio com filtro, sem filtro e além da última página, cada um diz o seu", async () => {
  const comFiltro = marcacao((await com(lista(VAZIA), `${CAMINHO}?uf=AC`)).html);
  assert.ok(comFiltro.includes("Nenhum senador com estes filtros."));
  assert.ok(comFiltro.includes('<a href="/senado/senadores/">Limpar filtros</a>'));

  const soPartido = marcacao((await com(lista(VAZIA), `${CAMINHO}?partido=uniao`)).html);
  assert.ok(soPartido.includes("Nenhum senador com estes filtros."));

  const semFiltro = marcacao((await com(lista(VAZIA))).html);
  assert.ok(semFiltro.includes("Nenhum senador coletado ainda."));
  assert.ok(!semFiltro.includes("com estes filtros"));

  const alem = marcacao(
    (await com(lista({ senadores: [], pagina: 9, total_paginas: 2, atrib: null }), `${CAMINHO}?uf=AC&pagina=9`)).html,
  );
  assert.ok(alem.includes("Nenhum senador nesta página."));
  assert.ok(alem.includes('<a href="/senado/senadores/?uf=AC">Voltar para a primeira página</a>'));
  assert.ok(!alem.includes('class="paginas"'), "sem navegação além do fim");
});

test("senadores: HTML no nome e no filtro sai como texto", async () => {
  const ataque = '"><script>alert(1)</script>';
  const { html } = await com(
    lista({ senadores: [item({ nome: ataque })] }),
    `${CAMINHO}?partido=${encodeURIComponent(ataque)}`,
  );
  const semFiltro = (await com(lista({ senadores: [item({ nome: ataque })] }))).html;

  assert.ok(semFiltro.includes("&lt;script&gt;alert(1)&lt;/script&gt;"), "premissa: o nome aparece");
  assert.ok(!html.includes(ataque) && !semFiltro.includes(ataque));
});

test("páginas de senadores: levam os filtros como foram digitados; nas pontas, só uma", async () => {
  const em = async (pagina) => {
    const { html } = await com(
      lista({ pagina, total_paginas: 3 }),
      `${CAMINHO}?uf=sp&partido=Sem+partido&pagina=${pagina}`,
    );
    // A página pedida e a tradução chegam à API em cada uma.
    assert.deepEqual(api.chamadas, [
      `GET /internal/v1/senadores/?uf=SP&partido=S%2FPartido&pagina=${pagina}`,
    ]);
    return marcacao(html);
  };
  const link = (pagina, texto) =>
    `<a href="/senado/senadores/?uf=SP&amp;partido=Sem+partido&amp;pagina=${pagina}">${texto}</a>`;

  const primeira = await em(1);
  assert.ok(primeira.includes(link(2, "Próxima")) && !primeira.includes("Anterior</a>"));
  const meio = await em(2);
  assert.ok(meio.includes(link(1, "Anterior")) && meio.includes(link(3, "Próxima")));
  assert.ok(meio.includes("Página 2 de 3"));
  const ultima = await em(3);
  assert.ok(ultima.includes(link(2, "Anterior")) && !ultima.includes("Próxima</a>"));
});

// --- Resposta fora do formato ----------------------------------------------------------------------

test("senadores: resposta fora do formato ou erro da API dá 500, sem o endereço da API", async () => {
  const casos = {
    "id zero": { status: 200, corpo: lista({ senadores: [item({ id_senado: 0 })] }) },
    "id texto": { status: 200, corpo: lista({ senadores: [item({ id_senado: "1/../x" })] }) },
    "id longo": { status: 200, corpo: lista({ senadores: [item({ id_senado: 1234567890 })] }) },
    "sem nome": { status: 200, corpo: lista({ senadores: [item({ nome: null })] }) },
    "partido número": { status: 200, corpo: lista({ senadores: [item({ partido: 13 })] }) },
    "uf nula": { status: 200, corpo: lista({ senadores: [item({ uf: null })] }) },
    "página texto": { status: 200, corpo: lista({ pagina: "1" }) },
    "sem total de páginas": { status: 200, corpo: { senadores: [item()], pagina: 1, atribuicao: null } },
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
