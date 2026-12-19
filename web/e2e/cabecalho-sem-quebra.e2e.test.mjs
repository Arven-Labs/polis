// Cabeçalho da tabela de tramitações sem quebra no meio da palavra (P-22, Sessão 253; decisão do
// dono de 2026-12-19: `overflow-wrap: normal` só nos `th` das `.tabela-larga`). Medido no Chrome do
// runner, pelo CDP, na proposição semeada 14666 (órgãos "MESA", "mesa" e "PLEN"): a 375 e a 320 px,
// cada `th` e cada sigla de órgão ocupa UMA linha (nenhum "Órg/ão", "ME/SA") e o documento não passa
// da janela. A medição é por linhas do texto (`Range.getClientRects`), não por altura: a altura
// depende do `line-height` herdado. Dado SINTÉTICO, tema escuro, Chrome apenas; Firefox e Safari
// não medidos. O job `ponta-a-ponta` não é exigido no ruleset.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9343;
let chrome;

before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

const MEDIR = `(async () => {
  await document.fonts.ready;
  const linhas = (el) => {
    const r = document.createRange();
    r.selectNodeContents(el);
    return new Set([...r.getClientRects()].map((c) => Math.round(c.top))).size;
  };
  const tabela = document.querySelector("main > table.tabela.tabela-larga");
  if (!tabela) return null;
  return JSON.stringify({
    cabecalhos: [...tabela.querySelectorAll("thead th")].map((th) => [th.textContent, linhas(th)]),
    orgaos: [...tabela.querySelectorAll("tbody td:nth-child(2)")].map((td) => [td.textContent, linhas(td)]),
    larguraDoDocumento: document.documentElement.scrollWidth,
    larguraDaJanela: innerWidth,
  });
})()`;

for (const largura of [375, 320]) {
  test(`a ${largura} px nenhum cabeçalho nem sigla de órgão quebra no meio da palavra`, async () => {
    const aba = await abrirAba(PORTA);
    try {
      await abrirPagina(aba, "camara/proposicoes/14666/", largura, 1200);
      const bruto = await avaliar(aba, MEDIR);
      assert.notEqual(bruto, null, "premissa: a proposição 14666 tem a tabela de tramitações");
      const m = JSON.parse(bruto);
      assert.deepEqual(
        m.cabecalhos.map(([texto]) => texto),
        ["Data e hora", "Órgão", "Descrição"],
        "premissa: os 3 cabeçalhos da tabela",
      );
      assert.ok(
        ["MESA", "mesa", "PLEN"].every((s) => m.orgaos.some(([texto]) => texto === s)),
        `premissa: a semente traz MESA, mesa e PLEN (veio ${JSON.stringify(m.orgaos)})`,
      );
      // "Data e hora" tem espaço: pode ficar em 2 linhas, mas não no meio de uma palavra; por isso
      // só "Órgão" e "Descrição" (uma palavra cada) e as siglas entram na asserção de 1 linha.
      const quebrados = [
        ...m.cabecalhos.filter(([t, n]) => t !== "Data e hora" && n !== 1),
        ...m.orgaos.filter(([, n]) => n !== 1),
      ];
      assert.deepEqual(quebrados, [], `quebram no meio da palavra a ${largura} px: ${JSON.stringify(m)}`);
      assert.ok(
        m.larguraDoDocumento <= m.larguraDaJanela,
        `o documento (${m.larguraDoDocumento}) passou da janela (${m.larguraDaJanela})`,
      );
    } finally {
      await aba.fechar();
    }
  });
}
