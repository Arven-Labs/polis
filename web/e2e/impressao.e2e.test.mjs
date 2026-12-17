// Folha de impressão mínima (P-28, Sessão 224): esconde topo e rodapé no `@media print`, mantendo
// conteúdo e atribuição. Medido no Chrome do runner pelo CDP com mídia print emulada; o teste
// estático (`web/tests/tabelas.test.mjs`) prova as declarações. Só Chrome; PDF real e Firefox/Safari
// não medidos. O job `ponta-a-ponta` não é exigido no ruleset.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9339;
let chrome;

before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

// Lê o `display` computado de topo, rodapé, main e tabela, a cor do body e a existência do
// formulário do tema (o botão mora no topo; não é lido à parte porque o pai `display: none` já o
// esconde na caixa, e `getComputedStyle` dele continuaria respondendo o display próprio).
const MEDIR = `(() => {
  const estilo = (seletor) => {
    const el = document.querySelector(seletor);
    return el ? getComputedStyle(el) : null;
  };
  return JSON.stringify({
    topo: estilo("header.topo")?.display,
    rodape: estilo("footer.rodape")?.display,
    main: estilo("main")?.display,
    tabela: estilo("main > .tabela")?.display,
    corDoCorpo: estilo("body")?.color,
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
