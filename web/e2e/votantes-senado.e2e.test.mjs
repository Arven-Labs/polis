// Tabela "Votos" da votação do Senado com 81 votantes (P-22, Sessão 260), medida NO NAVEGADOR
// (Chrome do runner, pelo CDP) a 375 e a 320 px. Gêmea do `votantes.e2e.test.mjs` (Câmara).
//
// A tela é a votação semeada `9100150` (`semear_parlamentares.py`): 81 senadores sintéticos, um voto
// cada. O 81 é o que a fonte traz por votação (`fontes/senado.md:155`); os 12 valores de voto são os
// da fonte nas votações não secretas (`fontes/senado.md:156`; a tela mostra "Atividade parlamentar
// (AP)", "Presente – Não registrou voto (P-NRV)" etc.); partidos "PART", "PARTLONGO" e "S/Partido"
// (vira "Sem partido") e UFs "RJ", "SP", "DF" são escolha minha.
//
// HIPÓTESE (a medição decide, não eu): o documento não passa da janela e "Nome", "Partido", "UF" e
// "Voto" ficam numa linha. A 1ª rodada imprime, por valor distinto, o número de linhas e a largura
// da caixa, e o CSS computado do `td`; se ela desmente a hipótese, a asserção sai e o achado vai
// para o PENDING (P-22), porque CSS ou texto visível é decisão do dono.
//
// Caracterização: a tela já existia, então não há rodada vermelha por asserção. Limites: só dado
// sintético e Chrome (Firefox e Safari não medidos); o job `ponta-a-ponta` não é exigido no ruleset.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9345;
const CAMINHO = "senado/votacoes/9100150/";
const VOTANTES = 81;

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
  const corpo = [...tabela.querySelectorAll("tbody tr")];
  const celula = (tr, c) => tr.querySelector("td:nth-child(" + c + ")");
  // Por valor distinto de cada coluna 2 a 4: [texto, nº de linhas, largura da caixa em px].
  const porValor = (c) => {
    const visto = new Map();
    for (const tr of corpo) {
      const td = celula(tr, c);
      if (!visto.has(td.textContent)) {
        visto.set(td.textContent, [td.textContent, linhas(td), Math.round(td.getBoundingClientRect().width)]);
      }
    }
    return [...visto.values()];
  };
  const td0 = getComputedStyle(corpo[0].querySelector("td"));
  return JSON.stringify({
    cabecalhos: [...tabela.querySelectorAll("thead th")].map((th) => [th.textContent, linhas(th)]),
    linhas: corpo.length,
    comLink: corpo.filter((tr) => tr.querySelector("td:nth-child(1) a")).length,
    partidos: porValor(2),
    ufs: porValor(3),
    votos: porValor(4),
    quebradas: corpo.flatMap((tr, i) =>
      [2, 3, 4]
        .map((c) => [i, c, linhas(celula(tr, c))])
        .filter(([, , n]) => n !== 1),
    ),
    nomeEmMaisDeUmaLinha: corpo.filter((tr) => linhas(celula(tr, 1)) > 1).length,
    larguraDosCabecalhos: [...tabela.querySelectorAll("thead th")].map((th) =>
      Math.round(th.getBoundingClientRect().width),
    ),
    tabela: {
      largura: Math.round(tabela.getBoundingClientRect().width),
      display: getComputedStyle(tabela).display,
      tableLayout: getComputedStyle(tabela).tableLayout,
    },
    td: { overflowWrap: td0.overflowWrap, whiteSpace: td0.whiteSpace, fonte: td0.fontSize },
    larguraDoDocumento: document.documentElement.scrollWidth,
    larguraDaJanela: innerWidth,
  });
})()`;

for (const largura of [375, 320]) {
  test(`a ${largura} px a tabela de ${VOTANTES} votantes do Senado não passa da janela e cabeçalho, partido, UF e voto ficam numa linha`, async () => {
    const aba = await abrirAba(PORTA);
    try {
      await abrirPagina(aba, CAMINHO, largura, 1200);
      const bruto = await avaliar(aba, MEDIR);
      assert.notEqual(bruto, null, "premissa: a votação 9100150 tem a tabela de votos");
      const m = JSON.parse(bruto);
      console.log(
        `senado ${largura} px:`,
        JSON.stringify({ ...m, quebradas: m.quebradas.slice(0, 5), totalQuebradas: m.quebradas.length }),
      );
      assert.equal(m.linhas, VOTANTES, `premissa: ${VOTANTES} votantes na tabela: ${m.linhas}`);
      assert.equal(m.comLink, VOTANTES, `premissa: todo nome é um link (tem perfil): ${m.comLink}`);
      assert.deepEqual(
        m.cabecalhos.map(([texto]) => texto),
        ["Nome", "Partido", "UF", "Voto"],
        "premissa: os 4 cabeçalhos da tabela",
      );
      assert.equal(m.votos.length, 12, `premissa: os 12 valores de voto da semente: ${m.votos.length}`);
      assert.deepEqual(
        m.partidos.map(([texto]) => texto).sort(),
        ["PART", "PARTLONGO", "Sem partido"],
        "premissa: os 3 partidos da semente",
      );
      const cabecalhosQuebrados = m.cabecalhos.filter(([, n]) => n !== 1);
      assert.deepEqual(
        cabecalhosQuebrados,
        [],
        `cabeçalho em mais de uma linha a ${largura} px: ${JSON.stringify(cabecalhosQuebrados)}`,
      );
      assert.deepEqual(
        m.quebradas,
        [],
        `célula de partido, UF ou voto em mais de uma linha a ${largura} px (linha, coluna, nº de linhas): ${JSON.stringify(m.quebradas.slice(0, 10))}`,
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
