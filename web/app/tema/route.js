// Troca de tema (ADR 0014, Atualização da Sessão 213, fatia 3). O botão do topo faz POST aqui com o
// tema que a pessoa QUER (`tema=claro` ou `tema=escuro`, não "alternar"); a rota grava o cookie e
// responde 303 de volta para a página de origem. Só POST: um GET (prefetch, robô) não muda a
// preferência de ninguém. A `Location` é RELATIVA (o host atrás do Caddy não é confiável aqui) e o
// `Set-Cookie` é escrito à mão, para o teste ler exatamente o que sai.
import { cabecalhoDoCookie, destinoDaVolta, temaValido } from "../../lib/tema.js";

export async function POST(request) {
  let temas;
  try {
    temas = (await request.formData()).getAll("tema");
  } catch {
    temas = [];
  }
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
