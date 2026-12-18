// MEDIÇÃO DESCARTÁVEL (P-28, Sessão 249, NÃO MESCLAR): a folha de impressão mínima foi medida em
// mídia print emulada nas Sessões 229 e 238; "PDF real" segue como limite não medido (PENDING linha
// 9, ADR 0014 item 9/11). Aqui o Chrome headless do runner gera PDFs de verdade com
// `--print-to-pdf --no-pdf-header-footer` das 12 telas sintéticas de `telas.mjs`, no tamanho padrão
// de papel do Chrome (na mídia print), e confere: assinatura/tamanho do PDF, contagem de páginas e
// tamanho de página (por `pdfinfo` quando existe; senão conta `/Type /Page` e mostra o erro), e,
// quando há `pdftotext`, o texto extraído — presença de conteúdo e de "Origem dos dados", ausência
// do que o `@media print` esconde (pular, botão de tema "Fundo claro/escuro", rodapé). PR de
// medição: fecha sem merge; nada de produto muda.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, statSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, test } from "node:test";

import { TELAS, nomeDoArquivo } from "./telas.mjs";

const FRONT_BASE = process.env.FRONT_BASE ?? "http://127.0.0.1:3000";
const CHROME = process.env.CHROME_BIN ?? "google-chrome";
const DIR = mkdtempSync(join(tmpdir(), "polis-pdf-real-"));

after(() => {
  rmSync(DIR, { recursive: true, force: true });
});

function temBinario(nome) {
  return spawnSync("which", [nome], { encoding: "utf8" }).status === 0;
}

const temPdfinfo = temBinario("pdfinfo");
const temPdftotext = temBinario("pdftotext");

function infoPdf(arquivo) {
  if (temPdfinfo) {
    const r = spawnSync("pdfinfo", [arquivo], { encoding: "utf8", timeout: 20000 });
    if (r.status === 0) {
      const paginas = Number((r.stdout.match(/^Pages:\s+(\d+)/m) ?? [])[1]);
      const tamanho = (r.stdout.match(/^Page size:\s+(.+)$/m) ?? [])[1] ?? null;
      return { paginas: Number.isFinite(paginas) ? paginas : null, tamanho, erro: null };
    }
    return { paginas: null, tamanho: null, erro: `pdfinfo saiu ${r.status}: ${r.stderr ?? ""}`.slice(0, 200) };
  }
  const bytes = readFileSync(arquivo).toString("latin1");
  const paginas = (bytes.match(/\/Type\s*\/Page\b/g) ?? []).length;
  const caixa = (bytes.match(/\/MediaBox\s*\[[^\]]+\]/) ?? [])[0] ?? null;
  return { paginas: paginas || null, tamanho: caixa, erro: null };
}

function textoPdf(arquivo) {
  if (!temPdftotext) return null;
  const r = spawnSync("pdftotext", ["-layout", arquivo, "-"], { encoding: "utf8", timeout: 20000, maxBuffer: 20 * 1024 * 1024 });
  if (r.status !== 0) return null;
  return r.stdout;
}

test("medição: PDF real das 12 telas pelo Chrome headless (--print-to-pdf)", () => {
  const ferramentas = { pdfinfo: temPdfinfo, pdftotext: temPdftotext };
  const telas = [];
  const problemas = [];
  for (const [caminho, altura] of TELAS) {
    const arquivo = join(DIR, `${nomeDoArquivo(caminho)}.pdf`);
    const url = `${FRONT_BASE}/${caminho}`;
    const r = spawnSync(
      CHROME,
      [
        "--headless=new",
        "--no-sandbox",
        "--disable-gpu",
        "--print-to-pdf=" + arquivo,
        "--no-pdf-header-footer",
        url,
      ],
      { encoding: "utf8", timeout: 60000, maxBuffer: 10 * 1024 * 1024 },
    );
    if (r.status !== 0 || !existsSync(arquivo)) {
      problemas.push({ caminho, motivo: `Chrome --print-to-pdf falhou: status=${r.status} stderr=${(r.stderr ?? "").slice(0, 400)}` });
      telas.push({ caminho, alturaDaFoto: altura, erro: "sem PDF" });
      continue;
    }
    const bytes = readFileSync(arquivo);
    if (bytes.length <= 1000) problemas.push({ caminho, motivo: `PDF pequeno demais: ${bytes.length} bytes` });
    if (bytes.toString("latin1", 0, 5) !== "%PDF-") problemas.push({ caminho, motivo: "sem assinatura %PDF-" });
    const info = infoPdf(arquivo);
    const texto = textoPdf(arquivo);
    const limpo = texto === null ? null : texto.replace(/\s+/g, " ").trim();
    const proibidos = ["Pular para o conteúdo", "Cada dado mostra a fonte", "Fundo claro", "Fundo escuro"];
    const achadosProibidos = limpo === null ? null : proibidos.filter((p) => limpo.includes(p));
    if (achadosProibidos && achadosProibidos.length > 0) {
      problemas.push({ caminho, motivo: `texto proibido no PDF: ${JSON.stringify(achadosProibidos)}` });
    }
    if (limpo !== null && limpo.length <= 200) {
      problemas.push({ caminho, motivo: `texto extraível curto: ${limpo.length} caracteres` });
    }
    const linhas = limpo === null ? null : texto.split("\n").map((l) => l.trim()).filter(Boolean);
    const tela = {
      caminho,
      alturaDaFoto: altura,
      bytes: bytes.length,
      paginas: info.paginas,
      tamanhoDePagina: info.tamanho,
      erroPdfinfo: info.erro,
      texto: limpo === null ? null : {
        caracteres: limpo.length,
        temOrigemDosDados: limpo.includes("Origem dos dados"),
        achadosProibidos,
        primeiraLinha: (linhas[0] ?? "").slice(0, 140),
        ultimaLinha: (linhas[linhas.length - 1] ?? "").slice(0, 140),
      },
    };
    telas.push(tela);
  }
  console.log(
    `MEDICAO_PDF_REAL: ${JSON.stringify({
      chrome: CHROME,
      frontBase: FRONT_BASE,
      ferramentas,
      opcoes: ["--headless=new", "--no-sandbox", "--disable-gpu", "--print-to-pdf", "--no-pdf-header-footer"],
      problemas,
      telas,
    })}`,
  );
  assert.equal(telas.length, TELAS.length, "premissa: todas as telas tentaram gerar PDF");
  assert.ok(problemas.length === 0, `problemas na medição de PDF real: ${JSON.stringify(problemas)}`);
});
