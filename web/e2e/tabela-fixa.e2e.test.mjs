// Cabeçalho fixo da tabela (P-28, Sessão 224), medido no Chrome do runner pelo CDP na proposição
// 14669 (98 tramitações): depois de rolar a página, o `th` do `thead` continua no topo da janela
// enquanto o topo da tabela já saiu para cima. Só as tabelas fora de `.rolagem` recebem o sticky
// (o `overflow-x` da região vira contêiner de rolagem e prende o sticky); limite escrito no CSS e
// em `web/tests/tabelas.test.mjs`. Chrome apenas; Firefox/Safari não medidos. O job `ponta-a-ponta`
// não é exigido no ruleset.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9340;
let chrome;

before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

const MEDIR = `(async () => {
  await document.fonts.ready;
  const tabela = document.querySelector("main > table.tabela");
  if (!tabela) return null;
  const th = tabela.querySelector("thead th");
  if (!th) return null;
  const antes = {
    tabela: tabela.getBoundingClientRect().top,
    th: th.getBoundingClientRect().top,
  };
  window.scrollTo(0, window.scrollY + antes.tabela + 600);
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  return JSON.stringify({
    antes,
    depois: {
      tabela: tabela.getBoundingClientRect().top,
      th: th.getBoundingClientRect().top,
    },
    rolagem: window.scrollY,
    posicao: getComputedStyle(th).position,
  });
})()`;

test("ao rolar a proposição com 98 tramitações, o th da tabela fica fixo no topo da janela", async () => {
  const aba = await abrirAba(PORTA);
  try {
    await abrirPagina(aba, "camara/proposicoes/14669/", 1440);
    const m = JSON.parse(await avaliar(aba, MEDIR));
    const dica = JSON.stringify(m);
    assert.ok(m, `premissa: a tabela com thead existe na tela: ${dica}`);
    assert.ok(m.antes.tabela > 200, `premissa: a tabela começa abaixo do topo: ${dica}`);
    assert.ok(m.rolagem > 600, `premissa: a página rolou: ${dica}`);
    assert.ok(m.depois.tabela < -100, `o topo da tabela saiu para cima: ${dica}`);
    assert.equal(m.posicao, "sticky", `o th computa position: sticky: ${dica}`);
    assert.ok(Math.abs(m.depois.th) <= 1, `o th fica no topo da janela (top: 0): ${dica}`);
  } finally {
    await aba.fechar();
  }
});
