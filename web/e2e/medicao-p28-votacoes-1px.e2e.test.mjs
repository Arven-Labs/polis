// MEDIÇÃO DESCARTÁVEL (P-28, Sessão 246, NÃO MESCLAR): a Sessão 210 deixou "1 px de diferença numa
// linha fina sob as Votações a 1440 px, não investigada" (PENDING linha 9). A regra de `.rolagem
// caption` (`position: sticky; left: 0; max-width: 100cqw`) e o `container-type: inline-size` da
// `.rolagem` vieram na Sessão 210 (PR #1058). Aqui o Chrome do runner abre
// `senado/processos/9100003/` a 1440 px (tema escuro, dado sintético), mede a geometria e os pixels
// da linha de `border-bottom` das Votações no estado atual e com as regras da Sessão 210
// neutralizadas (só legenda, só container-type, e as duas juntas = estado anterior ao #1058), e
// compara os prints pixel a pixel para localizar a diferença de 1 px, se houver.
// PR de medição: fecha sem merge. Nada de produto muda.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { inflateSync } from "node:zlib";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9344;
const LARGURA = 1440;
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

const PREPARAR = `(async () => {
  await document.fonts.ready;
  const reg = document.querySelector(".rolagem");
  const cap = reg ? reg.querySelector("caption") : null;
  const tab = reg ? reg.querySelector("table") : null;
  const informes = document.querySelector("main > table.tabela");
  if (!reg || !cap || !tab || !informes) return JSON.stringify({ temRegiao: !!reg, temLegenda: !!cap, temTabela: !!tab, temInformes: !!informes });
  return JSON.stringify({
    temRegiao: true, temLegenda: true, temTabela: true, temInformes: true,
    legendaTexto: cap.textContent, informesTexto: informes.querySelector("caption")?.textContent,
    absTop: reg.getBoundingClientRect().top + window.scrollY,
  });
})()`;

const MEDIR = `(async () => {
  const reg = document.querySelector(".rolagem");
  const cap = reg.querySelector("caption");
  const tab = reg.querySelector("table");
  const informes = document.querySelector("main > table.tabela");
  const qui = (el) => { const r = el.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height }; };
  const estilo = (el, props) => { const s = getComputedStyle(el); const o = {}; for (const p of props) o[p] = s.getPropertyValue(p); return o; };
  const ths = [...tab.querySelectorAll("thead th")].map((th) => ({ texto: th.textContent, ...qui(th) }));
  const thsInformes = [...informes.querySelectorAll("thead th")].map((th) => ({ texto: th.textContent, ...qui(th) }));
  const ultimaLinha = tab.querySelector("tbody tr:last-child");
  const ultimaCelula = ultimaLinha ? ultimaLinha.querySelector("td:last-child") : null;
  return JSON.stringify({
    scrollY: window.scrollY,
    regiao: qui(reg), legenda: qui(cap), tabela: qui(tab), cabecalho: qui(tab.querySelector("thead")),
    ultimaLinha: ultimaLinha ? qui(ultimaLinha) : null, ultimaCelula: ultimaCelula ? qui(ultimaCelula) : null,
    clientWidth: reg.clientWidth, scrollWidth: reg.scrollWidth,
    estiloRegiao: estilo(reg, ["container-type", "overflow-x", "margin-top", "margin-bottom", "background-attachment"]),
    estiloLegenda: estilo(cap, ["position", "left", "max-width", "width"]),
    estiloTabela: estilo(tab, ["border-collapse", "width", "border-bottom-color"]),
    estiloCelula: estilo(tab.querySelector("td"), ["border-bottom-width", "border-bottom-color"]),
    colunas: ths,
    informes: qui(informes),
    informesUltimaLinha: informes.querySelector("tbody tr:last-child") ? qui(informes.querySelector("tbody tr:last-child")) : null,
    colunasInformes: thsInformes,
    informesEstiloCelula: estilo(informes.querySelector("td"), ["border-bottom-width", "border-bottom-color"]),
  });
})()`;

function aplicar(expressao) {
  return `(async () => {
    for (const el of document.querySelectorAll("style[data-medicao]")) el.remove();
    ${expressao}
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    return true;
  })()`;
}

// Varre as linhas de pixel em volta do `bottom` da tabela e devolve, por linha y, quantos pixels
// têm brilho de borda (#333 = 51 no tema escuro; 0 é o fundo), o x mínimo/máximo e o brilho máximo.
function linhaInferior(png, caixa, x0, x1) {
  const yIni = Math.max(0, Math.floor(caixa.bottom) - 4);
  const yFim = Math.min(png.altura - 1, Math.ceil(caixa.bottom) + 3);
  const inicio = Math.max(0, Math.floor(x0));
  const fim = Math.min(png.largura - 1, Math.ceil(x1));
  const linhas = [];
  for (let y = yIni; y <= yFim; y++) {
    let n = 0;
    let minX = Infinity;
    let maxX = -Infinity;
    let maxBrilho = 0;
    for (let x = inicio; x <= fim; x++) {
      const i = y * png.largura * png.bpp + x * png.bpp;
      const r = png.pixels[i];
      const g = png.pixels[i + 1];
      const b = png.pixels[i + 2];
      if (r > maxBrilho) maxBrilho = r;
      // Bordas (#333) e meias-coberturas do antialiasing ficam entre 10 e 90; texto é ~237.
      if (r >= 10 && r <= 90 && Math.abs(r - g) <= 3 && Math.abs(r - b) <= 3) {
        n++;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
      }
    }
    if (n > 0) linhas.push({ y, n, minX, maxX, maxBrilho });
  }
  return linhas;
}

// Diferença pixel a pixel entre dois prints, restrita à faixa horizontal/vertical informada.
function diffPng(a, b, x0, x1, y0, y1) {
  assert.equal(a.largura, b.largura);
  assert.equal(a.altura, b.altura);
  let n = 0;
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  const porLinha = new Map();
  const iniX = Math.max(0, Math.floor(x0));
  const fimX = Math.min(a.largura - 1, Math.ceil(x1));
  const iniY = Math.max(0, Math.floor(y0));
  const fimY = Math.min(a.altura - 1, Math.ceil(y1));
  for (let y = iniY; y <= fimY; y++) {
    for (let x = iniX; x <= fimX; x++) {
      const i = y * a.largura * a.bpp + x * a.bpp;
      let mudou = false;
      for (let c = 0; c < 3; c++) {
        if (a.pixels[i + c] !== b.pixels[i + c]) {
          mudou = true;
          break;
        }
      }
      if (mudou) {
        n++;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
        porLinha.set(y, (porLinha.get(y) || 0) + 1);
      }
    }
  }
  const linhas = [...porLinha.entries()]
    .sort((p, q) => q[1] - p[1] || p[0] - q[0])
    .slice(0, 12)
    .map(([y, c]) => ({ y, c }));
  return { n, caixa: n ? { minX, maxX, minY, maxY } : null, linhas };
}

async function capturar(aba) {
  const png = lerPng(Buffer.from((await aba.enviar("Page.captureScreenshot", { format: "png" })).data, "base64"));
  assert.equal(png.largura, LARGURA, "largura do PNG");
  return png;
}

const ESTADOS = [
  ["atual", ""],
  ["semRegraLegenda", `const s = document.createElement("style"); s.dataset.medicao = "1"; s.textContent = ".rolagem caption { position: static; left: auto; max-width: none; }"; document.head.appendChild(s);`],
  ["semContainerType", `const s = document.createElement("style"); s.dataset.medicao = "1"; s.textContent = ".rolagem { container-type: normal; }"; document.head.appendChild(s);`],
  ["semAmbos", `const s = document.createElement("style"); s.dataset.medicao = "1"; s.textContent = ".rolagem { container-type: normal; } .rolagem caption { position: static; left: auto; max-width: none; }"; document.head.appendChild(s);`],
];

test("medição: linha de 1 px sob as Votações do processo a 1440 px", async () => {
  const aba = await abrirAba(PORTA);
  try {
    await abrirPagina(aba, "senado/processos/9100003/", LARGURA, ALTURA);
    const prep = JSON.parse(await avaliar(aba, PREPARAR));
    const dicaPrep = JSON.stringify(prep);
    assert.ok(prep.temRegiao && prep.temLegenda && prep.temTabela && prep.temInformes, `premissa: região, legenda, tabela e Informes: ${dicaPrep}`);
    assert.equal(prep.legendaTexto, "Votações", `premissa: a região é a das Votações: ${dicaPrep}`);
    assert.equal(prep.informesTexto, "Informes", `premissa: o controle é a tabela de Informes: ${dicaPrep}`);

    // Scroll fixo: põe o topo da região a ~300 px da janela, igual em todos os estados.
    const alvoScroll = Math.max(0, Math.round(prep.absTop - 300));
    await avaliar(aba, `window.scrollTo(0, ${alvoScroll}); new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))`);

    const estados = {};
    const prints = {};
    for (const [nome, injecao] of ESTADOS) {
      await avaliar(aba, aplicar(injecao));
      const m = JSON.parse(await avaliar(aba, MEDIR));
      m.scrollY = await avaliar(aba, "window.scrollY");
      estados[nome] = m;
      prints[nome] = await capturar(aba);
    }

    // Linha de baixo de cada tabela no estado atual e no estado anterior ao #1058 (semAmbos).
    const linha = (print, m, caixa, x0, x1) => linhaInferior(print, caixa, x0, x1);
    const atual = estados.atual;
    const antigo = estados.semAmbos;
    const linhas = {
      votacoesAtual: linha(prints.atual, atual, atual.tabela, atual.regiao.left - 4, atual.regiao.right + 4),
      votacoesSemAmbos: linha(prints.semAmbos, antigo, antigo.tabela, antigo.regiao.left - 4, antigo.regiao.right + 4),
      informesAtual: linha(prints.atual, atual, atual.informes, atual.informes.left - 4, atual.informes.right + 4),
    };

    // Diferenças de pixel entre estados na faixa da região (da direita da margem até a largura da
    // região, da altura do título da página até o que o scroll pôs na janela).
    const faixaY0 = 0;
    const faixaY1 = ALTURA - 1;
    const diffs = {
      atualVsSemLegenda: diffPng(prints.atual, prints.semRegraLegenda, 0, LARGURA - 1, faixaY0, faixaY1),
      atualVsSemContainer: diffPng(prints.atual, prints.semContainerType, 0, LARGURA - 1, faixaY0, faixaY1),
      atualVsSemAmbos: diffPng(prints.atual, prints.semAmbos, 0, LARGURA - 1, faixaY0, faixaY1),
      semAmbosVsSemLegenda: diffPng(prints.semAmbos, prints.semRegraLegenda, 0, LARGURA - 1, faixaY0, faixaY1),
      semAmbosVsSemContainer: diffPng(prints.semAmbos, prints.semContainerType, 0, LARGURA - 1, faixaY0, faixaY1),
    };

    console.log(`MEDICAO_VOTACOES_1PX: ${JSON.stringify({ alvoScroll, estados, linhas, diffs })}`);
    assert.ok(atual.tabela.width < atual.regiao.width, `premissa: a tabela das Votações cabe na região a 1440 px: ${JSON.stringify({ tabela: atual.tabela, regiao: atual.regiao })}`);
  } finally {
    await aba.fechar();
  }
});
