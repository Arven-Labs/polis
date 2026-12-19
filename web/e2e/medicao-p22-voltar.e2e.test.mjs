// MEDIÇÃO DESCARTÁVEL (P-22, Sessão 252): NÃO MESCLAR. Mede no Chrome do runner, com dado SINTÉTICO:
//  (1) o botão Voltar: da votação da Câmara, rolada, clica em "Ver tramitação", volta, e diz onde
//      a página reabre (caminho, rolagem, se veio do cache de ida e volta);
//  (2) se alguma das telas da Câmara transborda a largura de 375 px (largura do documento).
// Só imprime (`console.log` com o marcador MEDICAO_P22_*); as asserções só garantem a premissa de
// que cada passo aconteceu (a página certa, o link existe). Chrome apenas; sem Firefox nem Safari.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { abrirAba, abrirPagina, avaliar, dormir, iniciarChrome } from "./cdp.mjs";
import { TELAS } from "./telas.mjs";

const PORTA = 9350;
let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

async function esperar(aba, condicao, limiteMs = 10000) {
  const fim = Date.now() + limiteMs;
  while (Date.now() < fim) {
    if (await avaliar(aba, condicao)) return true;
    await dormir(100);
  }
  return false;
}

for (const largura of [375, 1440]) {
  test(`Voltar da tramitação para a votação a ${largura} px`, async () => {
    const aba = await abrirAba(PORTA);
    try {
      await abrirPagina(aba, "camara/votacoes/9000001-1/", largura, 400);
      const link = await avaliar(
        aba,
        `document.querySelector('ul.proposicoes a[href^="/camara/proposicoes/"]')?.getAttribute("href") ?? null`,
      );
      assert.match(link, /^\/camara\/proposicoes\/\d+\/$/, "premissa: a votação tem o link da tramitação");
      await avaliar(aba, `window.scrollTo(0, 300); 0`);
      await dormir(200);
      const antes = JSON.parse(
        await avaliar(
          aba,
          `JSON.stringify({ y: Math.round(scrollY), alturaDoDocumento: document.documentElement.scrollHeight })`,
        ),
      );
      assert.ok(antes.y > 0, `premissa: a página rolou (y=${antes.y}; altura ${antes.alturaDoDocumento})`);

      const carregou = aba.uma_vez("Page.loadEventFired");
      carregou.catch(() => {});
      await avaliar(aba, `document.querySelector('ul.proposicoes a[href^="/camara/proposicoes/"]').click(); 0`);
      await carregou;
      const naTramitacao = await avaliar(aba, `location.pathname`);
      assert.equal(naTramitacao, link, "premissa: o clique abriu a proposição");

      await avaliar(aba, `history.back(); 0`);
      const voltou = await esperar(aba, `location.pathname === "/camara/votacoes/9000001-1/"`);
      await dormir(500);
      const depois = JSON.parse(
        await avaliar(
          aba,
          `JSON.stringify({
            caminho: location.pathname,
            y: Math.round(scrollY),
            tipoDaNavegacao: performance.getEntriesByType("navigation")[0]?.type ?? null,
            titulo: document.querySelector("h1")?.textContent ?? null,
          })`,
        ),
      );
      console.log(
        "MEDICAO_P22_VOLTAR " + JSON.stringify({ largura, link, antes, voltou, depois }),
      );
      assert.equal(voltou, true, "o Voltar não devolveu à votação em 10 s");
    } finally {
      await aba.fechar();
    }
  });
}

test("transbordo horizontal a 375 px nas telas da Câmara", async () => {
  const linhas = [];
  for (const [caminho, altura] of TELAS.filter(([c]) => c.startsWith("camara/"))) {
    const aba = await abrirAba(PORTA);
    try {
      await abrirPagina(aba, caminho, 375, altura);
      const m = JSON.parse(
        await avaliar(
          aba,
          `JSON.stringify({
            larguraDaJanela: innerWidth,
            larguraDoDocumento: document.documentElement.scrollWidth,
            tabelas: [...document.querySelectorAll("table")].map((t) => Math.round(t.getBoundingClientRect().width)),
            regioesRolaveis: document.querySelectorAll(".rolagem").length,
          })`,
        ),
      );
      linhas.push({ caminho, ...m, transborda: m.larguraDoDocumento > m.larguraDaJanela });
    } finally {
      await aba.fechar();
    }
  }
  console.log("MEDICAO_P22_TRANSBORDO " + JSON.stringify(linhas));
  assert.equal(linhas.length, 9, "premissa: 9 telas da Câmara medidas");
});
