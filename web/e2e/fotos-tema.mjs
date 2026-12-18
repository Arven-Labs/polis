// Fotos do tema CLARO das telas semeadas (P-28 (8), fatia 4): o `--screenshot` do Chrome vem de uma
// linha de comando e não aceita cookie, e o claro só existe depois do cookie `tema=claro`. Este
// script abre o Chrome do runner pelo CDP (`cdp.mjs`), grava o cookie, abre cada tela da lista
// (`telas.mjs`, a mesma do passo "Screenshot das páginas") a 375 e 1440 px e salva
// `claro-<caminho>-<largura>.png` em `FOTOS_DIR` (padrão: `./telas`). O arquivo é do passo
// "Fotos do tema claro (CDP)" de `.github/workflows/ponta-a-ponta.yml`; não é um teste.
//
// Antes de cada foto confere que a página diz `data-tema="claro"` (uma foto escura com nome de
// claro seria o falso verde), e depois que a largura do PNG é a pedida. No fim confere o número de
// arquivos. Só dado sintético. Falha com código ≠ 0 em qualquer divergência.
import assert from "node:assert/strict";
import { mkdir, readdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { abrirAba, abrirPagina, avaliar, definirTema, iniciarChrome } from "./cdp.mjs";
import { nomeDoArquivo, TELAS } from "./telas.mjs";

const PORTA = 9335;
const LARGURAS = [375, 1440, 320];
const PASTA = process.env.FOTOS_DIR ?? "telas";

// A largura de um PNG está nos bytes 16 a 19 (big-endian) do cabeçalho IHDR.
const larguraDoPng = (bytes) => bytes.readUInt32BE(16);

await mkdir(PASTA, { recursive: true });
const chrome = await iniciarChrome(PORTA);
let falhou = false;
try {
  for (const largura of LARGURAS) {
    for (const [caminho, altura] of TELAS) {
      const aba = await abrirAba(PORTA);
      try {
        await definirTema(aba, "claro");
        await abrirPagina(aba, caminho, largura, altura);
        const tema = await avaliar(aba, `document.fonts.ready.then(() => document.documentElement.dataset.tema)`);
        assert.equal(tema, "claro", `${caminho} a ${largura} px: data-tema é ${tema}, não claro`);
        const { data } = await aba.enviar("Page.captureScreenshot", { format: "png" });
        const bytes = Buffer.from(data, "base64");
        assert.equal(larguraDoPng(bytes), largura, `${caminho}: largura real do PNG diferente de ${largura}`);
        const arquivo = join(PASTA, `claro-${nomeDoArquivo(caminho)}-${largura}.png`);
        await writeFile(arquivo, bytes);
        console.log(`${arquivo}: ${bytes.length} bytes, data-tema=${tema}`);
      } catch (erro) {
        falhou = true;
        console.error(`FALHOU ${caminho} a ${largura} px: ${erro.message}`);
      } finally {
        await aba.fechar();
      }
    }
  }
} finally {
  await chrome.fechar();
}

// Literal de propósito (12 telas × 2 larguras): `LARGURAS.length * TELAS.length` mudaria junto com
// as listas e a conferência nunca falharia por uma largura ou tela a menos (a mutação "só 375" passou
// no CI sobre essa versão).
const esperado = 36;
const feitos = (await readdir(PASTA)).filter((n) => n.startsWith("claro-") && n.endsWith(".png"));
console.log(`${feitos.length} de ${esperado} fotos do tema claro em ${PASTA}`);
if (falhou || feitos.length !== esperado) process.exit(1);
