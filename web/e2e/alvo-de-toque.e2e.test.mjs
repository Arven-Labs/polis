// Alvo de toque da barra do topo e da paginação (P-28 3, brief de 2026-12-12, achado 5), medido no
// navegador: abre o Chrome do runner (headless, o mesmo das fotos), fala com ele pelo CDP
// (`cdp.mjs`, sem dependência nova, o mesmo cliente dos outros e2e) e lê
// `getBoundingClientRect().height` de cada link de `.topo nav` e de `.paginas a` (e o centro
// vertical do TEXTO de `.paginas span` e dos links, para o "Página N de M" ficar alinhado).
// A paginação é medida numa só das 6 telas que a usam (a lista de proposições da Câmara).
// Os testes de `web/tests/topo.test.mjs` só leem as DECLARAÇÕES do CSS;
// a altura de 44 px (24 px da linha herdada de `body` + 2 × 0.625rem de padding) só este arquivo
// prova, inclusive contra uma mudança em `body`, `html` ou `a`.
//
// Roda no job `ponta-a-ponta`, com o front no ar (`FRONT_BASE`) e `google-chrome` no PATH
// (`CHROME_BIN` troca o binário). Sem Chrome o teste FALHA, não é pulado: um pulo daria verde sem
// medir nada. Só dado sintético; a página é a lista de proposições da Câmara.
// Limites: mede só a ALTURA (o 2.5.5 AAA pede 44 × 44; "Buscar" tem ~47,7 px de largura, medido);
// é Chrome, sem Firefox nem Safari; e o job `ponta-a-ponta` não é exigido no ruleset, então este
// teste vermelho não bloqueia o merge.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { abrirAba, abrirPagina, avaliar, definirTema, iniciarChrome } from "./cdp.mjs";

const PORTA = 9333;
const ALTURA_MINIMA = 44;
const LARGURAS = [375, 1280, 1440];

let chrome;

before(async () => {
  chrome = await iniciarChrome(PORTA);
});

after(async () => {
  await chrome?.fechar();
});

const medir = (seletor) => `(async () => {
  await document.fonts.ready;
  return [...document.querySelectorAll(${JSON.stringify(seletor)})].map((a) => {
    const r = a.getBoundingClientRect();
    const texto = document.createRange();
    texto.selectNodeContents(a);
    const t = texto.getBoundingClientRect();
    return {
      texto: a.textContent,
      altura: r.height,
      largura: r.width,
      topo: Math.round(r.top),
      centroDoTexto: t.top + t.height / 2,
    };
  });
})()`;

// Abre `caminho` na largura dada e devolve os links que casam com `seletor`, com a medida de cada um.
async function medirLinks(largura, caminho, seletor) {
  const aba = await abrirAba(PORTA);
  try {
    await abrirPagina(aba, caminho, largura);
    const medida = await avaliar(aba, medir(seletor));
    console.log(`${largura} px ${caminho} ${seletor}:`, JSON.stringify(medida));
    return medida;
  } finally {
    await aba.fechar();
  }
}

const abaixoDoAlvo = (links) =>
  links.filter((l) => l.altura < ALTURA_MINIMA).map((l) => `${l.texto}: ${l.altura}`);

// A partir de 64rem o topo tem 952 px fixos, e links e botão de tema cabem numa linha nos dois
// temas ("Fundo escuro" é o rótulo mais largo). O cookie é do perfil inteiro: volta a `escuro`.
for (const tema of ["claro", "escuro"]) {
  test(`a 1280 px, no tema ${tema}, os links e o botão de tema ficam numa linha só`, async () => {
    const aba = await abrirAba(PORTA);
    try {
      await definirTema(aba, tema);
      await abrirPagina(aba, "/camara/proposicoes/", 1280);
      const itens = await avaliar(aba, medir(".topo nav a, .topo nav button"));
      console.log(`topo, tema ${tema}:`, JSON.stringify(itens));
      assert.equal(itens.length, 8, `premissa: 7 links e o botão, achei ${itens.length}`);
      assert.equal(itens.at(-1).texto, `Fundo ${tema === "claro" ? "escuro" : "claro"}`);
      const centros = itens.map((i) => i.centroDoTexto);
      assert.ok(Math.max(...centros) - Math.min(...centros) < 20, "o topo quebrou em duas linhas");
    } finally {
      await definirTema(aba, "escuro");
      await aba.fechar();
    }
  });
}

for (const largura of LARGURAS) {
  test(`a ${largura} px os 7 links da barra do topo têm ${ALTURA_MINIMA} px de altura ou mais`, async () => {
    const links = await medirLinks(largura, "/camara/proposicoes/", ".topo nav a");
    assert.equal(links.length, 7, `esperava 7 links em .topo nav, achei ${links.length}`);
    assert.deepEqual(abaixoDoAlvo(links), [], "links abaixo do alvo");
  });

  // A semente tem 215 proposições e a página, 50 (`PROPOSITIONS_PER_PAGE`): são 5 páginas. A 1ª só
  // tem "Próxima"; a 2ª tem os dois. A premissa (os links existem) é afirmada antes da altura, senão
  // uma lista vazia passaria.
  test(`a ${largura} px a paginação da lista (1ª página) tem ${ALTURA_MINIMA} px de altura ou mais`, async () => {
    const links = await medirLinks(largura, "/camara/proposicoes/", ".paginas a");
    assert.deepEqual(links.map((l) => l.texto), ["Próxima"]);
    assert.deepEqual(abaixoDoAlvo(links), [], "links abaixo do alvo");
  });

  test(`a ${largura} px a paginação da lista (2ª página) tem ${ALTURA_MINIMA} px de altura ou mais`, async () => {
    const links = await medirLinks(largura, "/camara/proposicoes/?pagina=2", ".paginas a");
    assert.deepEqual(links.map((l) => l.texto), ["Anterior", "Próxima"]);
    assert.deepEqual(abaixoDoAlvo(links), [], "links abaixo do alvo");
  });

  // O link de 44 px tem o texto deslocado pelo padding; o "Página N de M" vizinho é esticado pelo
  // flex até 44 px, mas o texto dele fica no topo da caixa (foto do CI: ~10 px mais alto). Compara o
  // centro do TEXTO (Range), não o da caixa, que é igual nos dois casos. Tolerância de 2 px.
  test(`a ${largura} px o "Página N de M" e os links da paginação têm o texto na mesma altura`, async () => {
    const itens = await medirLinks(largura, "/camara/proposicoes/?pagina=2", ".paginas span, .paginas a");
    assert.deepEqual(
      itens.map((l) => l.texto).sort(),
      ["Anterior", "Próxima", "Página 2 de 5"] // ordem do sort() padrão: "á" vem depois de "r"
    );
    const centros = itens.map((l) => l.centroDoTexto);
    const desvio = Math.max(...centros) - Math.min(...centros);
    assert.ok(desvio <= 2, `centros do texto a ${desvio.toFixed(1)} px: ${JSON.stringify(itens.map((l) => [l.texto, l.centroDoTexto]))}`);
  });
}
