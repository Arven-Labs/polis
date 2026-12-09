// Ponta a ponta das tramitações da Câmara (ADR 0035), no CI (job `ponta-a-ponta`): o Django REAL com
// banco REAL (semeado por `.github/ci/semear_camara.py`) e o servidor de produção do Next.js REAL.
// Os testes de `web/tests/` usam uma API falsa e os do Django não veem a página; este arquivo prova
// que o formato que a API manda é o que a página aceita. Não prova layout nem CSS (isso exige olhar
// a tela), nem o comportamento com os dados reais do dono.
//
// Roda com `node --test e2e/`, a partir de `web/`, com `API_BASE` e `FRONT_BASE` no ambiente.
import assert from "node:assert/strict";
import { test } from "node:test";

import { NOTA_DAS_TRAMITACOES, SEM_TRAMITACAO } from "../lib/camara.js";

const API_BASE = process.env.API_BASE ?? "http://127.0.0.1:8000";
const FRONT_BASE = process.env.FRONT_BASE ?? "http://127.0.0.1:3000";

async function pedir(base, caminho) {
  const resposta = await fetch(`${base}${caminho}`, { redirect: "manual" });
  return { status: resposta.status, corpo: await resposta.text() };
}

// O texto que a pessoa lê: sem comentários nem tags, com as entidades que o React escreve.
function texto(html) {
  return html
    .replace(/<!--.*?-->/gs, "")
    .replace(/<script.*?<\/script>/gs, "")
    .replace(/<style.*?<\/style>/gs, "")
    .replace(/<[^>]*>/g, " ")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#x27;/g, "'")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ");
}

// A ordem esperada é a do Python (ADR 0035, decisão 5): hora, `sequencia` (nula por último), órgão
// (maiúscula antes de minúscula, ao contrário da collation do PostgreSQL), descrição.
const DESCRICOES_EM_ORDEM = [
  "Apresentação de Requerimento",
  "Mesma hora e sequência, órgão em minúsculas",
  "Registro sem sequência na fonte",
  "Despacho <b>negrito</b> da Mesa",
];

test("API real: a proposição 14666 vem com as 4 tramitações em ordem e hora de Brasília", async () => {
  const { status, corpo } = await pedir(API_BASE, "/internal/v1/camara/proposicoes/14666/");
  assert.equal(status, 200);
  const json = JSON.parse(corpo);
  assert.deepEqual(
    json.tramitacoes.map((t) => [t.sequencia, t.data_hora, t.orgao, t.descricao]),
    [
      [152, "2026-05-07T16:58:00-03:00", "MESA", DESCRICOES_EM_ORDEM[0]],
      [152, "2026-05-07T16:58:00-03:00", "mesa", DESCRICOES_EM_ORDEM[1]],
      [null, "2026-05-07T16:58:00-03:00", "MESA", DESCRICOES_EM_ORDEM[2]],
      [153, "2026-05-08T09:00:00-03:00", "PLEN", DESCRICOES_EM_ORDEM[3]],
    ],
  );
});

test("página: a proposição 14666 mostra título, ementa, hora em Brasília e a ordem da API", async () => {
  const { status, corpo } = await pedir(FRONT_BASE, "/camara/proposicoes/14666/");
  assert.equal(status, 200);
  const lido = texto(corpo);
  assert.ok(lido.includes("PL 11/2003"), "título");
  assert.ok(lido.includes("Proíbe a veiculação de peças publicitárias."), "ementa");
  assert.ok(lido.includes(NOTA_DAS_TRAMITACOES), "nota das tramitações");
  assert.ok(lido.includes("07/05/2026 às 16:58"), "hora em Brasília");
  assert.ok(lido.includes("08/05/2026 às 09:00"), "segunda hora em Brasília");
  const posicoes = DESCRICOES_EM_ORDEM.map((descricao) => lido.indexOf(descricao));
  assert.ok(posicoes.every((p) => p >= 0), `descrições na página: ${posicoes}`);
  assert.deepEqual(posicoes, [...posicoes].sort((a, b) => a - b), "ordem das tramitações");
  assert.ok(!lido.includes(SEM_TRAMITACAO), "não pode dizer que não há tramitação");
});

test("página: a descrição com HTML sai como texto escapado, nunca como tag", async () => {
  const { corpo } = await pedir(FRONT_BASE, "/camara/proposicoes/14666/");
  assert.ok(corpo.includes("&lt;b&gt;negrito&lt;/b&gt;"), "o texto escapado está no HTML");
  assert.ok(!corpo.includes("<b>negrito"), "nenhuma tag <b> viva vinda da fonte");
});

test("página: a proposição 14667, sem tramitação, diz isso", async () => {
  const { status, corpo } = await pedir(FRONT_BASE, "/camara/proposicoes/14667/");
  assert.equal(status, 200);
  const lido = texto(corpo);
  assert.ok(lido.includes("PL 12/2003"), "título");
  assert.ok(lido.includes(SEM_TRAMITACAO), "frase de sem tramitação");
});

test("a proposição 99999 tem tramitação mas o polis não a conhece: 404 na API e na página", async () => {
  assert.equal((await pedir(API_BASE, "/internal/v1/camara/proposicoes/99999/")).status, 404);
  assert.equal((await pedir(FRONT_BASE, "/camara/proposicoes/99999/")).status, 404);
});

test("página: id que não é número é 404", async () => {
  assert.equal((await pedir(FRONT_BASE, "/camara/proposicoes/abc/")).status, 404);
});

test("página da votação: link 'Ver tramitação (4)' só para a proposição com tramitação", async () => {
  const { status, corpo } = await pedir(FRONT_BASE, "/camara/votacoes/9000001-1/");
  assert.equal(status, 200);
  const lido = texto(corpo);
  assert.ok(lido.includes("PL 11/2003") && lido.includes("PL 12/2003"), "as duas proposições");
  assert.ok(lido.includes("Ver tramitação (4)"), "texto do link");
  assert.ok(corpo.includes('href="/camara/proposicoes/14666/"'), "o link aponta para a 14666");
  assert.equal(lido.split("Ver tramitação").length - 1, 1, "só um link");
  assert.ok(!corpo.includes('href="/camara/proposicoes/14667/"'), "sem link para a 14667");
});

// --- Piores casos medidos na fonte (ADR 0033 e 0034), semeados por `semear_camara.py` ---
// A mesma ementa da semente (5.259 caracteres, o máximo medido). O resumo esperado é calculado aqui
// (300 caracteres, sem espaço no fim, e "…"), não pela função do app: se o teste usasse a do app,
// trocar o limite mudaria a resposta e o teste juntos, e nada cairia.
const EMENTA_LONGA =
  "Dispõe sobre a organização administrativa do sistema nacional, e dá outras providências. "
    .repeat(60)
    .slice(0, 5259)
    .trim();
const RESUMO_ESPERADO = `${EMENTA_LONGA.slice(0, 300).trimEnd()}…`;

function descricaoDoPiorCaso(posicao) {
  return `Tramitação ${String(posicao).padStart(2, "0")} do pior caso`;
}

test("pior caso: a API devolve as 98 tramitações da 14669 em ordem crescente", async () => {
  const { status, corpo } = await pedir(API_BASE, "/internal/v1/camara/proposicoes/14669/");
  assert.equal(status, 200);
  const { tramitacoes } = JSON.parse(corpo);
  assert.equal(tramitacoes.length, 98);
  assert.deepEqual(
    tramitacoes.map((t) => [t.sequencia, t.descricao]),
    Array.from({ length: 98 }, (_, i) => [i + 1, descricaoDoPiorCaso(i + 1)]),
  );
});

test("pior caso: a página da 14669 mostra as 98 linhas, na ordem", async () => {
  const { status, corpo } = await pedir(FRONT_BASE, "/camara/proposicoes/14669/");
  assert.equal(status, 200);
  const tabela = corpo.match(/<tbody>(.*?)<\/tbody>/s)?.[1] ?? "";
  assert.equal((tabela.match(/<tr[ >]/g) ?? []).length, 98, "linhas da tabela");
  assert.deepEqual(
    [...tabela.matchAll(/Tramitação (\d\d) do pior caso/g)].map((m) => Number(m[1])),
    Array.from({ length: 98 }, (_, i) => i + 1),
    "ordem das descrições",
  );
});

test("pior caso: a ementa de 5.259 caracteres sai recolhida e a nota vem depois do <details>", async () => {
  const { status, corpo } = await pedir(FRONT_BASE, "/camara/proposicoes/14668/");
  assert.equal(status, 200);
  const resumo = corpo.indexOf(RESUMO_ESPERADO);
  const detalhes = corpo.indexOf("<details");
  const fimDosDetalhes = corpo.indexOf("</details>");
  const nota = corpo.indexOf(NOTA_DAS_TRAMITACOES);
  assert.ok(resumo >= 0, "resumo de 300 caracteres com reticências");
  assert.ok(corpo.includes("Ler a ementa inteira"), "o botão da ementa inteira");
  assert.ok(corpo.includes(EMENTA_LONGA), "o texto inteiro está na página (dentro do <details>)");
  assert.ok(resumo < detalhes, "o resumo vem antes do <details>");
  assert.ok(detalhes >= 0 && fimDosDetalhes > detalhes, "há um <details> fechado");
  assert.ok(nota > fimDosDetalhes, "a nota vem depois do <details>");
});

test("pior caso: a votação com 213 proposições lista todas e só linka as que têm tramitação", async () => {
  const { status, corpo } = await pedir(FRONT_BASE, "/camara/votacoes/9000002-1/");
  assert.equal(status, 200);
  assert.equal((corpo.match(/<strong>PL /g) ?? []).length, 213, "proposições na lista");
  const lido = texto(corpo);
  assert.equal(lido.split("Ver tramitação").length - 1, 2, "só dois links");
  assert.ok(lido.includes("Ver tramitação (98)"), "link da 14669");
  assert.ok(lido.includes("Ver tramitação (1)"), "link da 14668");
  assert.ok(corpo.includes('href="/camara/proposicoes/14669/"'), "href da 14669");
  assert.ok(corpo.includes('href="/camara/proposicoes/14668/"'), "href da 14668");
  assert.ok(!corpo.includes('href="/camara/proposicoes/20001/"'), "sem link para o enchimento");
});

// --- A lista de proposições (ADR 0040), contra o banco real semeado ---
// Valores derivados da semente e da view, não do código do front: 215 proposições (as 4 de 2003, ids
// 14666 a 14669, e `PL 1/2026` a `PL 211/2026`, ids 20001 a 20211), 50 por página
// (`PROPOSITIONS_PER_PAGE`), ordem ano desc, número desc. 215 / 50 arredondado para cima = 5 páginas.
const POR_PAGINA = 50;
const TOTAL_NA_SEMENTE = 4 + 211;
const TOTAL_DE_PAGINAS = Math.ceil(TOTAL_NA_SEMENTE / POR_PAGINA);

// A ordem inteira que a lista deve ter: de 2026 do maior para o menor número, depois as de 2003.
const TITULOS_EM_ORDEM = [
  ...Array.from({ length: 211 }, (_, i) => `PL ${211 - i}/2026`),
  "PL 14/2003",
  "PL 13/2003",
  "PL 12/2003",
  "PL 11/2003",
];

// As linhas da lista, como a pessoa as vê: o título e para onde ele leva.
function linhasDaLista(html) {
  const lista = html.match(/<ol class="resultados">(.*?)<\/ol>/s)?.[1] ?? "";
  return [...lista.matchAll(/<li><a href="([^"]*)">([^<]*)<\/a><\/li>/g)].map((m) => ({
    href: m[1],
    titulo: m[2],
  }));
}

function titulos(html) {
  return linhasDaLista(html).map((l) => l.titulo);
}

test("lista, API real: página 1 com 50 itens, 5 páginas, a ordem da view e só as 5 chaves", async () => {
  const { status, corpo } = await pedir(API_BASE, "/internal/v1/camara/proposicoes/");
  assert.equal(status, 200);
  const json = JSON.parse(corpo);
  assert.equal(json.pagina, 1);
  assert.equal(json.total_paginas, TOTAL_DE_PAGINAS);
  assert.deepEqual(
    json.proposicoes.map((p) => p.titulo),
    TITULOS_EM_ORDEM.slice(0, POR_PAGINA),
  );
  assert.deepEqual(Object.keys(json.proposicoes[0]).sort(), [
    "ano",
    "id_camara",
    "numero",
    "tipo",
    "titulo",
  ]);
  assert.deepEqual(json.proposicoes[0], {
    id_camara: 20211,
    titulo: "PL 211/2026",
    tipo: "PL",
    numero: 211,
    ano: 2026,
  });
});

test("lista, página: a primeira tem as 50 mais novas, 'Página 1 de 5', 'Próxima' e não 'Anterior'", async () => {
  const { status, corpo } = await pedir(FRONT_BASE, "/camara/proposicoes/");
  assert.equal(status, 200);
  assert.deepEqual(titulos(corpo), TITULOS_EM_ORDEM.slice(0, POR_PAGINA));
  const lido = texto(corpo);
  assert.ok(lido.includes(`Página 1 de ${TOTAL_DE_PAGINAS}`), "posição");
  assert.ok(corpo.includes('<a href="/camara/proposicoes/?pagina=2">Próxima</a>'), "Próxima");
  assert.ok(!lido.includes("Anterior"), "sem Anterior na primeira");
  assert.ok(lido.includes("Origem dos dados"), "a atribuição vem da API real");
  assert.ok(lido.includes("Câmara dos Deputados: Dados Abertos"), "a fonte da semente");
});

test("lista, página: a última tem 15 itens, as 4 de 2003 por último, 'Anterior' e não 'Próxima'", async () => {
  const { status, corpo } = await pedir(FRONT_BASE, `/camara/proposicoes/?pagina=${TOTAL_DE_PAGINAS}`);
  assert.equal(status, 200);
  const esperados = TITULOS_EM_ORDEM.slice((TOTAL_DE_PAGINAS - 1) * POR_PAGINA);
  assert.equal(esperados.length, TOTAL_NA_SEMENTE - (TOTAL_DE_PAGINAS - 1) * POR_PAGINA);
  assert.deepEqual(titulos(corpo), esperados);
  assert.deepEqual(titulos(corpo).slice(-4), ["PL 14/2003", "PL 13/2003", "PL 12/2003", "PL 11/2003"]);
  const lido = texto(corpo);
  assert.ok(lido.includes(`Página ${TOTAL_DE_PAGINAS} de ${TOTAL_DE_PAGINAS}`), "posição");
  assert.ok(corpo.includes(`<a href="/camara/proposicoes/?pagina=${TOTAL_DE_PAGINAS - 1}">Anterior</a>`));
  assert.ok(!lido.includes("Próxima"), "sem Próxima na última");
});

test("lista, página: o meio da paginação não repete nem perde proposição entre as páginas", async () => {
  const todas = [];
  for (let pagina = 1; pagina <= TOTAL_DE_PAGINAS; pagina += 1) {
    const { status, corpo } = await pedir(FRONT_BASE, `/camara/proposicoes/?pagina=${pagina}`);
    assert.equal(status, 200);
    todas.push(...titulos(corpo));
  }
  assert.deepEqual(todas, TITULOS_EM_ORDEM);
});

test("lista, filtros: ano=2003 mostra as 4 de 2003 e nenhuma navegação; tipo em minúscula e número juntos", async () => {
  const doAno = await pedir(FRONT_BASE, "/camara/proposicoes/?ano=2003");
  assert.equal(doAno.status, 200);
  assert.deepEqual(titulos(doAno.corpo), ["PL 14/2003", "PL 13/2003", "PL 12/2003", "PL 11/2003"]);
  assert.ok(!texto(doAno.corpo).includes("Página 1 de"), "uma só página não tem navegação");

  const combinado = await pedir(FRONT_BASE, "/camara/proposicoes/?tipo=pl&numero=11");
  assert.equal(combinado.status, 200);
  assert.deepEqual(titulos(combinado.corpo), ["PL 11/2026", "PL 11/2003"], "tipo sem caixa, 2026 antes de 2003");
  assert.ok(combinado.corpo.includes('value="pl"'), "o tipo digitado volta no formulário");
  assert.ok(combinado.corpo.includes('value="11"'), "o número digitado volta no formulário");
});

test("lista, filtros: sem resultado diz isso e oferece limpar; página além da última também", async () => {
  const semResultado = await pedir(FRONT_BASE, "/camara/proposicoes/?tipo=PEC");
  assert.equal(semResultado.status, 200);
  assert.deepEqual(titulos(semResultado.corpo), []);
  assert.ok(texto(semResultado.corpo).includes("Nenhuma proposição com estes filtros."));
  assert.ok(semResultado.corpo.includes('<a href="/camara/proposicoes/">Limpar filtros</a>'));

  const alem = await pedir(FRONT_BASE, "/camara/proposicoes/?pagina=99");
  assert.equal(alem.status, 200);
  assert.deepEqual(titulos(alem.corpo), []);
  assert.ok(texto(alem.corpo).includes("Nenhuma proposição nesta página."));
});

test("lista, filtros: ano inválido é 400 na API e aviso na página, sem nenhuma linha", async () => {
  assert.equal((await pedir(API_BASE, "/internal/v1/camara/proposicoes/?ano=24")).status, 400);
  const { status, corpo } = await pedir(FRONT_BASE, "/camara/proposicoes/?ano=24");
  assert.equal(status, 200);
  assert.ok(texto(corpo).includes("Filtro inválido"), "o aviso");
  assert.deepEqual(titulos(corpo), []);
});

test("lista, link: o título leva à proposição pelo id da Câmara e a página abre com as 98 tramitações", async () => {
  const lista = await pedir(FRONT_BASE, "/camara/proposicoes/?ano=2003");
  const linha = linhasDaLista(lista.corpo).find((l) => l.titulo === "PL 14/2003");
  assert.deepEqual(linha, { href: "/camara/proposicoes/14669/", titulo: "PL 14/2003" });
  const detalhe = await pedir(FRONT_BASE, linha.href);
  assert.equal(detalhe.status, 200);
  const tabela = detalhe.corpo.match(/<tbody>(.*?)<\/tbody>/s)?.[1] ?? "";
  assert.equal((tabela.match(/<tr[ >]/g) ?? []).length, 98, "as tramitações da proposição do link");
});
