import localFont from "next/font/local";
import { cookies } from "next/headers";

import { temaDoCookie } from "../lib/tema.js";
import "./globals.css";

// Fontes servidas pelo próprio site (ADR 0014, Atualização da Sessão 200): arquivos do release,
// sem alteração (a Source Serif tem Reserved Font Name), com o texto da licença ao lado.
// A Atkinson é a voz do dado e vai no `body`. A Source Serif (voz do polis) vai em `.nota` e
// `.aviso` (tarefa 3 do brief, fatia 1). Medido no CI (só em /busca/, que talvez nem tenha nota):
// com o Next 16.5.0 nenhuma das duas saiu como `<link rel="preload">`, com ou sem `preload: false`;
// a flag fica como estava e o navegador descobre as fontes pelo CSS.
// A reserva que o Next gera para a Source Serif (`adjustFontFallback`) é serifada
// (`Times New Roman`); sem isso, no Next 16.5.0 o padrão seria `Arial` e a nota apareceria em sans
// enquanto a fonte não chega (ou se ela não carregar).
const fonteDoDado = localFont({
  src: "./fontes/atkinson-hyperlegible-next/AtkinsonHyperlegibleNext-wght.woff2",
  weight: "200 800",
  variable: "--fonte-dado",
  display: "swap",
});
const fonteDoPolis = localFont({
  src: "./fontes/source-serif-4/SourceSerif4-Regular.ttf.woff2",
  weight: "400",
  variable: "--fonte-polis",
  display: "swap",
  adjustFontFallback: "Times New Roman",
  preload: false,
});

const DESCRITOR = "transparência e inteligência cívica";

// `noindex` em tudo: nada é público antes da validação do P-16 (ADR 0005). Abrir para os
// buscadores (PRD §12) é uma decisão explícita, na abertura ao público.
export const metadata = {
  title: `polis: ${DESCRITOR}`,
  robots: { index: false, follow: false },
};

// Lê o cookie `tema` no servidor (ADR 0014, fatia 3): o HTML já sai com o tema certo, sem script e
// sem flash. Isso torna a página dinâmica. Sem cookie (ou com valor estranho), o tema é escuro. O
// botão diz o que vai acontecer (o oposto do tema atual) e envia o tema QUE A PESSOA QUER.
export default async function RootLayout({ children }) {
  const tema = temaDoCookie((await cookies()).get("tema")?.value);
  const outro = tema === "claro" ? "escuro" : "claro";
  return (
    <html
      lang="pt-BR"
      data-tema={tema}
      className={`${fonteDoDado.variable} ${fonteDoPolis.variable}`}
    >
      <body>
        <a className="pular" href="#conteudo">
          Pular para o conteúdo
        </a>
        <header className="topo">
          <p>
            <strong>polis</strong>: {DESCRITOR}
          </p>
          <nav aria-label="Principal">
            <a href="/busca/">Buscar</a> <a href="/deputados/">Deputados</a>{" "}
            <a href="/senado/senadores/">Senadores</a>{" "}
            <a href="/senado/votacoes/">Votações do Senado</a>{" "}
            <a href="/senado/processos/">Processos do Senado</a>{" "}
            <a href="/camara/votacoes/">Votações da Câmara</a>{" "}
            <a href="/camara/proposicoes/">Proposições da Câmara</a>
            <form action="/tema/" method="post">
              <button type="submit" name="tema" value={outro}>
                {`Fundo ${outro}`}
              </button>
            </form>
          </nav>
        </header>
        <main id="conteudo" tabIndex={-1}>
          {children}
        </main>
        <footer className="rodape">
          <p>
            polis: {DESCRITOR}. Cada dado mostra a fonte e a data em que foi coletado.
          </p>
        </footer>
      </body>
    </html>
  );
}
