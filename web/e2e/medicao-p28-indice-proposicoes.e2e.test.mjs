// MEDIÇÃO DESCARTÁVEL (P-28, Sessão 243): o limite da Sessão 226 — o alvo `h2#proposicoes` do
// índice "Nesta página" da votação da Câmara não é exercido no navegador porque nenhuma semente
// tem votos e proposições juntas. Aqui a semente `semear_camara.py` ganha `total_yes=1` (só neste
// PR, não mesclado) na votação `9000001-1`, que já tem 2 proposições: a página passa a ter 2 seções
// (Totais e Proposições) e o índice, com 2 links. Mesmo método do `indice-ancoras.e2e.test.mjs`
// (Sessão 226): a 375 × 200, espera `document.fonts.ready`, clica no link `#proposicoes` e mede
// hash, rolagem, `topo` do `h2` e `elementFromPoint` em três pontos do topo do alvo.
// NÃO MESCLAR: PR de medição; fecha sem merge. Chrome do runner, dado sintético.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9343;
const CAMINHO = "camara/votacoes/9000001-1/";

let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

const MEDIR = `(async () => {
  await document.fonts.ready;
  const link = document.querySelector('.nesta-pagina a[href="#proposicoes"]');
  const alvo = document.getElementById("proposicoes");
  if (!link || !alvo) return JSON.stringify({ temLink: !!link, temAlvo: !!alvo });
  const antes = { rolagem: window.scrollY, topo: alvo.getBoundingClientRect().top };
  link.click();
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  const caixa = alvo.getBoundingClientRect();
  const y = Math.max(1, Math.min(window.innerHeight - 1, caixa.top + 2));
  const pontos = [caixa.left + 5, caixa.left + caixa.width / 2, caixa.right - 5].map((x) => {
    const px = Math.max(1, Math.min(window.innerWidth - 1, x));
    const el = document.elementFromPoint(px, y);
    return el ? el.tagName + (el.className ? "." + el.className : "") : null;
  });
  return JSON.stringify({
    temLink: true,
    temAlvo: true,
    hash: window.location.hash,
    antes,
    topo: caixa.top,
    rolagem: window.scrollY,
    alturaDaJanela: window.innerHeight,
    largura: caixa.width,
    altura: caixa.height,
    pontos,
    texto: alvo.textContent.trim().slice(0, 40),
  });
})()`;

test("medição: o link 'Proposições' do índice leva ao h2#proposicoes sem nada tapando o topo", async () => {
  const aba = await abrirAba(PORTA);
  try {
    await abrirPagina(aba, CAMINHO, 375, 200);
    const m = JSON.parse(await avaliar(aba, MEDIR));
    console.log(`MEDICAO_INDICE_PROPOSICOES: ${JSON.stringify(m)}`);
    const dica = JSON.stringify(m);
    assert.ok(m.temLink && m.temAlvo, `premissa: o link e o alvo existem na tela: ${dica}`);
    assert.equal(m.hash, "#proposicoes", `o clique atualiza o hash para #proposicoes: ${dica}`);
    assert.ok(
      m.antes.topo + m.antes.rolagem > m.alturaDaJanela,
      `premissa: o alvo começa abaixo da dobra: ${dica}`,
    );
    assert.ok(m.rolagem > m.antes.rolagem, `o clique rolou a página: ${dica}`);
    assert.ok(
      Math.abs(m.topo) <= 1,
      `premissa: o clique alinha o topo do alvo à janela (sem scroll-margin na folha): ${dica}`,
    );
    assert.ok(m.texto.length > 0, `premissa: o alvo tem conteúdo visível: ${dica}`);
    assert.deepEqual(
      m.pontos,
      ["H2", "H2", "H2"],
      `nada tapa o topo do h2 nos três pontos (o elemento é o próprio alvo): ${dica}`,
    );
  } finally {
    await aba.fechar();
  }
});
