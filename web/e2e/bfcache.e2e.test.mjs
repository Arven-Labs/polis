// MEDIÇÃO DESCARTÁVEL (P-28, Sessão 236; PR mut/medicao-p28-bfcache, NÃO MESCLAR).
// Mede a hipótese não medida na Sessão 216 (ADR 0014, item 7; PENDING P-28): sem `next/link`
// (os 5 links do conteúdo viraram `<a>`), clicar num link do conteúdo troca de documento; ao
// voltar com o botão do navegador, o Chrome do runner restaura a votação do bfcache (mesmo
// documento, sem recarregar) ou recarrega a página inteira, e quanto isso custa (tempo de
// parede, requisições de rede, Navigation Timing).
// O clique é em "Ver tramitação" (votação 9000001-1 -> proposição 14666, um `<a>` comum).
// Só mede: as asserções são as premissas do cenário; o resultado sai no `console.log`.
// Limites: Chrome headless do runner, dado sintético, uma navegação; não mede Firefox/Safari,
// o browser do dono, nem o custo do prefetch (já é fato que `<a>` não faz o prefetch do
// `next/link`). O job `ponta-a-ponta` não é exigido no ruleset.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { FRONT_BASE, abrirAba, abrirPagina, avaliar, dormir, iniciarChrome } from "./cdp.mjs";

const PORTA = 9343;
const CAMINHO_A = "camara/votacoes/9000001-1/";
const CAMINHO_B_ESPERADO = "/camara/proposicoes/14666/";

let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

const NAVEGACAO = `(() => {
  const n = performance.getEntriesByType("navigation")[0];
  return n
    ? {
        type: n.type,
        duration: n.duration,
        transferSize: n.transferSize,
        encodedBodySize: n.encodedBodySize,
        decodedBodySize: n.decodedBodySize,
        responseStatus: n.responseStatus,
      }
    : null;
})()`;

const ESTADO = `JSON.stringify({
  caminho: location.pathname,
  pronto: document.readyState,
  timeOrigin: performance.timeOrigin,
  performanceNow: performance.now(),
  recursos: performance.getEntriesByType("resource").length,
  nav: ${NAVEGACAO},
  bf: window.__bf ?? null,
  pageshow: window.__pageshow ?? null,
})`;

test("voltar da proposição para a votação: mede bfcache e recarga (medição descartável)", async () => {
  const respostaA = await fetch(`${FRONT_BASE}/${CAMINHO_A}`);
  await respostaA.arrayBuffer();
  const cabecalhoA = { status: respostaA.status, cacheControl: respostaA.headers.get("cache-control") };
  const respostaB = await fetch(`${FRONT_BASE}${CAMINHO_B_ESPERADO}`);
  await respostaB.arrayBuffer();
  const cabecalhoB = { status: respostaB.status, cacheControl: respostaB.headers.get("cache-control") };

  const aba = await abrirAba(PORTA);
  try {
    await abrirPagina(aba, CAMINHO_A, 1440, 800);
    const antes = JSON.parse(
      await avaliar(
        aba,
        `JSON.stringify({
          caminho: location.pathname,
          timeOrigin: performance.timeOrigin,
          recursos: performance.getEntriesByType("resource").length,
          nav: ${NAVEGACAO},
          link: (() => {
            const a = document.querySelector('main a[href^="/camara/proposicoes/"]');
            return a ? { href: a.getAttribute("href"), texto: a.textContent.trim() } : null;
          })(),
        })`,
      ),
    );
    assert.equal(antes.caminho, `/${CAMINHO_A}`, `premissa: a página A abriu: ${JSON.stringify(antes)}`);
    assert.ok(antes.link, "premissa: a votação semeada tem o link 'Ver tramitação' para a proposição");

    await avaliar(
      aba,
      `(() => {
        window.__bf = {
          marca: "A",
          timeOrigin: performance.timeOrigin,
          recursos: performance.getEntriesByType("resource").length,
        };
        window.__pageshow = null;
        addEventListener("pageshow", (e) => {
          window.__pageshow = { persisted: e.persisted, tempo: performance.now() };
        });
        return true;
      })()`,
    );

    const carregouB = aba.uma_vez("Page.loadEventFired");
    carregouB.catch(() => {});
    await avaliar(aba, `document.querySelector('main a[href^="/camara/proposicoes/"]').click()`);
    await carregouB;
    await dormir(500);
    const depoisDoClique = JSON.parse(await avaliar(aba, ESTADO));
    assert.equal(
      depoisDoClique.caminho,
      CAMINHO_B_ESPERADO,
      `premissa: o clique foi para a proposição: ${JSON.stringify(depoisDoClique)}`,
    );
    assert.equal(depoisDoClique.bf, null, "premissa: o clique trocou de documento (o marcador de A sumiu)");

    await aba.enviar("Network.enable");
    let gravando = false;
    const requisicoes = [];
    const eventos = [];
    aba.ao("Network.requestWillBeSent", (p) => {
      if (gravando) requisicoes.push({ url: p.request.url, tipo: p.type ?? null });
    });
    aba.ao("Page.backForwardCacheNotUsed", (p) => {
      eventos.push({
        tipo: "backForwardCacheNotUsed",
        frameId: p.frameId,
        documentURL: p.documentURL,
        reasons: p.reasons ?? null,
        blocked: p.blocked ?? null,
        notRestoredExplanations: p.notRestoredExplanations ?? null,
      });
    });
    aba.ao("Page.frameNavigated", (p) => {
      eventos.push({
        tipo: "frameNavigated",
        navegacao: p.type ?? null,
        url: p.frame?.url ?? null,
        loaderId: p.frame?.loaderId ?? null,
      });
    });

    gravando = true;
    const comeco = Date.now();
    await avaliar(aba, "history.back(); true").catch(() => {});
    let voltou = false;
    for (let i = 0; i < 80; i++) {
      await dormir(100);
      try {
        const s = JSON.parse(
          await avaliar(aba, `JSON.stringify({ caminho: location.pathname, pronto: document.readyState })`),
        );
        if (s.caminho === `/${CAMINHO_A}` && s.pronto === "complete") {
          voltou = true;
          break;
        }
      } catch {
        // durante a troca de documento o contexto some: segue
      }
    }
    const tempoVoltaMs = Date.now() - comeco;
    await dormir(400);
    gravando = false;

    const final = JSON.parse(await avaliar(aba, ESTADO));
    const bfcache = {
      marcadorPreservado: final.bf?.marca === "A",
      pageshowPersisted: final.pageshow?.persisted ?? null,
      mesmoTimeOrigin: final.timeOrigin === antes.timeOrigin,
      recursosAntes: antes.recursos,
      recursosDepois: final.recursos,
      navDepois: final.nav,
    };
    const medicao = {
      premissas: {
        caminhoA: antes.caminho,
        caminhoB: depoisDoClique.caminho,
        link: antes.link,
        cabecalhoA,
        cabecalhoB,
        voltou,
        tempoVoltaMs,
      },
      antes: { timeOrigin: antes.timeOrigin, recursos: antes.recursos, nav: antes.nav },
      depoisDoClique: {
        caminho: depoisDoClique.caminho,
        bf: depoisDoClique.bf,
        nav: depoisDoClique.nav,
        recursos: depoisDoClique.recursos,
      },
      final,
      bfcache,
      requisicoesNaVolta: requisicoes,
      eventos,
    };
    console.log("MEDICAO_BFCACHE " + JSON.stringify(medicao));
    assert.ok(voltou, `premissa: history.back() voltou à votação: ${JSON.stringify(medicao)}`);
    assert.equal(
      final.caminho,
      `/${CAMINHO_A}`,
      `premissa: a página A está ativa de novo: ${JSON.stringify(medicao)}`,
    );
    assert.ok(final.nav, "premissa: a página devolvida tem Navigation Timing");
  } finally {
    await aba.fechar();
  }
});
