// Nenhuma tela navega no cliente (P-28 (8), fatia 5 da identidade "Negativo", ADR 0014 item 7): o
// `next/link` (e o `next/form`, e `useRouter().push/replace`) troca só a página dentro do MESMO
// documento, e por isso a transição entre documentos (`@view-transition`) não varre nele (medido
// no Chrome do CI, Sessão 214, para o `next/link`). Este teste só lê o TEXTO dos arquivos de
// `web/app` e `web/lib`; que o clique num `<a>` varre de verdade é `web/e2e/movimento.e2e.test.mjs`
// (e só para um dos 5 links do conteúdo: "Ver tramitação").
// Erro ACIDENTAL que ele quer pegar: voltar a `<Link>`, trocar o `<form method="get">` da busca por
// `next/form`, ou um componente em `web/lib` que importe `next/link`. Contorno DELIBERADO que não
// pega (limite conhecido): `import()` ou `require()` montados por string, ou um caminho interno que
// o regex não conhece. Comentários são ignorados.
// O controle roda o mesmo padrão em entradas escritas aqui, para um laço sobre zero violações não
// passar por falta de padrão.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const RAIZES = ["../app/", "../lib/"].map((p) => fileURLToPath(new URL(p, import.meta.url)));
const NAVEGA_NO_CLIENTE =
  /["']next\/(?:link|form)(?:\.js)?["']|next\/dist\/[\w/.-]*\/(?:link|form)\b|<Link[\s>/]|\buseRouter\b|\brouter\.(?:push|replace)\b/;

function semComentarios(texto) {
  return texto.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
}

function arquivosJs(pasta) {
  return readdirSync(pasta, { recursive: true, withFileTypes: true })
    .filter((item) => item.isFile() && /\.(js|jsx|mjs)$/.test(item.name))
    .map((item) => join(item.parentPath, item.name));
}

test("controle: o padrão pega as formas de navegar no cliente e deixa passar o <a>", () => {
  const pega = [
    'import Link from "next/link";',
    "import Link from 'next/link'",
    'import Link from"next/link"',
    'import Link from "next/link.js"',
    'import Form from "next/form";',
    'import X from "next/dist/client/app-dir/link";',
    'const Link = require("next/link");',
    'const L = dynamic(() => import("next/link"));',
    '<Link href="/x/">nome</Link>',
    "<Link\n  href={x}>nome</Link>",
    'import { useRouter } from "next/navigation";',
    "router.push(`/x/`)",
    "router.replace(destino)",
  ];
  const deixa = [
    '<a href="/x/">nome</a>',
    "const Linha = 1",
    'import { notFound } from "next/navigation";',
    'import { redirect } from "next/navigation";',
    "// os <Link> do next/link navegam no cliente",
    "/* <Link href='/x/'> */ const a = 1;",
  ];
  const limpo = (texto) => semComentarios(texto);
  assert.deepEqual(
    pega.filter((texto) => !NAVEGA_NO_CLIENTE.test(limpo(texto))),
    [],
    "o padrão deixou passar uma forma de navegar no cliente",
  );
  assert.deepEqual(
    deixa.filter((texto) => NAVEGA_NO_CLIENTE.test(limpo(texto))),
    [],
    "o padrão acusou texto que não navega no cliente",
  );
});

test("nenhum arquivo de web/app e web/lib navega no cliente (next/link, next/form, useRouter)", () => {
  const arquivos = RAIZES.flatMap(arquivosJs);
  // Piso: a varredura leu as duas árvores de verdade (o layout, a página de votação e a lib).
  assert.ok(arquivos.some((a) => a.endsWith("/app/layout.js")), "premissa: app/layout.js foi lido");
  assert.ok(
    arquivos.some((a) => a.includes("/camara/votacoes/[id]/page.js")),
    "premissa: a página de votação da Câmara foi lida",
  );
  assert.ok(arquivos.some((a) => a.endsWith("/lib/api.js")), "premissa: lib/api.js foi lido");
  const usam = arquivos
    .filter((arquivo) => NAVEGA_NO_CLIENTE.test(semComentarios(readFileSync(arquivo, "utf8"))))
    .map((arquivo) => arquivo.replace(/^.*\/web\//, ""))
    .sort();
  assert.deepEqual(usam, []);
});
