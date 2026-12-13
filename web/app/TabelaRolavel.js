// Tabela larga que (se estima) estoura a coluna a 375 px: a rolagem horizontal mora numa região
// rotulada e focável (brief de design de 2026-12-12, §5, "Muito dado"). O critério é "estoura a
// 375 px", não o número de colunas, e é INFERÊNCIA: o CI não fotografa nenhuma das 4 páginas
// (deputado, processo do Senado, senador). Estão aqui o voto do deputado (6 colunas), o voto do
// senador (5) e as duas tabelas do processo do Senado (4 e 5); as estreitas, entre elas a de votos
// do detalhe da votação do Senado (4 colunas curtas), continuam `<table className="tabela">` sem
// região, porque uma parada de Tab que não rola nada só atrapalha.
// LIMITE: a partir de ~768 px (estimado, não medido) nenhuma das 4 deve estourar, e aí a região
// ainda recebe Tab sem rolar nada. Só CSS não liga o `tabindex` conforme a rolagem existe, e JS no
// cliente está fora do brief; fica como decisão do dono (P-28).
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
