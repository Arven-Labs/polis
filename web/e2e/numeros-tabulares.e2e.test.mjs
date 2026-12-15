// Números tabulares medidos NO NAVEGADOR (P-28 (8), fatia 6 da identidade "Negativo"): o Chrome do
// runner, pelo CDP (`cdp.mjs`), mede a largura de "1111" e de "0000" dentro de um `td` e de um `th`
// reais da tabela de votos do deputado (dado sintético, `57-9100001`). Com `tabular-nums` as duas
// larguras são iguais; o CONTROLE, na mesma página e com `font-variant-numeric: normal` no mesmo
// elemento, tem de dar larguras DIFERENTES. Sem o controle, o teste passaria também se a Atkinson
// Next tivesse dígitos já tabulares (a regra seria inócua) ou se a fonte não tivesse carregado
// (reserva monoespaçada). Os testes de `tabelas.test.mjs` só leem a DECLARAÇÃO do CSS.
// Chrome apenas. Sem Chrome o teste FALHA. O job `ponta-a-ponta` não é exigido no ruleset.
// Todas as larguras e a família calculada saem na mensagem, para a 1ª rodada servir de medição.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9337;
// A votação `9000001-1` é uma lista de proposições e não tem `.tabela` (a 1ª rodada, `c16b888`,
// caiu por isso, não por asserção). O deputado semeado tem a tabela de votos, com `th` e `td`.
const PAGINA = "deputados/57-9100001/";
let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

// Mede, dentro do primeiro `<celula>` de `.tabela`, um `<span>` com "1111" e outro com "0000", com
// o `font-variant-numeric` que a página aplica (`padrao`) e com `normal` forçado (`controle`).
function medirNaCelula(celula) {
  return `(async () => {
    await document.fonts.ready;
    const alvo = document.querySelector(".tabela ${celula}");
    if (!alvo) throw new Error("sem .tabela ${celula} na página");
    const larguras = (variante) => {
      const resultado = {};
      for (const texto of ["1111", "0000"]) {
        const s = document.createElement("span");
        s.textContent = texto;
        if (variante) s.style.fontVariantNumeric = variante;
        alvo.appendChild(s);
        resultado[texto] = s.getBoundingClientRect().width;
        s.remove();
      }
      return resultado;
    };
    return JSON.stringify({
      familia: getComputedStyle(alvo).fontFamily,
      aplicado: getComputedStyle(alvo).fontVariantNumeric,
      padrao: larguras(null),
      controle: larguras("normal"),
    });
  })()`;
}

for (const celula of ["td", "th"]) {
  test(`${celula} da tabela: "1111" e "0000" têm a mesma largura, e sem tabular-nums não têm`, async () => {
    const aba = await abrirAba(PORTA);
    try {
      await abrirPagina(aba, PAGINA, 1440);
      const m = JSON.parse(await avaliar(aba, medirNaCelula(celula)));
      const resumo = JSON.stringify(m);
      // O `next/font` nomeia a família pela variável (`fonteDoDado`, em `layout.js`), não por
      // "Atkinson" (a 2ª rodada, `471b87e`, leu `"fonteDoDado", "fonteDoDado Fallback", system-ui…`).
      assert.match(m.familia, /^"?fonteDoDado"?,/, `a 1ª família não é a do dado: ${resumo}`);
      assert.notEqual(
        m.controle["1111"],
        m.controle["0000"],
        `premissa: sem tabular-nums os dígitos deviam ter larguras diferentes: ${resumo}`,
      );
      assert.equal(m.aplicado, "tabular-nums", `font-variant-numeric aplicado: ${resumo}`);
      assert.equal(m.padrao["1111"], m.padrao["0000"], `larguras com a regra da página: ${resumo}`);
    } finally {
      await aba.fechar();
    }
  });
}
