// Tema claro ou escuro (ADR 0014, Atualização da Sessão 213, fatia 3). Funções puras, sem Next, para
// os testes dizerem o que decidem. A pessoa escolhe por um botão do topo (POST em /tema/); o cookie
// `tema` é de preferência (ADR 0019): só é gravado no clique e não identifica ninguém.

const TEMAS = ["claro", "escuro"];
const UM_ANO_EM_SEGUNDOS = 31_536_000;

// O padrão é escuro: só o texto exato "claro" vale claro (cookie ausente, vazio ou adulterado é escuro).
export function temaDoCookie(valor) {
  return String(valor).toLowerCase() === "claro" ? "claro" : "escuro";
}

// Lista fechada de 2 valores: é tudo o que a rota aceita gravar no cookie.
export function temaValido(valor) {
  return TEMAS.includes(valor);
}

// Um caminho serve de destino se começa com uma barra só: `//host` e `/\host` (que o navegador lê
// como `//host`) mandariam a pessoa para outro site. NÃO decodifica: `/%5Cevil.com` e
// `/%2F%2Fevil.com` ficam codificados na `Location`, o navegador não os decodifica ao resolver e o
// destino é um caminho comum do mesmo site (decodificar abriria `%zz` e dupla decodificação).
// Com esquema http(s) o parser de URL já troca `\` por `/` antes daqui; só em esquema que não é
// especial (`foo:/\evil.com`) o pathname chega como `/\evil.com`.
function caminhoDoMesmoSite(caminho) {
  return caminho.startsWith("/") && !/^\/[/\\]/.test(caminho);
}

// Para onde voltar depois de trocar o tema: o `Referer` do navegador, usando SÓ `pathname + search`
// (nunca a origem nem o fragmento, e a `Location` sai relativa). Sem `Referer`, ilegível ou fora da
// regra acima, volta para "/".
export function destinoDaVolta(referer) {
  let url;
  try {
    url = new URL(referer);
  } catch {
    return "/";
  }
  return caminhoDoMesmoSite(url.pathname) ? url.pathname + url.search : "/";
}

// `Secure` só quando o proxy (Caddy) diz que a conexão original é HTTPS.
export function cabecalhoDoCookie(tema, seguro) {
  if (!temaValido(tema)) throw new Error(`tema inválido: ${String(tema)}`);
  const partes = [`tema=${tema}`, "Path=/", `Max-Age=${UM_ANO_EM_SEGUNDOS}`, "SameSite=Lax", "HttpOnly"];
  if (seguro) partes.push("Secure");
  return partes.join("; ");
}
