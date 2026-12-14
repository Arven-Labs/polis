// Troca de tema (ADR 0014, Atualização da Sessão 213, fatia 3). O botão do topo faz POST aqui com o
// tema que a pessoa QUER (`tema=claro` ou `tema=escuro`, não "alternar"); a rota grava o cookie e
// responde 303 de volta para a página de origem. Só POST: um GET (prefetch, robô) não muda a
// preferência de ninguém. A `Location` é RELATIVA (o host atrás do Caddy não é confiável aqui) e o
// `Set-Cookie` é escrito à mão, para o teste ler exatamente o que sai.
//
// Endurecimento (relatório do `security-auditor`, Sessão 213): esta é a primeira rota do front que
// lê corpo, então o corpo é só um formulário urlencoded de até 1 KB (lido com teto, sem
// `request.formData()`, que aceita multipart e lê tudo para a memória), e um POST vindo de OUTRO
// site (`Sec-Fetch-Site` diferente de `same-origin`) é recusado: sem isso, uma página qualquer
// gravaria o cookie e escolheria a página de volta.
import { cabecalhoDoCookie, destinoDaVolta, temaValido } from "../../lib/tema.js";

const LIMITE_DO_CORPO = 1024;

function ehFormularioUrlencoded(request) {
  const tipo = (request.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase();
  return tipo === "application/x-www-form-urlencoded";
}

// Texto do corpo, ou `null` se passar do limite (confere o Content-Length antes e o total lido
// depois, porque o corpo pode vir em pedaços, sem Content-Length).
async function lerCorpoComTeto(request) {
  const declarado = Number(request.headers.get("content-length"));
  if (declarado > LIMITE_DO_CORPO) return null;
  const leitor = request.body?.getReader();
  if (!leitor) return "";
  const pedacos = [];
  let total = 0;
  for (;;) {
    const { done, value } = await leitor.read();
    if (done) break;
    total += value.byteLength;
    if (total > LIMITE_DO_CORPO) {
      await leitor.cancel();
      return null;
    }
    pedacos.push(value);
  }
  return new TextDecoder().decode(Buffer.concat(pedacos));
}

export async function GET(request) {
  return POST(request);
}

export async function POST(request) {
  const origem = request.headers.get("sec-fetch-site");
  if (origem !== null && origem !== "same-origin") {
    return new Response("Pedido de outro site.", { status: 403 });
  }
  if (!ehFormularioUrlencoded(request)) {
    return new Response("Envie um formulário urlencoded.", { status: 415 });
  }
  const corpo = await lerCorpoComTeto(request);
  if (corpo === null) {
    return new Response("Corpo grande demais.", { status: 413 });
  }
  const temas = new URLSearchParams(corpo).getAll("tema");
  if (temas.length !== 1 || !temaValido(temas[0])) {
    return new Response("Tema inválido.", { status: 400 });
  }
  const seguro = request.headers.get("x-forwarded-proto") === "https";
  return new Response(null, {
    status: 303,
    headers: {
      location: destinoDaVolta(request.headers.get("referer")),
      "set-cookie": cabecalhoDoCookie(temas[0], seguro),
    },
  });
}
