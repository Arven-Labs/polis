// MEDIÇÃO DESCARTÁVEL (P-28, Sessão 248, NÃO MESCLAR): o revisor da Sessão 210 levantou a hipótese
// de custo de pintura de `background-attachment: local` nas quatro camadas de fundo da `.rolagem`
// em celular fraco (PENDING linha 9; "custo de pintura em celular fraco (hipótese do revisor) ...
// não medidos"). Aqui o Chrome headless do runner abre o deputado `57-9100001` a 375 × 800 (dado
// sintético, tema escuro), rola a `.rolagem` a cada frame com CPU throttling do CDP (6x e 20x,
// proxy de celular fraco, não um celular real) e mede a cadência dos frames (`requestAnimationFrame`)
// e o tempo de tarefa/layout/script (`Performance.getMetrics`) em três estados, alternados rodada a
// rodada: atual (`local, local, scroll, scroll`), tudo `scroll` (sem `local`) e sem fundo
// (`background-image: none`, limite superior). PR de medição: fecha sem merge; nada de produto muda.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { abrirAba, abrirPagina, avaliar, iniciarChrome } from "./cdp.mjs";

const PORTA = 9345;
const CAMINHO = "deputados/57-9100001/";
const SELETOR = "section.candidatura .rolagem";
const LARGURA = 375;
const ALTURA = 800;
const FRAMES = 50;
const RODADAS = 4;
const THROTTLES = [6, 20];

const ESTADOS = [
  ["atual", ""],
  ["tudoScroll", ".rolagem { background-attachment: scroll, scroll, scroll, scroll; }"],
  ["semFundo", ".rolagem { background-image: none; }"],
];

let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

const PREPARAR = `(async () => {
  await document.fonts.ready;
  const reg = document.querySelector(${JSON.stringify(SELETOR)});
  if (!reg) return JSON.stringify({ temRegiao: false });
  reg.scrollLeft = 0;
  reg.scrollIntoView({ block: "start" });
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  const r = reg.getBoundingClientRect();
  return JSON.stringify({
    temRegiao: true,
    clientWidth: reg.clientWidth, clientHeight: reg.clientHeight,
    scrollWidth: reg.scrollWidth, max: reg.scrollWidth - reg.clientWidth,
    regiao: { left: r.left, right: r.right, top: r.top, width: r.width, height: r.height },
    janela: { largura: window.innerWidth, altura: window.innerHeight },
    fundo: getComputedStyle(reg).backgroundAttachment,
    imagem: getComputedStyle(reg).backgroundImage.slice(0, 120),
  });
})()`;

function aplicar(css) {
  return `(async () => {
    let s = document.getElementById("medicao-pintura");
    if (!s) { s = document.createElement("style"); s.id = "medicao-pintura"; document.head.appendChild(s); }
    s.textContent = ${JSON.stringify(css)};
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    const reg = document.querySelector(${JSON.stringify(SELETOR)});
    return JSON.stringify({ fundo: getComputedStyle(reg).backgroundAttachment, imagem: getComputedStyle(reg).backgroundImage.slice(0, 120) });
  })()`;
}

function rodar(frames) {
  return `(async () => {
    const reg = document.querySelector(${JSON.stringify(SELETOR)});
    const max = reg.scrollWidth - reg.clientWidth;
    const frames = ${frames};
    const passo = Math.max(1, Math.round(max / 42));
    let x = 0;
    let dir = 1;
    reg.scrollLeft = 0;
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    const tempos = [];
    let anterior = performance.now();
    for (let i = 0; i < frames; i++) {
      x += dir * passo;
      if (x >= max) { x = max; dir = -1; } else if (x <= 0) { x = 0; dir = 1; }
      reg.scrollLeft = x;
      const agora = await new Promise((r) => requestAnimationFrame(r));
      tempos.push(agora - anterior);
      anterior = agora;
    }
    return JSON.stringify({ frames, max, scrollLeftFim: reg.scrollLeft, tempos });
  })()`;
}

async function metricas(aba) {
  const { metrics } = await aba.enviar("Performance.getMetrics");
  const o = {};
  for (const m of metrics) o[m.name] = m.value;
  return {
    task: o.TaskDuration ?? null,
    script: o.ScriptDuration ?? null,
    layout: o.LayoutDuration ?? null,
    recalc: o.RecalcStyleDuration ?? null,
  };
}

function delta(a, b) {
  if (a === null || b === null) return null;
  return +(b - a).toFixed(6);
}

function ordenar(v) {
  return [...v].sort((a, b) => a - b);
}

function percentil(v, p) {
  const s = ordenar(v);
  return s[Math.min(s.length - 1, Math.floor((s.length - 1) * p))];
}

function resumir(tempos) {
  return {
    mediana: +percentil(tempos, 0.5).toFixed(3),
    p90: +percentil(tempos, 0.9).toFixed(3),
    p95: +percentil(tempos, 0.95).toFixed(3),
    max: +Math.max(...tempos).toFixed(3),
    acima25ms: tempos.filter((t) => t > 25).length,
    acima33ms: tempos.filter((t) => t > 33.4).length,
  };
}

function mediana(valores) {
  const validos = valores.filter((v) => v !== null);
  if (validos.length === 0) return null;
  return +percentil(validos, 0.5).toFixed(6);
}

test("medição: custo de pintura de background-attachment: local ao rolar a .rolagem (deputado a 375 px)", async () => {
  const aba = await abrirAba(PORTA);
  try {
    await abrirPagina(aba, CAMINHO, LARGURA, ALTURA);
    const prep = JSON.parse(await avaliar(aba, PREPARAR));
    const dicaPrep = JSON.stringify(prep);
    assert.ok(prep.temRegiao, `premissa: a .rolagem do deputado existe: ${dicaPrep}`);
    assert.ok(prep.max > 0, `premissa: a tabela estoura a região a 375 px: ${dicaPrep}`);
    assert.equal(prep.janela.largura, LARGURA, `premissa: largura da janela: ${dicaPrep}`);
    const userAgent = await avaliar(aba, "navigator.userAgent");
    await aba.enviar("Performance.enable");

    const resultado = {};
    for (const rate of THROTTLES) {
      await aba.enviar("Emulation.setCPUThrottlingRate", { rate });
      // Aquecimento: roda cada estado uma vez, sem medir.
      for (const [, css] of ESTADOS) {
        await avaliar(aba, aplicar(css));
        await avaliar(aba, rodar(10));
      }
      const rodadas = [];
      const porEstado = Object.fromEntries(ESTADOS.map(([nome]) => [nome, { tempos: [], rounds: [], task: [], script: [], layout: [], recalc: [] }]));
      for (let r = 0; r < RODADAS; r++) {
        const ordem = ESTADOS.map((_, i) => ESTADOS[(i + r) % ESTADOS.length]);
        for (const [nome, css] of ordem) {
          const estilos = JSON.parse(await avaliar(aba, aplicar(css)));
          const antes = await metricas(aba);
          const medida = JSON.parse(await avaliar(aba, rodar(FRAMES)));
          const depois = await metricas(aba);
          assert.equal(medida.tempos.length, FRAMES, `premissa (${nome}): ${FRAMES} frames medidos: ${JSON.stringify(medida)}`);
          const d = {
            task: delta(antes.task, depois.task),
            script: delta(antes.script, depois.script),
            layout: delta(antes.layout, depois.layout),
            recalc: delta(antes.recalc, depois.recalc),
          };
          const s = resumir(medida.tempos);
          const acc = porEstado[nome];
          acc.tempos.push(...medida.tempos);
          acc.task.push(d.task);
          acc.script.push(d.script);
          acc.layout.push(d.layout);
          acc.recalc.push(d.recalc);
          const entrada = { rodada: r + 1, estado: nome, frames: FRAMES, ...s, ...d, estilos };
          acc.rounds.push(entrada);
          rodadas.push(entrada);
        }
      }
      const resumo = {};
      for (const [nome] of ESTADOS) {
        const acc = porEstado[nome];
        resumo[nome] = {
          frames: acc.tempos.length,
          raf: resumir(acc.tempos),
          porRodada: acc.rounds.map((x) => ({
            rodada: x.rodada,
            mediana: x.mediana,
            p95: x.p95,
            task: x.task,
            layout: x.layout,
            script: x.script,
          })),
          taskMediana: mediana(acc.task),
          layoutMediana: mediana(acc.layout),
          scriptMediana: mediana(acc.script),
          recalcMediana: mediana(acc.recalc),
        };
      }
      resultado[`cpu${rate}x`] = { resumo, rodadas };
    }

    console.log(
      `MEDICAO_PINTURA_ROLAGEM: ${JSON.stringify({
        url: CAMINHO,
        chrome: userAgent,
        cdp: { largura: LARGURA, altura: ALTURA, framesPorRodada: FRAMES, rodadas: RODADAS, throttles: THROTTLES },
        premissa: prep,
        resultado,
      })}`,
    );
    assert.ok(resultado.cpu6x && resultado.cpu20x, "premissa: as duas rodadas de throttle rodaram");
  } finally {
    await aba.fechar();
  }
});
