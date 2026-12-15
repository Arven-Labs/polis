// Nenhuma tela usa `next/link` (P-28 (8), fatia 5 da identidade "Negativo", ADR 0014 item 7): o
// `next/link` navega no cliente, no MESMO documento, e por isso a transição entre documentos
// (`@view-transition`) não varre nele (medido no Chrome do CI, Sessão 214). O que isto prova é só o
// texto dos arquivos: que o clique num `<a>` varre de verdade é `web/e2e/movimento.e2e.test.mjs`.
// Lê os arquivos REAIS de `web/app` (nenhum servidor sobe); o controle roda o mesmo padrão em
// entradas escritas aqui, para um laço sobre zero violações não passar por falta de padrão.
// Limite: o padrão é por texto; `await import("next/link")` ou `require` não casam (nenhum existe).
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const APP = fileURLToPath(new URL("../app/", import.meta.url));
const USA_NEXT_LINK = /from\s+["']next\/link["']|<Link[\s>/]/;

function arquivosJs(pasta) {
  return readdirSync(pasta, { recursive: true, withFileTypes: true })
    .filter((item) => item.isFile() && /\.(js|jsx|mjs)$/.test(item.name))
    .map((item) => `${item.parentPath}/${item.name}`);
}

test("controle: o padrão pega as formas de usar next/link e deixa passar o <a>", () => {
  const pega = [
    'import Link from "next/link";',
    "import Link from 'next/link'",
    '<Link href="/x/">nome</Link>',
    "<Link\n  href={x}>nome</Link>",
  ];
  const deixa = ['<a href="/x/">nome</a>', "// o next/link navega no cliente", "const Linha = 1"];
  assert.deepEqual(
    pega.filter((texto) => !USA_NEXT_LINK.test(texto)),
    [],
    "o padrão deixou passar uma forma de usar next/link",
  );
  assert.deepEqual(
    deixa.filter((texto) => USA_NEXT_LINK.test(texto)),
    [],
    "o padrão acusou texto que não usa next/link",
  );
});

test("nenhum arquivo de web/app importa ou usa next/link", () => {
  const arquivos = arquivosJs(APP);
  // Piso: a varredura leu a árvore de verdade (o layout e as páginas de votação estão nela).
  assert.ok(arquivos.some((a) => a.endsWith("/layout.js")), "premissa: layout.js foi lido");
  assert.ok(
    arquivos.some((a) => a.includes("/camara/votacoes/[id]/page.js")),
    "premissa: a página de votação da Câmara foi lida",
  );
  const usam = arquivos
    .filter((arquivo) => USA_NEXT_LINK.test(readFileSync(arquivo, "utf8")))
    .map((arquivo) => arquivo.slice(APP.length))
    .sort();
  assert.deepEqual(usam, []);
});
