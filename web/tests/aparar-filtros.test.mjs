// Pontas em branco dos filtros (`prepararFiltros`, `lib/api.js`; P-32): o custo não pode crescer com
// o quadrado do tamanho, porque o texto vem da URL e é aparado antes de qualquer limite.
import assert from "node:assert/strict";
import test from "node:test";

import { prepararFiltrosDeProposicoes } from "../lib/api.js";

const aparado = (texto) => prepararFiltrosDeProposicoes({ tipo: texto }).digitados.tipo;

test("aparar: tira só espaço, tabulação e quebra de linha, e só das pontas", () => {
  // Cópia da expressão anterior, como oráculo: todos os textos de até 6 caracteres deste alfabeto.
  const antes = (texto) => texto.replace(/^[ \t\r\n]+|[ \t\r\n]+$/g, "");
  const alfabeto = [" ", "\t", "\r", "\n", "a", "\u00a0"];

  let textos = [""];
  const errados = [];
  let conferidos = 0;
  for (let tamanho = 1; tamanho <= 6; tamanho += 1) {
    textos = textos.flatMap((texto) => alfabeto.map((letra) => texto + letra));
    for (const texto of textos) {
      conferidos += 1;
      if (aparado(texto) !== antes(texto)) errados.push(JSON.stringify(texto));
    }
  }

  assert.equal(conferidos, 55986, "premissa: o alfabeto inteiro foi percorrido");
  assert.deepEqual(errados.slice(0, 20), []);
});

test("aparar: 100 mil brancos no meio do texto não custam segundos", () => {
  const lentos = [];
  for (const branco of [" ", "\t", "\r", "\n"]) {
    const texto = `a${branco.repeat(100_000)}b`;
    const inicio = performance.now();
    const saiu = aparado(texto);
    const ms = Math.round(performance.now() - inicio);

    assert.equal(saiu, texto, "premissa: nada das pontas a tirar");
    console.log(`aparar ${JSON.stringify(branco)}: ${ms} ms`);
    if (ms > 500) lentos.push(`${JSON.stringify(branco)}: ${ms} ms`);
  }

  assert.deepEqual(lentos, []);
});
