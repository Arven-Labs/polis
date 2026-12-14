// Tema claro ou escuro (ADR 0014, Atualização da Sessão 213). ESQUELETO da rodada vermelha: as
// funções devolvem o valor mais neutro (escuro, volta para "/", sem cabeçalho) e os testes de
// `tests/tema.test.mjs` caem por asserção. A implementação vem no commit seguinte.

export function temaDoCookie() {
  return "escuro";
}

export function temaValido() {
  return false;
}

export function destinoDaVolta() {
  return "/";
}

export function cabecalhoDoCookie() {
  return "";
}
