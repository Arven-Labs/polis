// Movimento medido NO NAVEGADOR (P-28 (8), fatia 5 da identidade "Negativo", ADR 0014, decisão 4):
// o Chrome do runner (o mesmo das fotos), pelo CDP (`cdp.mjs`, sem dependência nova), diz se a
// transição entre documentos (`@view-transition`, que no CSS mora DENTRO de
// `@media (prefers-reduced-motion: no-preference)`) dispara:
//  - ao clicar num link comum da barra e no botão de tema (POST + 303): `pagereveal` traz
//    `event.viewTransition`;
//  - NÃO dispara com `prefers-reduced-motion: reduce` (é isto que prova a decisão 4: o teste de CSS
//    só lê a declaração);
//  - ao clicar num link do conteúdo (aqui, "Ver tramitação" da votação da Câmara, um `<a>`): troca de
//    documento e a transição dispara com `no-preference`, não com `reduce`. Era um `next/link`,
//    que não varria (Sessão 214); só ESTE dos 5 links trocados é clicado, os outros 4 só pelo teste
//    estático `web/tests/sem-next-link.test.mjs`.
// `pagereveal` só diz que a transição existe; que ela ANIMA (clip-path) e como fica a 60 fps só o
// dono vê. Chrome apenas (sem Firefox nem Safari). Os testes de link da barra e de tema são de
// caracterização (sem rodada vermelha por asserção); os do link do conteúdo tiveram rodada vermelha.
// O job `ponta-a-ponta` não é exigido no ruleset.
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

const LINK_DA_BARRA = `document.querySelector('.topo nav a[href="/senado/processos/"]').click()`;
const BOTAO_DE_TEMA = `document.querySelector(".topo nav button").click()`;

// Abre `caminho` numa aba nova com o `pagereveal` registrado ANTES de a página existir, e com
// `reduzir` ligando ou não o pedido de menos movimento. Devolve a aba e o que `pagereveal` guardou.
async function abrir(caminho, reduzir) {
  const aba = await abrirAba(PORTA);
  await definirTema(aba, "escuro");
  await aba.enviar("Page.enable");
  await aba.enviar("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-reduced-motion", value: reduzir ? "reduce" : "no-preference" }],
  });
  await aba.enviar("Page.addScriptToEvaluateOnNewDocument", {
    source: `addEventListener("pagereveal", (e) => {
      sessionStorage.setItem("reveal", JSON.stringify({ vt: e.viewTransition != null }));
    });`,
  });
  await abrirPagina(aba, caminho, 1440);
  return aba;
}

// Clica (`acao`) e espera a página NOVA carregar. Devolve o que o `pagereveal` dela guardou, a URL e
// a preferência de movimento que o navegador viu (a premissa do cenário).
async function clicar(aba, acao) {
  const carregou = aba.uma_vez("Page.loadEventFired");
  carregou.catch(() => {});
  await avaliar(aba, `sessionStorage.removeItem("reveal"); ${acao}`);
  await carregou;
  await dormir(300);
  return JSON.parse(
    await avaliar(
      aba,
      `JSON.stringify({
        caminho: location.pathname,
        reveal: JSON.parse(sessionStorage.getItem("reveal") ?? "null"),
        semMovimento: matchMedia("(prefers-reduced-motion: no-preference)").matches,
      })`,
    ),
  );
}

for (const [nome, acao, caminhoFinal] of [
  ["clicar num link da barra", LINK_DA_BARRA, "/senado/processos/"],
  ["clicar no botão de tema (POST + 303)", BOTAO_DE_TEMA, "/camara/proposicoes/"],
]) {
  test(`${nome}: há transição com no-preference e NÃO há com reduce`, async () => {
    const resultados = {};
    for (const reduzir of [false, true]) {
      const aba = await abrir("camara/proposicoes/", reduzir);
      try {
        resultados[reduzir ? "reduce" : "no-preference"] = await clicar(aba, acao);
      } finally {
        await aba.fechar();
      }
    }
    const dica = JSON.stringify(resultados);
    for (const [modo, r] of Object.entries(resultados)) {
      assert.equal(r.caminho, caminhoFinal, `${modo}: a navegação terminou na tela esperada: ${dica}`);
      assert.equal(r.semMovimento, modo === "no-preference", `${modo}: premissa da emulação: ${dica}`);
    }
    assert.deepEqual(resultados["no-preference"].reveal, { vt: true }, dica);
    assert.deepEqual(resultados.reduce.reveal, { vt: false }, dica);
  });
}

// Link de dentro do conteúdo: a votação semeada `9000001-1` não tem votos, então o seletor acha o
// "Ver tramitação" (para `/camara/proposicoes/14666/`), um `<a>` comum que troca de documento, então
// a transição dispara com `no-preference` e não com `reduce`. Antes era um `next/link`, que navega
// no cliente (sem trocar de documento) e não varria (`mesmoDocumento` verdadeiro e `reveal` nulo,
// medido na Sessão 214, run 49445171506).
for (const reduzir of [false, true]) {
  test(`clicar num link do conteúdo da votação (${reduzir ? "reduce" : "no-preference"}): troca de documento e ${reduzir ? "sem" : "com"} transição`, async () => {
    const aba = await abrir("camara/votacoes/9000001-1/", reduzir);
    try {
      const alvo = `document.querySelector('main a[href^="/deputados/"], main a[href^="/camara/proposicoes/"]')`;
      assert.ok(await avaliar(aba, `${alvo} !== null`), "premissa: a votação semeada tem um link para deputado ou proposição");
      const antes = await avaliar(aba, "location.pathname");
      const destino = await avaliar(aba, `new URL(${alvo}.href).pathname`);
      await avaliar(aba, `window.__mesmoDocumento = true; sessionStorage.removeItem("reveal"); ${alvo}.click()`);
      // Espera pelo CAMINHO, não pelo evento `load`: num `next/link` (navegação no cliente) o `load`
      // nunca vem, e o teste cairia por tempo em vez de pela asserção `mesmoDocumento`.
      let depois = antes;
      for (let i = 0; i < 40 && depois === antes; i++) {
        await dormir(250);
        // Durante a troca de documento o contexto some e o `Runtime.evaluate` pode lançar: segue.
        depois = await avaliar(aba, "location.pathname").catch(() => antes);
      }
      await dormir(500);
      const estado = JSON.parse(
        await avaliar(
          aba,
          `JSON.stringify({
            caminho: location.pathname,
            mesmoDocumento: window.__mesmoDocumento === true,
            reveal: JSON.parse(sessionStorage.getItem("reveal") ?? "null"),
            semMovimento: matchMedia("(prefers-reduced-motion: no-preference)").matches,
          })`,
        ),
      );
      const dica = JSON.stringify({ antes, ...estado });
      assert.equal(estado.caminho, destino, `a navegação foi para o href do link: ${dica} destino=${destino}`);
      assert.notEqual(estado.caminho, antes, `a navegação ocorreu: ${dica}`);
      assert.equal(estado.semMovimento, !reduzir, `premissa da emulação: ${dica}`);
      assert.equal(estado.mesmoDocumento, false, `o clique trocou de documento: ${dica}`);
      assert.deepEqual(estado.reveal, { vt: !reduzir }, dica);
    } finally {
      await aba.fechar();
    }
  });
}
