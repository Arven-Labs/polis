// ESQUELETO da rodada vermelha: a rota recusa tudo. A implementação (grava o cookie e responde 303)
// vem no commit seguinte.
export function POST() {
  return new Response(null, { status: 405 });
}
