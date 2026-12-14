// Tema claro e escuro medidos NO NAVEGADOR (P-28 (8), fatia 4 da identidade "Negativo"): abre o
// Chrome do runner (o mesmo das fotos), fala com ele pelo CDP (`cdp.mjs`, sem dependência nova) e,
// com o cookie `tema` de cada modo, mede nas 12 telas semeadas o que o navegador RENDERIZA:
//  - contraste de todo texto visível (4,5:1, WCAG 1.4.3; limite único, mais estrito que o 3:1 do
//    texto grande), pela cor FINAL de `getComputedStyle` sobre o fundo opaco mais próximo;
//  - controles (borda de campo, texto de campo e de botão, e o token `--foco`) a 3:1 / 4,5:1;
//  - o clique no botão "Fundo claro" / "Fundo escuro" num Chrome de verdade: volta à MESMA página,
//    o cookie é `HttpOnly` e `SameSite=Lax`, e o 403 do `Sec-Fetch-Site` não barra o navegador.
// `web/tests/tabelas.test.mjs` só calcula a razão entre pares de TOKENS; aqui a conta é sobre o que
// aparece (uma regra que põe `.nota` sobre `--fundo-suave` só este arquivo vê).
//
// Roda no job `ponta-a-ponta`, com o front no ar (`FRONT_BASE`) e `google-chrome` no PATH. Sem Chrome
// o teste FALHA, não é pulado. Só dado sintético. Limites: é Chrome (sem Firefox nem Safari); o
// `:focus-visible` e o hover renderizados não são medidos (fatia 5); texto dentro de `<details>`
// fechado e `<option>` não entra; o job `ponta-a-ponta` não é exigido no ruleset, então um teste
// vermelho aqui não bloqueia o merge.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { TELAS } from "./telas.mjs";
import { abrirAba, abrirPagina, avaliar, definirTema, FRONT_BASE, iniciarChrome } from "./cdp.mjs";

const PORTA = 9334;
const LARGURA = 375;
const RAZAO_DO_TEXTO = 4.5;
const RAZAO_DO_CONTROLE = 3;
// A barra do topo sozinha já tem o título e 6 itens; uma tela com menos texto que isso não foi
// medida de verdade (página vazia, 404 servido como HTML), e o laço sobre "nada" passaria.
const PISO_DE_ELEMENTOS = 8;

let chrome;
before(async () => {
  chrome = await iniciarChrome(PORTA);
});
after(async () => {
  await chrome?.fechar();
});

// ---- Código que roda DENTRO da página (serializado por `.toString()`) ------------------------------
// Fica no escopo do módulo para o Node ler como código; não pode usar nada de fora dele.

function leitoresDeCor() {
  const ler = (texto) => {
    const m = texto.match(/^rgba?\(([^)]+)\)$/);
    if (!m) throw new Error(`cor que não sei ler: ${texto}`);
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const misturar = (frente, fundo) => ({
    r: frente.r * frente.a + fundo.r * (1 - frente.a),
    g: frente.g * frente.a + fundo.g * (1 - frente.a),
    b: frente.b * frente.a + fundo.b * (1 - frente.a),
    a: 1,
  });
  // Cor do fundo que o olho vê atrás de `el`: compõe as camadas `background-color` do próprio
  // elemento para cima até achar uma opaca. Sem camada opaca é erro (não presume "branco").
  const fundoEfetivo = (el) => {
    const camadas = [];
    for (let n = el; n; n = n.parentElement) {
      const c = ler(getComputedStyle(n).backgroundColor);
      if (c.a > 0) camadas.push(c);
      if (c.a === 1) break;
    }
    if (camadas.length === 0 || camadas[camadas.length - 1].a !== 1) {
      throw new Error(`sem fundo opaco atrás de <${el.tagName.toLowerCase()}>`);
    }
    return camadas.reduceRight((baixo, c) => misturar(c, baixo));
  };
  const canal = (v) => {
    const x = v / 255;
    return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
  };
  const luminancia = (c) => 0.2126 * canal(c.r) + 0.7152 * canal(c.g) + 0.0722 * canal(c.b);
  const razao = (a, b) => {
    const [x, y] = [luminancia(a), luminancia(b)].sort((p, q) => q - p);
    return (x + 0.05) / (y + 0.05);
  };
  const texto = (c) => `rgb(${Math.round(c.r)}, ${Math.round(c.g)}, ${Math.round(c.b)})`;
  return { ler, misturar, fundoEfetivo, luminancia, razao, texto };
}

function textoNaPagina() {
  const { ler, misturar, fundoEfetivo, razao, texto } = (LEITORES)();
  const saida = [];
  const ignorados = ["SCRIPT", "STYLE", "NOSCRIPT", "OPTION", "OPTGROUP"];
  for (const el of document.body.querySelectorAll("*")) {
    if (ignorados.includes(el.tagName)) continue;
    const proprio = [...el.childNodes]
      .filter((n) => n.nodeType === 3 && n.textContent.trim() !== "")
      .map((n) => n.textContent.trim())
      .join(" ");
    if (proprio === "") continue;
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility !== "visible" || el.getClientRects().length === 0) continue;
    const fundo = fundoEfetivo(el);
    const frente = misturar(ler(cs.color), fundo);
    saida.push({
      elemento: `${el.tagName.toLowerCase()}${el.className ? "." + String(el.className).split(" ").join(".") : ""}`,
      texto: proprio.slice(0, 40),
      razao: razao(frente, fundo),
      frente: texto(frente),
      fundo: texto(fundo),
    });
  }
  return saida;
}

function controlesNaPagina() {
  const { ler, fundoEfetivo, razao, texto } = (LEITORES)();
  const saida = [];
  for (const el of document.querySelectorAll(".busca input, .busca select, .busca button")) {
    const cs = getComputedStyle(el);
    const dentro = fundoEfetivo(el);
    const fora = fundoEfetivo(el.parentElement);
    const borda = ler(cs.borderTopColor);
    saida.push({
      elemento: el.tagName.toLowerCase(),
      textoRazao: razao(ler(cs.color), dentro),
      bordaRazao: razao(borda, fora),
      borda: texto(borda),
      fora: texto(fora),
    });
  }
  // `--foco` e `--texto` como o navegador os resolve (uma sonda com `color: var(--x)` lê o valor
  // final, sem depender de como a variável foi escrita).
  const cor = (token) => {
    const sonda = document.createElement("span");
    sonda.style.color = `var(${token})`;
    document.body.append(sonda);
    const c = ler(getComputedStyle(sonda).color);
    sonda.remove();
    return c;
  };
  const fundoDaPagina = fundoEfetivo(document.body);
  return { controles: saida, focoRazao: razao(cor("--foco"), fundoDaPagina), foco: texto(cor("--foco")) };
}

function estadoDoTema() {
  const { fundoEfetivo, luminancia } = (LEITORES)();
  return {
    tema: document.documentElement.dataset.tema,
    luminanciaDoFundo: luminancia(fundoEfetivo(document.body)),
    botao: document.querySelector(".topo nav button")?.textContent ?? null,
    local: location.pathname + location.search,
  };
}

// Junta o corpo das funções acima numa expressão para o `Runtime.evaluate`: `LEITORES` vira
// `leitoresDeCor` dentro da página.
const noNavegador = (funcao) =>
  `(() => { const LEITORES = ${leitoresDeCor.toString()}; return (${funcao.toString()})(); })()`;

// ---- Testes -------------------------------------------------------------------------------------

async function abrirNoTema(tema, caminho, largura = LARGURA) {
  const aba = await abrirAba(PORTA);
  try {
    await definirTema(aba, tema);
    await abrirPagina(aba, caminho, largura);
    return aba;
  } catch (erro) {
    await aba.fechar();
    throw erro;
  }
}

for (const tema of ["escuro", "claro"]) {
  test(`tema ${tema}: o cookie vale no navegador (data-tema e fundo ${tema === "escuro" ? "escuro" : "claro"})`, async () => {
    const aba = await abrirNoTema(tema, "camara/proposicoes/");
    try {
      const estado = await avaliar(aba, noNavegador(estadoDoTema));
      assert.equal(estado.tema, tema, `data-tema: ${JSON.stringify(estado)}`);
      assert.equal(
        estado.botao,
        tema === "escuro" ? "Fundo claro" : "Fundo escuro",
        `o botão diz o que vai acontecer: ${JSON.stringify(estado)}`,
      );
      if (tema === "escuro") assert.ok(estado.luminanciaDoFundo < 0.1, JSON.stringify(estado));
      else assert.ok(estado.luminanciaDoFundo > 0.9, JSON.stringify(estado));
    } finally {
      await aba.fechar();
    }
  });

  test(`tema ${tema}: todo texto das ${TELAS.length} telas tem contraste de ${RAZAO_DO_TEXTO}:1 ou mais a ${LARGURA} px`, async () => {
    const errados = [];
    for (const [caminho] of TELAS) {
      const aba = await abrirNoTema(tema, caminho);
      try {
        const estado = await avaliar(aba, noNavegador(estadoDoTema));
        assert.equal(estado.tema, tema, `${caminho}: data-tema ${JSON.stringify(estado)}`);
        const itens = await avaliar(aba, noNavegador(textoNaPagina));
        assert.ok(
          itens.length >= PISO_DE_ELEMENTOS,
          `${caminho}: só ${itens.length} elementos com texto (piso ${PISO_DE_ELEMENTOS}); a tela foi medida?`,
        );
        const piores = [...itens].sort((a, b) => a.razao - b.razao).slice(0, 5);
        console.log(
          `${tema} ${caminho}: ${itens.length} elementos; menores razões:`,
          JSON.stringify(piores.map((p) => [p.razao.toFixed(2), p.elemento, p.texto, p.frente, p.fundo])),
        );
        for (const i of itens) {
          if (i.razao < RAZAO_DO_TEXTO) {
            errados.push(`${caminho}: <${i.elemento}> "${i.texto}" ${i.frente} sobre ${i.fundo} = ${i.razao.toFixed(2)}`);
          }
        }
      } finally {
        await aba.fechar();
      }
    }
    assert.deepEqual(errados, [], "texto abaixo de 4,5:1");
  });

  test(`tema ${tema}: campos, botão da busca e foco têm contraste (borda e foco ${RAZAO_DO_CONTROLE}:1, texto ${RAZAO_DO_TEXTO}:1)`, async () => {
    const aba = await abrirNoTema(tema, "camara/proposicoes/");
    try {
      const { controles, focoRazao, foco } = await avaliar(aba, noNavegador(controlesNaPagina));
      console.log(`${tema} controles:`, JSON.stringify(controles), `foco ${foco} = ${focoRazao.toFixed(2)}`);
      // A lista de proposições tem filtros (campos e um botão): sem nenhum, o laço não mediu nada.
      assert.ok(controles.some((c) => c.elemento === "input"), `sem input em .busca: ${JSON.stringify(controles)}`);
      assert.ok(controles.some((c) => c.elemento === "select"), `sem select em .busca: ${JSON.stringify(controles)}`);
      assert.ok(controles.some((c) => c.elemento === "button"), `sem button em .busca: ${JSON.stringify(controles)}`);
      const errados = [];
      for (const c of controles) {
        if (c.textoRazao < RAZAO_DO_TEXTO) errados.push(`${c.elemento}: texto ${c.textoRazao.toFixed(2)}`);
        if (c.bordaRazao < RAZAO_DO_CONTROLE) {
          errados.push(`${c.elemento}: borda ${c.borda} sobre ${c.fora} = ${c.bordaRazao.toFixed(2)}`);
        }
      }
      if (focoRazao < RAZAO_DO_CONTROLE) errados.push(`foco ${foco} = ${focoRazao.toFixed(2)}`);
      assert.deepEqual(errados, [], "controle abaixo do limite");
    } finally {
      await aba.fechar();
    }
  });
}

// O clique de verdade: o formulário faz POST em /tema/, o servidor responde 303 para o `Referer` e o
// cookie vale. Só um navegador prova que o Chrome manda o `Referer` completo e `Sec-Fetch-Site:
// same-origin` (os testes do `web` os montam à mão com `node:http`).
test("clicar em Fundo claro e depois em Fundo escuro volta à mesma página, com o cookie HttpOnly e SameSite=Lax", async () => {
  const aba = await abrirNoTema("escuro", "camara/proposicoes/?pagina=2");
  const caminho = "/camara/proposicoes/?pagina=2";
  const clicar = async () => {
    const carregou = aba.uma_vez("Page.loadEventFired");
    await avaliar(aba, `document.querySelector(".topo nav button").click()`);
    await carregou;
    return avaliar(aba, noNavegador(estadoDoTema));
  };
  const cookieDoTema = async () => {
    const { cookies } = await aba.enviar("Network.getCookies", { urls: [FRONT_BASE] });
    return cookies.filter((c) => c.name === "tema");
  };
  try {
    const antes = await avaliar(aba, noNavegador(estadoDoTema));
    assert.deepEqual(
      [antes.tema, antes.botao, antes.local],
      ["escuro", "Fundo claro", caminho],
      `ponto de partida: ${JSON.stringify(antes)}`,
    );

    const claro = await clicar();
    assert.deepEqual([claro.tema, claro.botao, claro.local], ["claro", "Fundo escuro", caminho], JSON.stringify(claro));
    const [c1, ...resto1] = await cookieDoTema();
    assert.equal(resto1.length, 0, "um cookie `tema` só");
    assert.equal(c1.value, "claro");
    assert.equal(c1.httpOnly, true, JSON.stringify(c1));
    assert.equal(c1.sameSite, "Lax", JSON.stringify(c1));
    assert.equal(c1.secure, false, "sem HTTPS, sem Secure (o job sobe o front em http)");
    const dias = (c1.expires - Date.now() / 1000) / 86400;
    assert.ok(dias > 360 && dias < 366, `Max-Age de 1 ano, vi ${dias.toFixed(1)} dias`);

    const escuro = await clicar();
    assert.deepEqual([escuro.tema, escuro.botao, escuro.local], ["escuro", "Fundo claro", caminho], JSON.stringify(escuro));
    const [c2] = await cookieDoTema();
    assert.equal(c2.value, "escuro");
  } finally {
    await aba.fechar();
  }
});
