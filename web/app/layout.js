import localFont from "next/font/local";

import "./globals.css";

// Fontes servidas pelo próprio site (ADR 0014, Atualização da Sessão 200): arquivos do release,
// sem alteração (a Source Serif tem Reserved Font Name), com o texto da licença ao lado.
// A Atkinson é a voz do dado e vai no `body`. A Source Serif (voz do polis) só é carregada: nenhum
// seletor a usa ainda (tarefa 3 do brief), então `preload: false`. (Medido no CI: com o Next
// 16.5.0 nenhuma das duas saiu como `<link rel="preload">` em /busca/; o navegador as descobre
// pelo CSS.)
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
  preload: false,
});

const DESCRITOR = "transparência e inteligência cívica";

// `noindex` em tudo: nada é público antes da validação do P-16 (ADR 0005). Abrir para os
// buscadores (PRD §12) é uma decisão explícita, na abertura ao público.
export const metadata = {
  title: `polis: ${DESCRITOR}`,
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }) {
  return (
    <html lang="pt-BR" className={`${fonteDoDado.variable} ${fonteDoPolis.variable}`}>
      <head>
        <link rel="preconnect" href="https://fonts.gstatic.com" />
      </head>
      <body>
        <a className="pular" href="#conteudo">
          Pular para o conteúdo
        </a>
        <header className="topo">
          <p>
            <strong>polis</strong>: {DESCRITOR}
          </p>
          <nav aria-label="Principal">
            <a href="/busca/">Buscar</a> <a href="/senado/votacoes/">Votações do Senado</a>{" "}
            <a href="/senado/processos/">Processos do Senado</a>{" "}
            <a href="/camara/votacoes/">Votações da Câmara</a>{" "}
            <a href="/camara/proposicoes/">Proposições da Câmara</a>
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
