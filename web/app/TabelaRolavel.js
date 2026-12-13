// Tabela larga que estoura a coluna a 375 px: a rolagem horizontal mora numa região rotulada e
// focável (brief de design de 2026-12-12, §5, "Muito dado"). O critério é "estoura a 375 px", não
// o número de colunas. Medido nas fotos do CI com dado sintético (PR #1044, run 49133807448): o
// voto do deputado (6 colunas), o voto do senador (5) e as Votações do processo do Senado (5)
// estouram; os Informes do processo (4) cabem e não precisam da região (decisão do dono, P-28).
// As estreitas, entre elas a de votos do detalhe da votação do Senado (4 colunas curtas), continuam
// `<table className="tabela">` sem região, porque uma parada de Tab que não rola nada só atrapalha.
// LIMITE: a 1440 px (foto) o deputado e o processo cabem inteiros e a região ainda recebe Tab sem
// rolar nada. Só CSS não liga o `tabindex` conforme a rolagem existe, e JS no cliente está fora do
// brief; fica como decisão do dono (P-28). A legenda rola junto com a tabela e sai cortada a 375 px.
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
