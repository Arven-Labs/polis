// MEDIÇÃO DESCARTÁVEL (P-22, Sessão 255): NÃO MESCLAR. Nas telas semeadas por `semear_parlamentares.py`
// que TÊM tabela de Votantes (`camara/votacoes/9100001-1/` e `senado/votacoes/9100101/`), a 375 e a
// 320 px: imprime as `.tabela-larga`, as linhas de cada `th` e se o documento passa da janela.
// Só imprime (MEDICAO_P22_VOTANTES). Dado SINTÉTICO, Chrome do runner, n = 1.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9353;
let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

const TELAS_DE_VOTANTES = ["camara/votacoes/9100001-1/", "senado/votacoes/9100101/"];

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
      celulas: [...t.querySelectorAll("tbody tr:first-child td")].map((td) => [td.textContent, linhas(td)]),
    })),
    larguraDoDocumento: document.documentElement.scrollWidth,
    larguraDaJanela: innerWidth,
  });
})()`;

test("tabelas de Votantes a 375 e a 320 px", async () => {
  const linhas = [];
  for (const largura of [375, 320]) {
    for (const caminho of TELAS_DE_VOTANTES) {
      const aba = await abrirAba(PORTA);
      try {
        await abrirPagina(aba, caminho, largura, 1500);
        linhas.push({ largura, caminho, ...JSON.parse(await avaliar(aba, MEDIR)) });
      } finally {
        await aba.fechar();
      }
    }
  }
  console.log("MEDICAO_P22_VOTANTES " + JSON.stringify(linhas));
  assert.equal(linhas.length, 4, "premissa: 2 telas × 2 larguras");
  assert.ok(
    linhas.every((l) => l.tabelasLargas.length === 1),
    "premissa: cada tela tem 1 tabela larga (a de Votantes)",
  );
});
