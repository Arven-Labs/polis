// Tabela "Votos" da votação da Câmara com MUITOS votantes (P-22, Sessão 258), medida NO NAVEGADOR
// (Chrome do runner, pelo CDP) a 375 e a 320 px: o documento não passa da janela e os cabeçalhos
// ("Nome", "Partido", "Voto") ficam em UMA linha, e as células de partido e de voto também (sem
// quebra no meio da palavra: "Abstenção", "Obstrução", "PARTLONGO"). A medição é por linhas do
// texto (`Range.getClientRects`), não por altura.
//
// DECISÃO DO DONO (2026-12-19, PENDING P-22): `overflow-wrap: normal` nas colunas Partido e Voto
// desta tabela (classe `palavra-inteira`, `globals.css`). Antes dela, nas mesmas medidas (PR #1347),
// essas células quebravam em 2 linhas no meio da palavra (`td` com `overflow-wrap: anywhere`,
// coluna de 74 px a 375 px e 65 px a 320 px).
//
// A tela é a votação semeada `9100100-1` (`semear_parlamentares.py`): 513 deputados sintéticos, um
// voto cada, partidos "PART" e "PARTLONGO" e os 4 votos ("Sim", "Não", "Abstenção", "Obstrução"). O
// 513 é o número de deputados em exercício medido em `fontes/camara.md`, usado aqui como TETO
// escolhido por mim: o máximo real de votos por votação NÃO foi medido (o ADR 0031 dá 57.855 votos
// em 170 votações, média ~340). O nome ("Deputado Sintético 001 do CI") pode quebrar nos espaços e
// não entra na asserção de uma linha.
//
// Caracterização: a tela já existia, então não há rodada vermelha; a prova é a tabela de mutações.
// Limites: só dado sintético e Chrome (Firefox e Safari não medidos); o CSS do runner (tema escuro
// por padrão do headless) não é o do navegador do dono; o job `ponta-a-ponta` não é exigido no
// ruleset, então um vermelho aqui não bloqueia o merge.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9344;
const CAMINHO = "camara/votacoes/9100100-1/";
const VOTANTES = 513;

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
  const tabela = document.querySelector("table#votos");
  if (!tabela) return null;
  const corpo = [...tabela.querySelectorAll("tbody tr")];
  return JSON.stringify({
    cabecalhos: [...tabela.querySelectorAll("thead th")].map((th) => [th.textContent, linhas(th)]),
    linhas: corpo.length,
    comLink: corpo.filter((tr) => tr.querySelector("td:nth-child(1) a")).length,
    votos: [...new Set(corpo.map((tr) => tr.querySelector("td:nth-child(3)").textContent))].sort(),
    partidos: [...new Set(corpo.map((tr) => tr.querySelector("td:nth-child(2)").textContent))].sort(),
    quebradas: corpo.flatMap((tr, i) =>
      [2, 3]
        .map((c) => [i, c, linhas(tr.querySelector("td:nth-child(" + c + ")"))])
        .filter(([, , n]) => n !== 1),
    ),
    nomeEmDuasLinhas: corpo.filter((tr) => linhas(tr.querySelector("td:nth-child(1)")) > 1).length,
    // Diagnóstico (valor observado, não asserção): onde a quebra acontece e qual é a caixa.
    diagnostico: {
      celulasQuebradas: corpo.slice(0, 12).flatMap((tr) =>
        [1, 2, 3].map((c) => {
          const td = tr.querySelector("td:nth-child(" + c + ")");
          return [c, td.textContent, linhas(td), Math.round(td.getBoundingClientRect().width)];
        }),
      ),
      larguraDosCabecalhos: [...tabela.querySelectorAll("thead th")].map((th) =>
        Math.round(th.getBoundingClientRect().width),
      ),
      tabela: {
        largura: Math.round(tabela.getBoundingClientRect().width),
        display: getComputedStyle(tabela).display,
        tableLayout: getComputedStyle(tabela).tableLayout,
      },
      pai: {
        tag: tabela.parentElement.tagName + "." + tabela.parentElement.className,
        clientWidth: tabela.parentElement.clientWidth,
        scrollWidth: tabela.parentElement.scrollWidth,
        overflowX: getComputedStyle(tabela.parentElement).overflowX,
      },
      td: {
        overflowWrap: getComputedStyle(corpo[0].querySelector("td")).overflowWrap,
        wordBreak: getComputedStyle(corpo[0].querySelector("td")).wordBreak,
        whiteSpace: getComputedStyle(corpo[0].querySelector("td")).whiteSpace,
        paddingEsq: getComputedStyle(corpo[0].querySelector("td")).paddingLeft,
        fonte: getComputedStyle(corpo[0].querySelector("td")).fontSize,
      },
    },
    larguraDoDocumento: document.documentElement.scrollWidth,
    larguraDaJanela: innerWidth,
  });
})()`;

for (const largura of [375, 320]) {
  test(`a ${largura} px a tabela de ${VOTANTES} votantes não passa da janela e cabeçalho, partido e voto ficam numa linha`, async () => {
    const aba = await abrirAba(PORTA);
    try {
      await abrirPagina(aba, CAMINHO, largura, 1200);
      const bruto = await avaliar(aba, MEDIR);
      assert.notEqual(bruto, null, "premissa: a votação 9100100-1 tem a tabela de votos");
      const m = JSON.parse(bruto);
      console.log(
        `${largura} px:`,
        JSON.stringify({ ...m, quebradas: m.quebradas.slice(0, 5), total: m.quebradas.length }),
      );
      assert.equal(m.linhas, VOTANTES, `premissa: ${VOTANTES} votantes na tabela: ${m.linhas}`);
      assert.equal(m.comLink, VOTANTES, `premissa: todo nome é um link (tem perfil): ${m.comLink}`);
      assert.deepEqual(
        m.cabecalhos.map(([texto]) => texto),
        ["Nome", "Partido", "Voto"],
        "premissa: os 3 cabeçalhos da tabela",
      );
      assert.deepEqual(
        m.votos,
        ["Abstenção", "Não", "Obstrução", "Sim"],
        "premissa: os 4 votos da semente aparecem",
      );
      assert.deepEqual(
        m.partidos,
        ["PART", "REPUBLICANOS", "SOLIDARIEDADE"],
        "premissa: os 3 partidos da semente (2 siglas reais longas)",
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
        `célula de partido (coluna 2) ou de voto (coluna 3) em mais de uma linha a ${largura} px (linha, coluna, nº de linhas): ${JSON.stringify(m.quebradas.slice(0, 10))}`,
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
