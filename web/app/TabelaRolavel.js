// Tabela larga (4 a 6 colunas) que estoura a coluna em tela estreita: a rolagem horizontal mora
// numa região rotulada e focável (brief de design de 2026-12-12, §5, "Muito dado"). Só quem rola
// recebe foco: as tabelas estreitas continuam `<table className="tabela">` sem região, porque uma
// parada de Tab que não rola nada só atrapalha.
//
// `legenda` vira o `<caption>` e o `aria-label` da região: um só texto, sem `id` na legenda (os
// testes casam `<caption>LEGENDA</caption>` literal). `children` são o `<thead>` e o `<tbody>`.
// Server Component: nada vai para o navegador em JS.
export default function TabelaRolavel({ legenda, children }) {
  return (
    <div className="rolagem" role="region" aria-label={legenda} tabIndex={0}>
      <table className="tabela">
        <caption>{legenda}</caption>
        {children}
      </table>
    </div>
  );
}
