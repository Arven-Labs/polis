// Tabela larga que estoura a coluna a 375 px: a rolagem horizontal mora numa região rotulada e
// focável (brief de design de 2026-12-12, §5, "Muito dado"). O critério é "estoura a 375 px", não
// o número de colunas. Medido nas fotos do CI com dado sintético (PR #1044, run 49133807448): o
// voto do deputado (6 colunas), o voto do senador (5) e as Votações do processo do Senado (5)
// estouram e usam esta região; os Informes do processo (4) cabem e são uma tabela simples
// (decisão do dono, Sessão 223).
// As estreitas, entre elas a de votos do detalhe da votação do Senado (4 colunas curtas), continuam
// `<table className="tabela">` sem região, porque uma parada de Tab que não rola nada só atrapalha;
// desde a Sessão 224 `.tabela` é `display: table` nativo (sem `overflow-x` próprio), e as células
// quebram palavra longa (`overflow-wrap: anywhere`). LIMITE: a 1440 px (foto) o deputado e o
// processo cabem inteiros e a região ainda recebe Tab sem rolar nada; decisão do dono (Sessão 224):
// manter sempre focável, porque só CSS não liga o `tabindex` conforme a rolagem existe e JS no
// cliente está fora do brief. Em CSS (`.rolagem`, `globals.css`): sombras de borda avisam que há
// colunas escondidas e a legenda não passa da largura da região (`max-width`) e fica à esquerda
// (`sticky`). A foto do CI (rolagem em 0) mostra a sombra direita e a largura da legenda; `sticky`,
// a sombra esquerda e o fim da rolagem foram medidos nas Sessões 244, 245 e 247 (PRs de medição
// #1312, #1314 e #1318, fechados sem merge): na tabela do deputado, na do senador e nas Votações do
// processo a legenda fica presa à esquerda ao rolar, a sombra esquerda aparece e a direita some no
// fim, e a última célula fica visível. Chrome e Firefox 161.0 do runner, dado sintético.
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
