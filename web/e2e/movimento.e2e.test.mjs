// MEDIÇÃO DESCARTÁVEL (P-28 (8), fatia 5, etapa 0; NÃO MESCLAR): a transição entre documentos
// (`@view-transition { navigation: auto }`) dispara (a) ao clicar num link e (b) no botão de tema,
// que faz POST e recebe 303? `pagereveal` traz `event.viewTransition` quando a transição existe.
// O teste termina com `assert.fail` carregando a tabela (job vermelho de propósito: o log do
// `node --test` não mostra a saída de um teste verde).
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { abrirAba, abrirPagina, avaliar, definirTema, dormir, iniciarChrome } from "./cdp.mjs";

const PORTA = 9336;
let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

const LER = `JSON.stringify({
  url: location.href,
  tema: document.documentElement.dataset.tema,
  reveal: sessionStorage.getItem("reveal"),
  regra: [...document.styleSheets].flatMap((s) => [...s.cssRules]).some((r) => r.cssText.includes("view-transition")),
  reduzido: matchMedia("(prefers-reduced-motion: no-preference)").matches,
})`;

async function depoisDe(aba, acao) {
  const carregou = aba.uma_vez("Page.loadEventFired");
  carregou.catch(() => {});
  await avaliar(aba, acao);
  await carregou;
  await dormir(500);
  return JSON.parse(await avaliar(aba, LER));
}

test("medição: o pagereveal traz viewTransition no clique de link e no botão de tema", async () => {
  const aba = await abrirAba(PORTA);
  try {
    await definirTema(aba, "escuro");
    await aba.enviar("Page.enable");
    await aba.enviar("Page.addScriptToEvaluateOnNewDocument", {
      source: `addEventListener("pagereveal", (e) => {
        sessionStorage.setItem("reveal", JSON.stringify({ vt: e.viewTransition != null, url: location.href }));
      });`,
    });
    await abrirPagina(aba, "camara/proposicoes/", 1440);
    const carga = JSON.parse(await avaliar(aba, LER));
    const link = await depoisDe(aba, `document.querySelector('.topo nav a[href="/senado/processos/"]').click()`);
    const botao = await depoisDe(
      aba,
      `sessionStorage.removeItem("reveal"); document.querySelector(".topo nav button").click()`,
    );
    assert.fail(
      `MEDIÇÃO (falha de propósito)\ncarga: ${JSON.stringify(carga)}\nlink: ${JSON.stringify(link)}\nbotão: ${JSON.stringify(botao)}`,
    );
  } finally {
    await aba.fechar();
  }
});
