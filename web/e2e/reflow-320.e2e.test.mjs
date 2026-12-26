// Reflow a 320 px (WCAG 2.2 1.4.10; P-28, Sessão 225): a 320 px CSS de largura nenhuma das 12
// telas semeadas pode ter rolagem horizontal da página. Abre o Chrome do runner pelo CDP
// (`cdp.mjs`), espera as fontes (`document.fonts.ready`), afirma a emulação (innerWidth 320) e a
// premissa de conteúdo de cada tela (o trecho esperado de `PREMISSA`), e exige
// `document.documentElement.scrollWidth <= clientWidth`; tabelas dentro de `.rolagem` rolam na
// própria região, e o que o teste proíbe é a página inteira estourar. As fotos a 320 px saem no
// passo "Screenshot das páginas" de `.github/workflows/ponta-a-ponta.yml` (a mesma lista `TELAS`).
//
// Roda no job `ponta-a-ponta`, com o front no ar (`FRONT_BASE`) e `google-chrome` no PATH. Sem
// Chrome o teste FALHA, não é pulado. Só dado sintético; Chrome apenas (sem Firefox nem Safari), e
// só o tema escuro padrão (o claro não é medido a 320 px); o job `ponta-a-ponta` não é exigido no
// ruleset, então um teste vermelho aqui não bloqueia o merge.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";
import { TELAS } from "./telas.mjs";

const PORTA = 9341;
const LARGURA = 320;

// Trecho que só aparece na tela semeada certa: se a semente não gravou ou a rota devolver um 200
// vazio, a premissa falha antes da medida (sem ela, `scrollWidth <= 320` passaria sobre um `<main>`
// vazio).
const PREMISSA = {
  "camara/proposicoes/14666/": "PL 11/2003",
  "camara/proposicoes/14667/": "PL 12/2003",
  "camara/votacoes/9000001-1/": "Votação de",
  "camara/proposicoes/14668/": "PL 13/2003",
  "camara/proposicoes/14669/": "PL 14/2003",
  "camara/votacoes/9000002-1/": "Votação de",
  "camara/proposicoes/": "Proposições da Câmara",
  "camara/proposicoes/?ano=2003": "Proposições da Câmara",
  "camara/proposicoes/?pagina=5": "Proposições da Câmara",
  // Nos perfis entra também a seção "Partido nas votações nominais" (ADR 0027), que só existe com
  // duas siglas na semente: um período de um dia (deputado) e um intervalo "Sem partido" (senador).
  "deputados/57-9100001/": [
    "Deputado Sintético do CI",
    "Partido nas votações nominais",
    "ANTES: votações em 02/11/2026",
    "PART: votações de 03/11/2026 a 25/11/2026",
  ],
  "senado/senadores/9100002/": [
    "Senador Sintético do CI",
    "Partido nas votações nominais",
    "Sem partido: votações de 02/11/2026 a 03/11/2026",
    "PART: votações de 04/11/2026 a 25/11/2026",
  ],
  "senado/processos/9100003/": "PL 1001/2026",
};

let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

const MEDIR = (trechos) => `(async () => {
  await document.fonts.ready;
  const main = document.querySelector("main");
  return {
    larguraDaJanela: window.innerWidth,
    larguraDeLayout: document.documentElement.clientWidth,
    scrollWidthDaPagina: document.documentElement.scrollWidth,
    faltando: ${JSON.stringify(trechos)}.filter((t) => !(main?.textContent ?? "").includes(t)),
  };
})()`;

for (const [caminho] of TELAS) {
  test(`a ${LARGURA} px: ${caminho} não tem rolagem horizontal da página`, async () => {
    const aba = await abrirAba(PORTA);
    try {
      await abrirPagina(aba, caminho, LARGURA);
      const trechos = [PREMISSA[caminho] ?? []].flat();
      assert.ok(
        trechos.length && trechos.every(Boolean),
        `premissa: há um trecho esperado para ${caminho}`,
      );
      const m = await avaliar(aba, MEDIR(trechos));
      const dica = JSON.stringify(m);
      assert.equal(m.larguraDaJanela, LARGURA, `premissa: a emulação está em ${LARGURA} px: ${dica}`);
      assert.deepEqual(m.faltando, [], `premissa: a tela tem os trechos esperados: ${dica}`);
      assert.ok(
        m.scrollWidthDaPagina <= m.larguraDeLayout,
        `a página não rola na horizontal a ${LARGURA} px: ${dica}`,
      );
    } finally {
      await aba.fechar();
    }
  });
}
