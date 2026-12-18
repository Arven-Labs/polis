// MEDIÇÃO DESCARTÁVEL (P-28, Sessão 238; PR mut/medicao-p28-tabelas-print, NÃO MESCLAR).
// Mede no Chrome do runner (CDP) as larguras das tabelas que a Sessão 229/231 deixou como
// "leitura de CSS, não medido": (1) em mídia print a 1047 px (A4 paisagem, 1 cm de margem) e a
// 718 px (A4 retrato, mesmo 1 cm), se `.tabela-larga`/`.rolagem` caberem na coluna de 40rem
// (main 672 px = 640 de conteúdo) e quantas colunas ficam fora da caixa de cada tabela/região;
// (2) em tela a 1440 px, a largura das três tabelas dentro de `.rolagem` (deputado, senador e
// Votações do processo), que também não tinham sido medidas com dado sintético.
// Só mede: as asserções são premissas do cenário (página, mídia, tabela presente, coluna de 40rem
// na impressão); o resultado sai no `console.log("MEDICAO_P28_TABELAS ...")`.
// Limites: Chrome headless do runner, dado sintético, mídia print emulada (não é PDF real),
// Firefox/Safari/browser do dono não medidos; o job `ponta-a-ponta` não é exigido no ruleset.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, dormir, iniciarChrome } from "./cdp.mjs";

const PORTA = 9343;
const LARGURA_PAISAGEM = 1047;
const LARGURA_RETRATO = 718;
const COLUNA_TOTAL = 672; // 40rem de conteúdo + 2rem de padding de main
const ECRAS = [
  { midia: "screen", largura: 1440 },
  { midia: "print", largura: LARGURA_PAISAGEM },
  { midia: "print", largura: LARGURA_RETRATO },
];
const CENARIOS = [
  {
    caminho: "camara/proposicoes/14669/",
    nome: "proposição 14669 (98 tramitações, .tabela-larga fora de .rolagem)",
    tabelaLargaFora: true,
    rolagem: false,
  },
  {
    caminho: "deputados/57-9100001/",
    nome: "deputado 57-9100001 (votos em .rolagem)",
    tabelaLargaFora: false,
    rolagem: true,
  },
  {
    caminho: "senado/senadores/9100002/",
    nome: "senador 9100002 (votos em .rolagem)",
    tabelaLargaFora: false,
    rolagem: true,
  },
  {
    caminho: "senado/processos/9100003/",
    nome: "processo 9100003 (Informes fora e Votações em .rolagem)",
    tabelaLargaFora: true,
    rolagem: true,
    informesEVotacoes: true,
  },
];

let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

const MEDIR = `(async () => {
  await document.fonts.ready;
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  const caixa = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { left: r.left, right: r.right, width: r.width };
  };
  const main = document.querySelector("main");
  if (!main) return JSON.stringify({ semMain: true });
  const estiloMain = getComputedStyle(main);
  const caixaMain = caixa(main);
  const padL = parseFloat(estiloMain.paddingLeft);
  const padR = parseFloat(estiloMain.paddingRight);
  const conteudoMain = {
    left: caixaMain.left + padL,
    right: caixaMain.right - padR,
    width: caixaMain.width - padL - padR,
  };
  const tabelas = [...document.querySelectorAll("main table.tabela")].map((t) => {
    const regiao = t.closest(".rolagem");
    const caixaRegiao = caixa(regiao);
    const limite = caixaRegiao ?? conteudoMain;
    const ths = [...t.querySelectorAll("thead th")].map((th) => ({
      texto: th.textContent.trim(),
      caixa: caixa(th),
    }));
    const td0 = t.querySelector("tbody td");
    return {
      legenda: t.querySelector("caption")?.textContent.trim() ?? null,
      classe: t.className,
      display: getComputedStyle(t).display,
      caixa: caixa(t),
      overflowWrapCelula: td0 ? getComputedStyle(td0).overflowWrap : null,
      dentroDeRolagem: !!regiao,
      regiao: regiao
        ? {
            caixa: caixaRegiao,
            clientWidth: regiao.clientWidth,
            scrollWidth: regiao.scrollWidth,
            overflowX: getComputedStyle(regiao).overflowX,
          }
        : null,
      limite,
      cabecalhos: ths,
      colunasForaDoLimite: ths
        .filter((c) => c.caixa.right > limite.right + 0.5)
        .map((c) => ({
          texto: c.texto,
          right: c.caixa.right,
          excesso: c.caixa.right - limite.right,
        })),
    };
  });
  return JSON.stringify({
    media: matchMedia("print").matches ? "print" : "screen",
    janela: window.innerWidth,
    main: {
      caixa: caixaMain,
      maxWidth: estiloMain.maxWidth,
      padding: estiloMain.padding,
      display: estiloMain.display,
    },
    mainConteudo: conteudoMain,
    scrollWidthDaPagina: document.documentElement.scrollWidth,
    clientWidthDaPagina: document.documentElement.clientWidth,
    tabelas,
  });
})()`;

async function medir(caminho, midia, largura) {
  const aba = await abrirAba(PORTA);
  try {
    await abrirPagina(aba, caminho, largura);
    if (midia === "print") {
      await aba.enviar("Emulation.setEmulatedMedia", { media: "print" });
      await dormir(100);
    }
    return JSON.parse(await avaliar(aba, MEDIR));
  } finally {
    await aba.fechar();
  }
}

for (const cenario of CENARIOS) {
  test(`${cenario.nome}: mede tabelas em tela 1440 e impressão 1047/718`, async () => {
    for (const { midia, largura } of ECRAS) {
      const m = await medir(cenario.caminho, midia, largura);
      console.log(
        "MEDICAO_P28_TABELAS " +
          JSON.stringify({ caminho: cenario.caminho, midia, largura, ...m }),
      );
      const dica = JSON.stringify(m);
      assert.ok(!m.semMain, `premissa: a página tem main: ${dica}`);
      assert.equal(m.media, midia, `premissa: a mídia emulada é ${midia}: ${dica}`);
      assert.equal(m.janela, largura, `premissa: a janela tem ${largura} px: ${dica}`);
      assert.ok(m.tabelas.length >= 1, `premissa: a página tem ao menos uma tabela: ${dica}`);
      if (cenario.tabelaLargaFora) {
        assert.ok(
          m.tabelas.some((t) => !t.dentroDeRolagem && t.classe.includes("tabela-larga")),
          `premissa: há uma .tabela-larga fora de .rolagem: ${dica}`,
        );
      }
      if (cenario.rolagem) {
        assert.ok(
          m.tabelas.some((t) => t.dentroDeRolagem),
          `premissa: há uma tabela dentro de .rolagem: ${dica}`,
        );
      }
      if (cenario.informesEVotacoes) {
        const legendas = m.tabelas.map((t) => t.legenda);
        assert.ok(
          legendas.includes("Informes") && legendas.includes("Votações"),
          `premissa: as tabelas Informes e Votações existem: ${dica}`,
        );
      }
      if (midia === "print") {
        assert.equal(m.main.maxWidth, "672px", `premissa: na impressão main fica em 40rem + 2rem: ${dica}`);
        assert.equal(m.main.display, "block", `premissa: na impressão main não vira flow-root: ${dica}`);
        assert.ok(
          Math.abs(m.main.caixa.width - COLUNA_TOTAL) <= 1,
          `premissa: caixa de main com 672 px na impressão: ${dica}`,
        );
      }
    }
  });
}
