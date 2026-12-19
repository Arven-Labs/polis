// MEDIÇÃO DESCARTÁVEL (P-22, Sessão 254): NÃO MESCLAR. Nas 12 telas semeadas, a 375 e a 320 px, conta
// as `.tabela-larga`, diz em quantas linhas cada `th` fica e se o documento passa da janela.
// Só imprime (MEDICAO_P22_TABELAS_LARGAS). Dado SINTÉTICO, Chrome do runner, n = 1.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";
import { TELAS } from "./telas.mjs";

const PORTA = 9352;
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
  return JSON.stringify({
    tabelasLargas: [...document.querySelectorAll("table.tabela-larga")].map((t) => ({
      legenda: t.querySelector("caption")?.textContent ?? null,
      cabecalhos: [...t.querySelectorAll("thead th")].map((th) => [th.textContent, linhas(th)]),
    })),
    larguraDoDocumento: document.documentElement.scrollWidth,
    larguraDaJanela: innerWidth,
  });
})()`;

test("tabelas largas das telas semeadas a 375 e a 320 px", async () => {
  const linhas = [];
  for (const largura of [375, 320]) {
    for (const [caminho, altura] of TELAS) {
      const aba = await abrirAba(PORTA);
      try {
        await abrirPagina(aba, caminho, largura, altura);
        linhas.push({ largura, caminho, ...JSON.parse(await avaliar(aba, MEDIR)) });
      } finally {
        await aba.fechar();
      }
    }
  }
  console.log("MEDICAO_P22_TABELAS_LARGAS " + JSON.stringify(linhas));
  assert.equal(linhas.length, 24, "premissa: 12 telas × 2 larguras");
});
