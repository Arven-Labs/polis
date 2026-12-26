// Margem das notas (P-28, brief de 2026-12-12, tarefa 3), medido NO NAVEGADOR: abre o Chrome do
// runner pelo CDP (`cdp.mjs`) e lê `getBoundingClientRect` em três telas semeadas:
//  - `camara/proposicoes/14666/`: `.nota` filha direta de `main` e a tabela `.tabela-larga` filha
//    direta, para provar a 1440 px que a nota vai para a margem de 17rem (com 2.5rem de vão para a
//    coluna de 40rem), a tabela ocupa texto + margem abaixo dela (`clear: both`), `main` é
//    `flow-root` (o float fica dentro da caixa) e topo/rodapé ocupam a grade de 61.5rem; e, a
//    375 px, que tudo fica numa coluna só;
//  - `busca/?q=PL%2011%2F2003`: a `.nota` dentro da seção fora de ficha (`main > section` da busca)
//    também vai para a margem a 1440 px e fica na coluna a 375 px;
//  - `deputados/57-9100001/`: a `.nota` dentro da ficha (`.candidatura`) continua na coluna, com o
//    fio à esquerda de 4 px, e a região `.rolagem` dentro da ficha ocupa texto + margem; a 375 px a
//    tabela larga ainda estoura a região (`scrollWidth > clientWidth`, caracterização: protege
//    contra `overflow-wrap: anywhere` encolher a tabela em vez de rolar).
// O teste de 375 px da proposição protege contra a margem vazar abaixo de 64rem (a asserção de
// `display: table` falha no CSS antigo; a barreira exata de 64rem é o teste estático).
// O breakpoint exato (Sessão 230) é medido a 1024 px (64rem: a grade larga liga) e a 1023 px
// (abaixo dele: coluna só), fechando a lacuna de 1024–1039 px que a mutação m02 da Sessão 221
// (`min-width: 64rem` → `65rem`) mostrou não cair no `Ponta a ponta`: as larguras já exercitadas no
// CI (320, 375, 1047, 1280 e 1440 px) não caem em 1024–1039 px nem cruzam 1008 px.
// `web/tests/margem.test.mjs` só lê as DECLARAÇÕES do CSS; aqui o navegador diz o que aplica.
//
// Roda no job `ponta-a-ponta`, com o front no ar (`FRONT_BASE`) e `google-chrome` no PATH. Sem
// Chrome o teste FALHA, não é pulado. Só dado sintético; Chrome apenas (sem Firefox nem Safari); o
// job `ponta-a-ponta` não é exigido no ruleset, então um teste vermelho aqui não bloqueia o merge.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9338;
const COLUNA = 640; // 40rem
const MARGEM = 272; // 17rem
const VAO = 40; // 2.5rem
const GRADE = COLUNA + VAO + MARGEM; // 59.5rem = 952 px
const CAIXA = GRADE + 32; // 61.5rem com o padding de 1rem de cada lado
const CAIXA_ESTREITA = COLUNA + 32; // 42rem = 672 px (coluna + padding de 1rem de cada lado)

let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

// Código que roda dentro da página: lê as caixas dos elementos das duas telas (os que não existem
// voltam `null`, e o teste confere a premissa antes de medir). `ficha` é a `section.candidatura`
// que contém a `.rolagem` (na página do deputado há três).
const MEDIR = `(async () => {
  await document.fonts.ready;
  const caixa = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width };
  };
  const main = document.querySelector("main");
  const tabela = document.querySelector("main > .tabela");
  const rolagem = document.querySelector("section.candidatura .rolagem");
  const ficha = rolagem ? rolagem.closest("section.candidatura") : null;
  const notaDaFicha = ficha ? ficha.querySelector(".nota") : null;
  const estilo = notaDaFicha ? getComputedStyle(notaDaFicha) : null;
  const secaoDaBusca = document.querySelector("main > section:not(.candidatura)");
  const notaDaBusca = secaoDaBusca ? secaoDaBusca.querySelector(":scope > .nota") : null;
  return {
    main: caixa(main),
    topo: caixa(document.querySelector("header.topo")),
    topoTexto: caixa(document.querySelector(".topo p")),
    rodape: caixa(document.querySelector("footer.rodape")),
    rodapeTexto: caixa(document.querySelector(".rodape p")),
    displayDoMain: getComputedStyle(main).display,
    dl: caixa(document.querySelector("main dl")),
    nota: caixa(document.querySelector("main > .nota")),
    tabela: caixa(tabela),
    displayDaTabela: tabela ? getComputedStyle(tabela).display : null,
    ficha: caixa(ficha),
    rolagem: caixa(rolagem),
    rolagemConteudo: rolagem
      ? { scrollWidth: rolagem.scrollWidth, clientWidth: rolagem.clientWidth }
      : null,
    notaDaFicha: caixa(notaDaFicha),
    fioDaNotaDaFicha: estilo ? estilo.borderLeftWidth : null,
    estiloDoFio: estilo ? estilo.borderLeftStyle : null,
    secaoDaBusca: caixa(secaoDaBusca),
    notaDaBusca: caixa(notaDaBusca),
    scrollWidth: document.documentElement.scrollWidth,
    larguraDaJanela: window.innerWidth,
  };
})()`;

async function medir(caminho, largura) {
  const aba = await abrirAba(PORTA);
  try {
    await abrirPagina(aba, caminho, largura);
    const medida = await avaliar(aba, MEDIR);
    console.log(`${largura} px ${caminho}:`, JSON.stringify(medida));
    return medida;
  } finally {
    await aba.fechar();
  }
}

test("1440 px: a nota direta de main vai para a margem de 17rem e a tabela ocupa texto + margem", async () => {
  const m = await medir("camara/proposicoes/14666/", 1440);
  const dica = JSON.stringify(m);
  assert.ok(m.nota && m.dl && m.tabela, `premissa: .nota, dl e .tabela existem na tela: ${dica}`);
  assert.ok(m.scrollWidth <= m.larguraDaJanela, `sem rolagem horizontal na página: ${dica}`);
  assert.equal(m.displayDaTabela, "table", `a tabela sem região é display: table nativo: ${dica}`);
  // A prova do BFC é o `display` computado; `nota.bottom <= main.bottom` nesta tela já valia antes
  // do `flow-root` (há origens depois da nota), então é só sanidade.
  assert.equal(m.displayDoMain, "flow-root", `main fecha o BFC do float: ${dica}`);
  assert.ok(m.nota.bottom <= m.main.bottom, `a nota fica dentro da caixa de main: ${dica}`);
  assert.ok(Math.abs(m.dl.width - COLUNA) <= 1, `coluna de texto com 40rem: ${dica}`);
  assert.ok(Math.abs(m.nota.width - MARGEM) <= 1, `nota com 17rem de largura: ${dica}`);
  assert.ok(Math.abs(m.nota.left - (m.dl.right + VAO)) <= 1, `vão de 2.5rem entre a coluna e a nota: ${dica}`);
  assert.ok(m.nota.right <= m.main.right, `nota dentro da caixa de main: ${dica}`);
  assert.ok(Math.abs(m.tabela.width - GRADE) <= 1, `tabela larga com 59.5rem: ${dica}`);
  assert.ok(Math.abs(m.tabela.left - m.dl.left) <= 1, `tabela começa na coluna de texto: ${dica}`);
  assert.ok(m.tabela.top >= m.nota.bottom - 0.5, `clear: both põe a tabela abaixo da nota: ${dica}`);
  // Topo e rodapé ocupam a grade inteira (61.5rem com o padding), com a borda esquerda alinhada à
  // coluna de texto.
  assert.ok(Math.abs(m.topo.width - CAIXA) <= 1, `topo com a grade inteira (61.5rem): ${dica}`);
  assert.ok(Math.abs(m.topo.left - m.main.left) <= 1, `topo alinhado à caixa de main: ${dica}`);
  assert.ok(Math.abs(m.topoTexto.left - m.dl.left) <= 1, `texto do topo na coluna: ${dica}`);
  assert.ok(Math.abs(m.rodape.width - CAIXA) <= 1, `rodapé com a grade inteira (61.5rem): ${dica}`);
  assert.ok(Math.abs(m.rodapeTexto.left - m.dl.left) <= 1, `texto do rodapé na coluna: ${dica}`);
});

test("375 px: a mesma nota fica na coluna e a tabela não passa dela", async () => {
  const m = await medir("camara/proposicoes/14666/", 375);
  const dica = JSON.stringify(m);
  assert.ok(m.nota && m.dl && m.tabela, `premissa: .nota, dl e .tabela existem na tela: ${dica}`);
  assert.ok(m.scrollWidth <= m.larguraDaJanela, `sem rolagem horizontal na página: ${dica}`);
  assert.equal(m.displayDaTabela, "table", `a tabela sem região é display: table nativo: ${dica}`);
  assert.ok(Math.abs(m.nota.left - m.dl.left) <= 1, `nota alinhada à coluna: ${dica}`);
  assert.ok(Math.abs(m.nota.width - m.dl.width) <= 1, `nota ocupa a coluna inteira: ${dica}`);
  assert.ok(m.nota.width > MARGEM, `sem a margem de 17rem, a nota fica mais larga que ela: ${dica}`);
  assert.ok(Math.abs(m.tabela.left - m.dl.left) <= 1, `tabela na coluna: ${dica}`);
  assert.ok(Math.abs(m.tabela.width - m.dl.width) <= 1, `tabela não passa da coluna: ${dica}`);
});

test("1440 px: a nota dentro da seção da /busca/ também vai para a margem de 17rem", async () => {
  const m = await medir("busca/?q=PL%2011%2F2003", 1440);
  const dica = JSON.stringify(m);
  assert.ok(
    m.secaoDaBusca && m.notaDaBusca,
    `premissa: a seção e a nota direta da /busca/ existem na tela: ${dica}`,
  );
  assert.ok(m.scrollWidth <= m.larguraDaJanela, `sem rolagem horizontal na página: ${dica}`);
  assert.ok(Math.abs(m.secaoDaBusca.width - COLUNA) <= 1, `seção na coluna de 40rem: ${dica}`);
  assert.ok(Math.abs(m.notaDaBusca.width - MARGEM) <= 1, `nota com 17rem de largura: ${dica}`);
  assert.ok(
    Math.abs(m.notaDaBusca.left - (m.secaoDaBusca.right + VAO)) <= 1,
    `vão de 2.5rem entre a coluna e a nota: ${dica}`,
  );
  assert.ok(m.notaDaBusca.right <= m.main.right, `nota dentro da caixa de main: ${dica}`);
});

test("375 px (caracterização): a nota dentro da seção da /busca/ fica na coluna", async () => {
  const m = await medir("busca/?q=PL%2011%2F2003", 375);
  const dica = JSON.stringify(m);
  assert.ok(
    m.secaoDaBusca && m.notaDaBusca,
    `premissa: a seção e a nota direta da /busca/ existem na tela: ${dica}`,
  );
  assert.ok(m.scrollWidth <= m.larguraDaJanela, `sem rolagem horizontal na página: ${dica}`);
  assert.ok(Math.abs(m.notaDaBusca.left - m.secaoDaBusca.left) <= 1, `nota alinhada à seção: ${dica}`);
  assert.ok(
    Math.abs(m.notaDaBusca.width - m.secaoDaBusca.width) <= 1,
    `nota ocupa a coluna inteira: ${dica}`,
  );
  assert.ok(m.notaDaBusca.width > MARGEM, `sem a margem de 17rem, a nota fica mais larga que ela: ${dica}`);
});

test("375 px (caracterização): a tabela larga do deputado ainda estoura a região e rola na horizontal", async () => {
  const m = await medir("deputados/57-9100001/", 375);
  const dica = JSON.stringify(m);
  assert.ok(m.rolagemConteudo, `premissa: a região .rolagem existe na ficha: ${dica}`);
  assert.ok(m.scrollWidth <= m.larguraDaJanela, `sem rolagem horizontal na página: ${dica}`);
  assert.ok(
    m.rolagemConteudo.scrollWidth > m.rolagemConteudo.clientWidth,
    `a tabela larga estoura a região (não encolhe quebrando palavra): ${dica}`,
  );
});

test("1440 px: a nota dentro da ficha fica na coluna com fio; a região rolável ocupa texto + margem", async () => {
  const m = await medir("deputados/57-9100001/", 1440);
  const dica = JSON.stringify(m);
  assert.ok(m.ficha && m.rolagem && m.notaDaFicha, `premissa: ficha, .rolagem e .nota da ficha: ${dica}`);
  assert.ok(m.scrollWidth <= m.larguraDaJanela, `sem rolagem horizontal na página: ${dica}`);
  assert.ok(Math.abs(m.ficha.width - COLUNA) <= 1, `ficha na coluna de 40rem: ${dica}`);
  assert.ok(Math.abs(m.rolagem.width - GRADE) <= 1, `região rolável com texto + margem (59.5rem): ${dica}`);
  assert.ok(m.rolagem.right <= m.main.right, `região rolável dentro da caixa de main: ${dica}`);
  assert.ok(Math.abs(m.notaDaFicha.left - m.ficha.left) <= 1, `nota da ficha alinhada à ficha: ${dica}`);
  assert.ok(Math.abs(m.notaDaFicha.width - m.ficha.width) <= 1, `nota da ficha ocupa a coluna: ${dica}`);
  assert.ok(m.notaDaFicha.right <= m.ficha.right + 0.5, `nota da ficha não vai para a margem: ${dica}`);
  assert.equal(m.fioDaNotaDaFicha, "4px", `fio à esquerda de 4 px: ${dica}`);
  assert.equal(m.estiloDoFio, "solid", `fio sólido: ${dica}`);
});

// Breakpoint exato: a 1024 px (64rem) a grade larga liga; a 1023 px fica a coluna só. As larguras
// existentes (320, 375, 1047, 1280, 1440) não caem em 1024–1039 px; sem estes dois casos, mover a
// media query para 65rem (ou 63rem) não mudava nenhum e2e.
test("1024 px (64rem): a grade larga liga — main flow-root, 61.5rem e nota na margem de 17rem", async () => {
  const m = await medir("camara/proposicoes/14666/", 1024);
  const dica = JSON.stringify(m);
  assert.ok(m.topo && m.nota && m.dl, `premissa: topo, .nota e dl existem na tela: ${dica}`);
  assert.equal(m.larguraDaJanela, 1024, `premissa: viewport com 1024 px: ${dica}`);
  assert.ok(m.scrollWidth <= m.larguraDaJanela, `sem rolagem horizontal na página: ${dica}`);
  assert.equal(m.displayDoMain, "flow-root", `main fecha o BFC a 1024 px: ${dica}`);
  assert.ok(Math.abs(m.main.width - CAIXA) <= 1, `main com a caixa de 61.5rem (984 px): ${dica}`);
  assert.ok(Math.abs(m.topo.width - CAIXA) <= 1, `topo com a caixa de 61.5rem: ${dica}`);
  assert.ok(Math.abs(m.dl.width - COLUNA) <= 1, `coluna de texto com 40rem: ${dica}`);
  assert.ok(Math.abs(m.nota.width - MARGEM) <= 1, `nota com 17rem: ${dica}`);
  assert.ok(Math.abs(m.nota.left - (m.dl.right + VAO)) <= 1, `vão de 2.5rem entre a coluna e a nota: ${dica}`);
});

test("1023 px: abaixo de 64rem fica a coluna só — main block, 42rem e nota na coluna", async () => {
  const m = await medir("camara/proposicoes/14666/", 1023);
  const dica = JSON.stringify(m);
  assert.ok(m.topo && m.nota && m.dl, `premissa: topo, .nota e dl existem na tela: ${dica}`);
  assert.equal(m.larguraDaJanela, 1023, `premissa: viewport com 1023 px: ${dica}`);
  assert.ok(m.scrollWidth <= m.larguraDaJanela, `sem rolagem horizontal na página: ${dica}`);
  assert.equal(m.displayDoMain, "block", `main não vira flow-root abaixo de 64rem: ${dica}`);
  assert.ok(Math.abs(m.main.width - CAIXA_ESTREITA) <= 1, `main com a coluna e o padding (42rem = 672 px): ${dica}`);
  assert.ok(Math.abs(m.topo.width - CAIXA_ESTREITA) <= 1, `topo com a coluna e o padding (42rem): ${dica}`);
  assert.ok(Math.abs(m.dl.width - COLUNA) <= 1, `coluna de texto com 40rem: ${dica}`);
  assert.ok(Math.abs(m.nota.width - m.dl.width) <= 1, `nota ocupa a coluna: ${dica}`);
  assert.ok(Math.abs(m.nota.left - m.dl.left) <= 1, `nota alinhada à coluna: ${dica}`);
});
