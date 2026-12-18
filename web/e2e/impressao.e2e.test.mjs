// Folha de impressão mínima (P-28, Sessão 224): esconde topo e rodapé no `@media print`, mantendo
// conteúdo e atribuição. Medido no Chrome do runner pelo CDP com mídia print emulada; o teste
// estático (`web/tests/tabelas.test.mjs`) prova as declarações. Só Chrome; PDF real e Firefox/Safari
// não medidos. O job `ponta-a-ponta` não é exigido no ruleset.
//
// Paisagem (P-28, Sessão 229): a mídia print com largura de A4 em paisagem (~1047 px imprimíveis
// com margem de 1 cm, acima dos 1024 px de 64rem) não pode herdar a margem de 17rem das notas, que
// é da TELA larga. A premissa é o mesmo layout na mídia screen a 1047 px (a nota vai para a margem);
// na mídia print o bloco de 64rem não casa (`@media screen and (...)`), então a folha fica numa
// coluna só, como no retrato. Limite aceito: as tabelas `.tabela-larga`/`.rolagem` também ficam
// na coluna de 40rem na impressão (o corte de colunas em papel é leitura de CSS, não medido).
// A emulação não é um PDF real (mídia print + largura de dispositivo).
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9339;
// A4 em paisagem: 297 mm = 1122,5 px a 96 dpi; menos 2 x 1 cm de margem (2 x 37,8 = 75,6 px)
// = 1046,9 px, ~1047 px, acima dos 64rem = 1024 px.
const LARGURA_PAISAGEM = 1047;
const COLUNA = 640; // 40rem
const MARGEM = 272; // 17rem
let chrome;

before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

// Lê o `display` computado de topo, rodapé, main e tabela, a cor do body e as caixas/estilos da
// nota e do `dl` (para a margem de 64rem em paisagem). O botão do tema mora no topo; não é lido à
// parte porque o pai `display: none` já o esconde na caixa, e `getComputedStyle` dele continuaria
// respondendo o display próprio.
const MEDIR = `(() => {
  const estilo = (seletor) => {
    const el = document.querySelector(seletor);
    return el ? getComputedStyle(el) : null;
  };
  const caixa = (seletor) => {
    const el = document.querySelector(seletor);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width };
  };
  const main = estilo("main");
  const nota = estilo("main > .nota");
  return JSON.stringify({
    topo: estilo("header.topo")?.display,
    rodape: estilo("footer.rodape")?.display,
    main: main?.display,
    tabela: estilo("main > .tabela")?.display,
    corDoCorpo: estilo("body")?.color,
    mainPaddingRight: main?.paddingRight,
    mainMaxWidth: main?.maxWidth,
    mainCaixa: caixa("main"),
    dl: caixa("main dl"),
    nota: caixa("main > .nota"),
    notaFloat: nota?.float,
    larguraDaJanela: window.innerWidth,
  });
})()`;

test("mídia print no Chrome: topo e rodapé somem, o conteúdo fica e as cores são as claras", async () => {
  const aba = await abrirAba(PORTA);
  try {
    await abrirPagina(aba, "camara/proposicoes/14666/", 1280);
    const tela = JSON.parse(await avaliar(aba, MEDIR));
    assert.ok(
      tela.topo && tela.topo !== "none" && tela.rodape && tela.rodape !== "none",
      `premissa: na tela o topo e o rodapé aparecem: ${JSON.stringify(tela)}`,
    );
    await aba.enviar("Emulation.setEmulatedMedia", { media: "print" });
    const impresso = JSON.parse(await avaliar(aba, MEDIR));
    const dica = JSON.stringify(impresso);
    assert.equal(impresso.topo, "none", `topo escondido na impressão: ${dica}`);
    assert.equal(impresso.rodape, "none", `rodapé escondido na impressão: ${dica}`);
    assert.ok(impresso.main && impresso.main !== "none", `main continua visível: ${dica}`);
    assert.ok(
      impresso.tabela && impresso.tabela !== "none",
      `a tabela continua visível na impressão: ${dica}`,
    );
    assert.equal(impresso.corDoCorpo, "rgb(18, 18, 18)", `texto no token claro da impressão: ${dica}`);
  } finally {
    await aba.fechar();
  }
});

test("paisagem de A4: na tela a nota vai para a margem de 64rem, na mídia print fica numa coluna só", async () => {
  const aba = await abrirAba(PORTA);
  try {
    await abrirPagina(aba, "camara/proposicoes/14666/", LARGURA_PAISAGEM);
    const tela = JSON.parse(await avaliar(aba, MEDIR));
    console.log(`1047 px screen: ${JSON.stringify(tela)}`);
    assert.ok(tela.nota && tela.dl, `premissa: .nota e dl existem na tela: ${JSON.stringify(tela)}`);
    assert.equal(
      tela.notaFloat,
      "right",
      `premissa: a 1047 px na tela a margem de 64rem vale: ${JSON.stringify(tela)}`,
    );
    assert.ok(
      Math.abs(tela.nota.width - MARGEM) <= 1,
      `premissa: nota com 17rem na tela a 1047 px: ${JSON.stringify(tela)}`,
    );

    await aba.enviar("Emulation.setEmulatedMedia", { media: "print" });
    const impresso = JSON.parse(await avaliar(aba, MEDIR));
    console.log(`1047 px print: ${JSON.stringify(impresso)}`);
    const dica = JSON.stringify(impresso);
    assert.equal(
      impresso.larguraDaJanela,
      LARGURA_PAISAGEM,
      `a viewport continua com 1047 px na mídia print: ${dica}`,
    );
    assert.equal(impresso.main, "block", `na impressão main não vira flow-root: ${dica}`);
    assert.equal(impresso.mainPaddingRight, "16px", `na impressão main não reserva a margem: ${dica}`);
    assert.equal(impresso.mainMaxWidth, "672px", `na impressão main tem a coluna e o padding (42rem): ${dica}`);
    assert.ok(
      Math.abs(impresso.mainCaixa.width - 672) <= 1,
      `caixa de main com a coluna e o padding (42rem): ${dica}`,
    );
    assert.equal(impresso.notaFloat, "none", `na impressão a nota não flutua: ${dica}`);
    assert.ok(
      Math.abs(impresso.dl.width - COLUNA) <= 1,
      `coluna de texto com 40rem na impressão: ${dica}`,
    );
    assert.ok(
      Math.abs(impresso.nota.left - impresso.dl.left) <= 1,
      `nota alinhada à coluna na impressão: ${dica}`,
    );
    assert.ok(
      Math.abs(impresso.nota.width - impresso.dl.width) <= 1,
      `nota ocupa a coluna na impressão: ${dica}`,
    );
  } finally {
    await aba.fechar();
  }
});
