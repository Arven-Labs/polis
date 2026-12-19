// Índice "Nesta página" da votação da Câmara (P-28, Sessão 224), medido NO NAVEGADOR: clica cada
// link do índice e confere, pelo CDP, que o alvo fica visível e que nada (em especial um cabeçalho
// fixo) tapa o topo dele. Mede a hipótese não medida na Sessão 225: "o cabeçalho fixo cobre o alvo
// ao clicar no 'Nesta página' pedindo `scroll-margin-top`".
//
// A tela é a votação semeada `9100001-1` (`semear_parlamentares.py`: totais, 1 voto, a proposição
// 14666 ligada e índice de 4 links — Totais, Contagem, Proposições e Votos; a ligação entrou na
// Sessão 256, antes eram 3). O `caption` é a primeira linha visível das tabelas; nas duas
// tabelas com `thead`, o `th` é `position: sticky` (`top: 0`), então o ponto medido é o `caption`.
// A janela é baixa (375 × 300) para que o alvo de cada link alcance o topo da janela mesmo numa
// página curta (para alinhar o topo do alvo em `scrollY` igual ao deslocamento dele é preciso que
// haja pelo menos uma altura de janela de conteúdo abaixo dele).
//
// O alvo `h2#proposicoes` é o único que não é tabela: o ponto medido é o próprio `h2`. Ele foi
// medido antes no PR de medição #1310 (Sessão 243), em OUTRA votação (`9000001-1`, com um
// `total_yes` temporário), a 375 × 200 e em 3 pontos do topo; aqui é permanente, 375 × 300 e 1 ponto.
//
// Limites: o ponto de `elementFromPoint` é o topo-centro do alvo (detecta cabeçalho de largura
// cheia; um elemento flutuante que cubra só a direita passaria).
// Só dado sintético; Chrome apenas (Firefox/Safari não medidos); o job `ponta-a-ponta` não é
// exigido no ruleset, então um teste vermelho aqui não bloqueia o merge.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9342;
const CAMINHO = "camara/votacoes/9100001-1/";
const ALVOS = [
  ["totais", "Totais"],
  ["contagem", "Contagem"],
  ["proposicoes", "Proposições"],
  ["votos", "Votos"],
];

let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

// Clica no link do índice pelo DOM (o mesmo evento e a mesma navegação por hash do clique real),
// espera dois frames e mede o primeiro conteúdo visível do alvo. `elementFromPoint` diz o que está
// por cima do topo do alvo: sem sobreposição, é o próprio alvo (ou um filho, como o `caption`).
const MEDIR = (id) => `(async () => {
  await document.fonts.ready;
  const link = document.querySelector('.nesta-pagina a[href="#${id}"]');
  const alvo = document.getElementById("${id}");
  if (!link || !alvo) return JSON.stringify({ temLink: !!link, temAlvo: !!alvo });
  const antes = { rolagem: window.scrollY, topo: alvo.getBoundingClientRect().top };
  link.click();
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  const primeiro = alvo.matches("table") ? (alvo.querySelector("caption") ?? alvo) : alvo;
  const caixa = primeiro.getBoundingClientRect();
  const x = Math.max(1, Math.min(window.innerWidth - 1, caixa.left + Math.min(caixa.width / 2, 40)));
  const y = Math.max(1, Math.min(window.innerHeight - 1, caixa.top + 2));
  const coberto = document.elementFromPoint(x, y);
  return JSON.stringify({
    temLink: true,
    temAlvo: true,
    hash: window.location.hash,
    antes,
    topo: caixa.top,
    rolagem: window.scrollY,
    alturaDaJanela: window.innerHeight,
    dentro: !!coberto && (primeiro === coberto || primeiro.contains(coberto)),
    coberto: coberto ? coberto.tagName + (coberto.className ? "." + coberto.className : "") : null,
    texto: primeiro.textContent.trim().slice(0, 40),
  });
})()`;

for (const [id, rotulo] of ALVOS) {
  test(`o link '${rotulo}' de 'Nesta página' leva ao alvo #${id} sem nada tapando o topo`, async () => {
    const aba = await abrirAba(PORTA);
    try {
      await abrirPagina(aba, CAMINHO, 375, 300);
      const m = JSON.parse(await avaliar(aba, MEDIR(id)));
      console.log(`#${id}:`, JSON.stringify(m));
      const dica = JSON.stringify(m);
      assert.ok(m.temLink && m.temAlvo, `premissa: o link e o alvo existem na tela: ${dica}`);
      assert.equal(m.hash, `#${id}`, `o clique atualiza o hash para #${id}: ${dica}`);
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
      assert.ok(
        m.dentro,
        `nada tapa o topo do alvo (o ponto é do próprio alvo/caption, não de outro elemento): ${dica}`,
      );
    } finally {
      await aba.fechar();
    }
  });
}
