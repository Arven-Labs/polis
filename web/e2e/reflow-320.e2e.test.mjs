// Reflow a 320 px (WCAG 2.2 1.4.10; P-28, Sessão 225): a 320 px CSS de largura nenhuma das 12
// telas semeadas pode ter rolagem horizontal da página. Abre o Chrome do runner pelo CDP
// (`cdp.mjs`), afirma que a emulação aplicou 320 px e compara `document.documentElement.scrollWidth`
// com `window.innerWidth`; tabelas dentro de `.rolagem` rolam na própria região, e o que o teste
// proíbe é a página inteira estourar. As fotos a 320 px saem no passo "Screenshot das páginas" de
// `.github/workflows/ponta-a-ponta.yml` (a mesma lista `TELAS`).
//
// Roda no job `ponta-a-ponta`, com o front no ar (`FRONT_BASE`) e `google-chrome` no PATH. Sem
// Chrome o teste FALHA, não é pulado. Só dado sintético; Chrome apenas (sem Firefox nem Safari); o
// job `ponta-a-ponta` não é exigido no ruleset, então um teste vermelho aqui não bloqueia o merge.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";
import { TELAS } from "./telas.mjs";

const PORTA = 9341;
const LARGURA = 320;

let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

const MEDIR = `(() => ({
  larguraDaJanela: window.innerWidth,
  scrollWidthDaPagina: document.documentElement.scrollWidth,
  scrollWidthDoCorpo: document.body.scrollWidth,
}))()`;

for (const [caminho] of TELAS) {
  test(`a ${LARGURA} px: ${caminho} não tem rolagem horizontal da página`, async () => {
    const aba = await abrirAba(PORTA);
    try {
      await abrirPagina(aba, caminho, LARGURA);
      const m = await avaliar(aba, MEDIR);
      const dica = JSON.stringify(m);
      assert.equal(m.larguraDaJanela, LARGURA, `premissa: a emulação está em ${LARGURA} px: ${dica}`);
      assert.ok(
        m.scrollWidthDaPagina <= m.larguraDaJanela,
        `a página não rola na horizontal a ${LARGURA} px: ${dica}`,
      );
    } finally {
      await aba.fechar();
    }
  });
}
