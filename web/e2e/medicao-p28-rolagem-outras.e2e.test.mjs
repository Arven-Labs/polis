// MEDIÇÃO DESCARTÁVEL (P-28, Sessão 245, NÃO MESCLAR): a Sessão 244 mediu `sticky` da legenda,
// sombra esquerda e fim da rolagem do `.rolagem` só na tabela de votos do deputado. As outras duas
// regiões (votos do senador e Votações do processo do Senado) usam a mesma regra CSS e ficaram
// como limite aberto. Aqui o Chrome do runner abre `senado/senadores/9100002/` e
// `senado/processos/9100003/` a 375 px e mede, pelo CDP, no `.rolagem` real de cada uma:
// - geometria: legenda presa à esquerda em scrollLeft 0, meio e no fim; tabela movendo com o
//   scroll; última célula visível no fim e primeira fora;
// - pixels: no print da viewport (PNG decodificado em Node, sem dependência), a sombra direita
//   aparece em scrollLeft 0 e some no fim; a esquerda o contrário.
// Tema escuro padrão, dado sintético, só Chrome do runner. PR de medição: fecha sem merge.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { inflateSync } from "node:zlib";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9343;
const LARGURA = 375;
const ALTURA = 800;

let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

// Decodificador mínimo de PNG de 8 bits, cor RGB/RGBA, sem entrelaçamento (o que o
// `Page.captureScreenshot` do Chrome devolve). Sem dependência: `zlib` do Node.
function lerPng(bytes) {
  assert.equal(bytes.readUInt32BE(0), 0x89504e47, "assinatura PNG");
  let pos = 8;
  let largura = 0;
  let altura = 0;
  let tipoCor = 0;
  const idat = [];
  while (pos + 8 <= bytes.length) {
    const len = bytes.readUInt32BE(pos);
    const tipo = bytes.toString("ascii", pos + 4, pos + 8);
    const dados = bytes.subarray(pos + 8, pos + 8 + len);
    if (tipo === "IHDR") {
      largura = dados.readUInt32BE(0);
      altura = dados.readUInt32BE(4);
      assert.equal(dados[8], 8, "PNG de 8 bits");
      tipoCor = dados[9];
      assert.ok(tipoCor === 2 || tipoCor === 6, `tipo de cor PNG ${tipoCor}`);
      assert.equal(dados[12], 0, "PNG sem entrelaçamento");
    } else if (tipo === "IDAT") {
      idat.push(dados);
    } else if (tipo === "IEND") {
      break;
    }
    pos += 12 + len;
  }
  const bpp = tipoCor === 6 ? 4 : 3;
  const cru = inflateSync(Buffer.concat(idat));
  const linha = largura * bpp;
  assert.equal(cru.length, altura * (linha + 1), "tamanho do IDAT descompactado");
  const pixels = Buffer.alloc(altura * linha);
  let p = 0;
  for (let y = 0; y < altura; y++) {
    const filtro = cru[p++];
    const atual = y * linha;
    const anterior = (y - 1) * linha;
    for (let i = 0; i < linha; i++) {
      const x = cru[p++];
      if (filtro > 4) throw new Error(`filtro PNG ${filtro}`);
      const a = i >= bpp ? pixels[atual + i - bpp] : 0;
      const b = y > 0 ? pixels[anterior + i] : 0;
      const c = y > 0 && i >= bpp ? pixels[anterior + i - bpp] : 0;
      let pred = 0;
      if (filtro === 1) pred = a;
      else if (filtro === 2) pred = b;
      else if (filtro === 3) pred = Math.floor((a + b) / 2);
      else if (filtro === 4) {
        const pa = Math.abs(b - c);
        const pb = Math.abs(a - c);
        const pc = Math.abs(a + b - 2 * c);
        pred = pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
      }
      pixels[atual + i] = (x + pred) & 0xff;
    }
  }
  return { largura, altura, pixels, bpp };
}

function percentil(valores, p) {
  const ordenados = [...valores].sort((a, b) => a - b);
  return ordenados[Math.floor((ordenados.length - 1) * p)];
}

// Percentil 20 do canal R (cinza no tema escuro) numa coluna x entre as linhas y0..y1: o texto
// branco ocupa minoria dos pixels; o fundo preto (0) e a sombra (~50) são a maioria.
function corDaColuna(png, x, y0, y1) {
  assert.ok(x >= 0 && x < png.largura, `coluna x=${x} dentro do PNG (${png.largura})`);
  const valores = [];
  for (let y = y0; y <= y1; y++) {
    const i = y * png.largura * png.bpp + x * png.bpp;
    valores.push(png.pixels[i]);
  }
  return percentil(valores, 0.2);
}

function preparar(seletor) {
  return `(async () => {
    await document.fonts.ready;
    const reg = document.querySelector(${JSON.stringify(seletor)});
    const cap = reg ? reg.querySelector("caption") : null;
    const tab = reg ? reg.querySelector("table") : null;
    if (!reg || !cap || !tab) return JSON.stringify({ temRegiao: !!reg, temLegenda: !!cap, temTabela: !!tab });
    reg.scrollLeft = 0;
    reg.scrollIntoView({ block: "start" });
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    const qui = (el) => { const r = el.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height }; };
    return JSON.stringify({
      temRegiao: true, temLegenda: true, temTabela: true,
      legendaTexto: cap.textContent,
      regiao: qui(reg), legenda: qui(cap), tabela: qui(tab),
      clientWidth: reg.clientWidth, clientHeight: reg.clientHeight,
      scrollWidth: reg.scrollWidth, max: reg.scrollWidth - reg.clientWidth,
      scrollLeft: reg.scrollLeft, janelaAltura: window.innerHeight,
    });
  })()`;
}

function rolar(seletor, alvo) {
  return `(async () => {
    const reg = document.querySelector(${JSON.stringify(seletor)});
    const cap = reg.querySelector("caption");
    const tab = reg.querySelector("table");
    reg.scrollLeft = ${alvo};
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    const qui = (el) => { const r = el.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, width: r.width }; };
    const ultima = tab.querySelector("tbody tr:last-child td:last-child");
    const primeira = tab.querySelector("tbody tr:first-child td:first-child");
    return JSON.stringify({
      scrollLeft: reg.scrollLeft, regiao: qui(reg), legenda: qui(cap), tabela: qui(tab),
      ultimaCelula: ultima ? qui(ultima) : null, primeiraCelula: primeira ? qui(primeira) : null,
    });
  })()`;
}

async function medir(nome, caminho, seletor, legendaEsperada) {
  const aba = await abrirAba(PORTA);
  try {
    await abrirPagina(aba, caminho, LARGURA, ALTURA);
    const inicio = JSON.parse(await avaliar(aba, preparar(seletor)));
    const dicaInicio = JSON.stringify(inicio);
    assert.ok(inicio.temRegiao && inicio.temLegenda && inicio.temTabela, `premissa (${nome}): .rolagem, caption e tabela: ${dicaInicio}`);
    assert.equal(inicio.legendaTexto, legendaEsperada, `premissa (${nome}): é a tabela esperada: ${dicaInicio}`);
    assert.equal(inicio.scrollLeft, 0, `premissa (${nome}): parte de scrollLeft 0: ${dicaInicio}`);
    assert.ok(inicio.max > 0, `premissa (${nome}): a tabela estoura a região a 375 px: ${dicaInicio}`);
    const shotInicio = lerPng(Buffer.from((await aba.enviar("Page.captureScreenshot", { format: "png" })).data, "base64"));
    assert.equal(shotInicio.largura, LARGURA, "largura do PNG inicial");

    const alvoMeio = Math.max(1, Math.min(80, Math.floor(inicio.max / 2)));
    const meio = JSON.parse(await avaliar(aba, rolar(seletor, alvoMeio)));
    const fim = JSON.parse(await avaliar(aba, rolar(seletor, inicio.max)));
    const shotFim = lerPng(Buffer.from((await aba.enviar("Page.captureScreenshot", { format: "png" })).data, "base64"));

    const reg0 = inicio.regiao;
    const y0 = Math.max(0, Math.ceil(reg0.top) + 12);
    const y1 = Math.min(inicio.janelaAltura - 1, Math.floor(reg0.top + inicio.clientHeight) - 24);
    assert.ok(y1 - y0 > 50, `premissa (${nome}): linhas visíveis da região para amostrar: y0=${y0}, y1=${y1}`);
    const xEsq = Math.floor(reg0.left) + 2;
    const xDir = Math.floor(reg0.right) - 3;
    const sombra = {
      inicio: { esquerda: corDaColuna(shotInicio, xEsq, y0, y1), direita: corDaColuna(shotInicio, xDir, y0, y1) },
      fim: { esquerda: corDaColuna(shotFim, xEsq, y0, y1), direita: corDaColuna(shotFim, xDir, y0, y1) },
    };

    const medicao = { nome, caminho, inicio, meio, fim, sombra, y0, y1, xEsq, xDir };
    console.log(`MEDICAO_ROLAGEM_OUTRAS: ${JSON.stringify(medicao)}`);

    // Legenda presa à esquerda (sticky) em todos os pontos, e sem passar da largura da região.
    for (const [ponto, m] of [["inicio", inicio], ["meio", meio], ["fim", fim]]) {
      const cap = m.legenda;
      const reg = m.regiao;
      assert.ok(Math.abs(cap.left - reg.left) <= 1, `(${nome}) legenda sticky à esquerda em ${ponto} (left ${cap.left} vs região ${reg.left})`);
      assert.ok(cap.right <= reg.right + 1, `(${nome}) legenda não passa da região em ${ponto}: ${JSON.stringify(m)}`);
      assert.ok(cap.width <= reg.width + 1, `(${nome}) largura da legenda <= região em ${ponto}: ${JSON.stringify(m)}`);
    }
    // A tabela anda com o scroll e o scrollLeft chega ao máximo.
    assert.ok(meio.scrollLeft > 0 && meio.scrollLeft < inicio.max, `(${nome}) rolou para o meio: ${JSON.stringify(meio)}`);
    assert.ok(Math.abs((inicio.tabela.left - meio.tabela.left) - meio.scrollLeft) <= 1, `(${nome}) tabela andou com o scroll do meio: ${JSON.stringify({ inicio, meio })}`);
    assert.ok(Math.abs(fim.scrollLeft - inicio.max) <= 1, `(${nome}) scrollLeft no máximo: ${JSON.stringify({ max: inicio.max, fim })}`);
    assert.ok(Math.abs((inicio.tabela.left - fim.tabela.left) - fim.scrollLeft) <= 1, `(${nome}) tabela andou o máximo: ${JSON.stringify(fim)}`);
    assert.ok(fim.ultimaCelula && fim.ultimaCelula.right <= fim.regiao.right + 1 && fim.ultimaCelula.left >= fim.regiao.left - 1, `(${nome}) última célula visível no fim: ${JSON.stringify(fim)}`);
    assert.ok(fim.primeiraCelula && fim.primeiraCelula.left < fim.regiao.left, `(${nome}) primeira célula saiu para a esquerda no fim: ${JSON.stringify(fim)}`);

    // Sombras: em scroll 0 a esquerda está coberta (fundo ~0) e a direita aparece (~50); no fim,
    // o contrário.
    assert.ok(sombra.inicio.esquerda < 15, `(${nome}) sombra esquerda coberta no scroll 0: ${sombra.inicio.esquerda}`);
    assert.ok(sombra.inicio.direita > 20, `(${nome}) sombra direita visível no scroll 0: ${sombra.inicio.direita}`);
    assert.ok(sombra.fim.esquerda > 20, `(${nome}) sombra esquerda visível no fim da rolagem: ${sombra.fim.esquerda}`);
    assert.ok(sombra.fim.direita < 15, `(${nome}) sombra direita coberta no fim da rolagem: ${sombra.fim.direita}`);
  } finally {
    await aba.fechar();
  }
}

test("medição: .rolagem do senador a 375 px — legenda sticky, fim da rolagem e sombras de borda", async () => {
  await medir(
    "senador",
    "senado/senadores/9100002/",
    "section.candidatura .rolagem",
    "Votos no Senado, da votação mais recente para a mais antiga",
  );
});

test("medição: .rolagem das Votações do processo a 375 px — legenda sticky, fim da rolagem e sombras de borda", async () => {
  await medir("processo", "senado/processos/9100003/", ".rolagem", "Votações");
});
