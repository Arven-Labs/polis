// As 12 telas semeadas que o job `ponta-a-ponta` fotografa (mesma lista e mesmas alturas do passo
// "Screenshot das páginas" de `.github/workflows/ponta-a-ponta.yml`; se uma mudar, a outra também).
// Caminho com a `/` final e a consulta, como o Next serve; altura da janela da foto, em pixels.
export const TELAS = [
  ["camara/proposicoes/14666/", 2000],
  ["camara/proposicoes/14667/", 2000],
  ["camara/votacoes/9000001-1/", 2000],
  ["camara/proposicoes/14668/", 2000],
  ["camara/proposicoes/14669/", 5000],
  ["camara/votacoes/9000002-1/", 8000],
  ["camara/proposicoes/", 4200],
  ["camara/proposicoes/?ano=2003", 1100],
  ["camara/proposicoes/?pagina=5", 1900],
  ["deputados/57-9100001/", 2400],
  ["senado/senadores/9100002/", 2400],
  ["senado/processos/9100003/", 1500],
];

// O mesmo nome de arquivo do passo do workflow: `/`, `?`, `=` e `&` viram `-`, e a `-` do fim cai.
export const nomeDoArquivo = (caminho) => caminho.replace(/[/?=&]/g, "-").replace(/-+$/, "");
