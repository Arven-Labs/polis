// Cabeçalho das tabelas estreitas de Contagem e Totais sem quebra no meio da palavra (P-22, Sessão
// 265). Achado da foto do Firefox (PR #1371): "Senadores" quebrava em "Senador/es" (375 px) e
// "Senado/res" (320 px) na tabela "Contagem por sigla" do Senado. O Chrome não tinha sido medido.
// Medido aqui no Chrome do runner, pelo CDP, nas votações semeadas `9100100-1` (Câmara) e `9100150`
// (Senado), a 375 e 320 px: nenhum `th` de `main > table.tabela` (as que NÃO são `.tabela-larga`)
// quebra NO MEIO DA PALAVRA (letra a letra por `Range.getClientRects`; quebra nos espaços não
// conta), e o documento não passa da janela. Os `th` são rótulos fixos nossos, sem palavra longa
// de dado, como na decisão do dono de 2026-12-19 para as `.tabela-larga` (Sessão 253).
//
// HIPÓTESE (não medida no Chrome quando escrita): o `th` das `.tabela` tem `overflow-wrap:
// anywhere` (`globals.css`, `.tabela th, .tabela td`), então a coluna encolhe e "Senadores" quebra;
// a rodada imprime o texto, as linhas, a largura da caixa e o `overflow-wrap` de cada `th`.
// Dado SINTÉTICO, Chrome apenas; Firefox (só por foto) e Safari não medidos. O job `ponta-a-ponta`
// não é exigido no ruleset.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9346;
const PAGINAS = ["camara/votacoes/9100100-1/", "senado/votacoes/9100150/"];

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
  const meioDaPalavra = (el) => {
    const achados = new Set();
    const percurso = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const r = document.createRange();
    for (let n = percurso.nextNode(); n; n = percurso.nextNode()) {
      const t = n.textContent;
      for (let i = 0; i < t.length - 1; i++) {
        if (/[\\s\\-–\\/]/.test(t[i]) || /[\\s\\-–\\/]/.test(t[i + 1])) continue;
        r.setStart(n, i);
        r.setEnd(n, i + 1);
        const a = r.getClientRects()[0];
        r.setStart(n, i + 1);
        r.setEnd(n, i + 2);
        const b = r.getClientRects()[0];
        if (a && b && Math.round(b.top) > Math.round(a.top)) achados.add(t.slice(0, i + 1) + "|" + t.slice(i + 1));
      }
    }
    return [...achados];
  };
  const tabelas = [...document.querySelectorAll("main > table.tabela:not(.tabela-larga)")];
  return JSON.stringify({
    tabelas: tabelas.map((t) => ({
      legenda: t.querySelector("caption")?.textContent ?? null,
      largura: Math.round(t.getBoundingClientRect().width),
      th: [...t.querySelectorAll("th")].map((th) => ({
        texto: th.textContent,
        linhas: linhas(th),
        largura: Math.round(th.getBoundingClientRect().width),
        overflowWrap: getComputedStyle(th).overflowWrap,
        meioDaPalavra: meioDaPalavra(th),
      })),
    })),
    larguraDoDocumento: document.documentElement.scrollWidth,
    larguraDaJanela: innerWidth,
  });
})()`;

for (const caminho of PAGINAS) {
  for (const largura of [375, 320]) {
    test(`${caminho} a ${largura} px nenhum cabeçalho das tabelas estreitas quebra no meio da palavra`, async () => {
      const aba = await abrirAba(PORTA);
      try {
        await abrirPagina(aba, caminho, largura, 1200);
        const m = JSON.parse(await avaliar(aba, MEDIR));
        console.log(`${caminho} ${largura} px:`, JSON.stringify(m));
        const textos = m.tabelas.flatMap((t) => t.th.map((th) => th.texto));
        assert.ok(
          textos.includes(caminho.startsWith("senado") ? "Senadores" : "Deputados"),
          `premissa: a tabela de contagem tem o cabeçalho esperado (vieram ${JSON.stringify(textos)})`,
        );
        const quebrados = m.tabelas.flatMap((t) =>
          t.th.filter((th) => th.meioDaPalavra.length > 0).map((th) => [t.legenda, th.texto, th.meioDaPalavra]),
        );
        assert.deepEqual(
          quebrados,
          [],
          `cabeçalho quebrado no meio da palavra a ${largura} px (legenda, texto, antes|depois): ${JSON.stringify(quebrados)}`,
        );
        assert.ok(
          m.larguraDoDocumento <= m.larguraDaJanela,
          `o documento (${m.larguraDoDocumento}) passou da janela (${m.larguraDaJanela}) a ${largura} px`,
        );
      } finally {
        await aba.fechar();
      }
    });
  }
}
