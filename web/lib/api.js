// Cliente da API interna do Django (ADR 0015, decisão 2). Só roda no servidor.
import { cache } from "react";

// Os padrões abaixo copiam os das rotas do Django (`apps/elections/urls.py` e
// `apps/legislature/urls.py`). O [0-9] explícito só espelha a rota: o `\d` do JS sem a flag `u` já
// casava só ASCII. O que mudou de fato é a recusa de zero à esquerda e de `0` nos ids. O id da URL
// só segue para a API depois de casar aqui; o resto vira 404 sem chamar a API.
// Ciclo de 4 dígitos e SQ_CANDIDATO de 1 a 12 dígitos, sem zero à esquerda (o ciclo não tem essa regra).
const PADRAO_DO_ID = /^[0-9]{4}-[1-9][0-9]{0,11}$/;
// Legislatura e id da Câmara, de 1 a 9 dígitos cada, sem zero à esquerda.
const PADRAO_DO_ID_DO_DEPUTADO = /^[1-9][0-9]{0,8}-[1-9][0-9]{0,8}$/;
const TEMPO_LIMITE_PADRAO_MS = 5000;

export function idValido(id) {
  return PADRAO_DO_ID.test(id);
}

export function idDeDeputadoValido(id) {
  return PADRAO_DO_ID_DO_DEPUTADO.test(id);
}

// A mensagem nunca leva o endereço da API nem o texto de erro dela.
export class ErroDaApi extends Error {}

function tempoLimiteMs() {
  const configurado = Number(process.env.API_TIMEOUT_MS);
  return configurado > 0 ? configurado : TEMPO_LIMITE_PADRAO_MS;
}

const MAX_CARACTERES_DA_CONSULTA = 100;

// O que o usuário digitou, pronto para ir à API: só o primeiro `q` se vier repetido, sem espaços
// nas pontas e cortado em 100 caracteres (a API corta de novo; aqui evita uma URL enorme).
// Vazio quer dizer "não busque".
export function prepararConsulta(valor) {
  const texto = Array.isArray(valor) ? valor[0] : valor;
  if (typeof texto !== "string") return "";
  return Array.from(texto.trim()).slice(0, MAX_CARACTERES_DA_CONSULTA).join("").trim();
}

// As 27 unidades da federação, as mesmas que a API aceita (`apps/elections/search.py`).
export const UFS = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split(
  " ",
);
const MAX_CARACTERES_DO_PARTIDO = 20; // tamanho do campo `party_acronym` na API

function primeiroTexto(valor) {
  const texto = Array.isArray(valor) ? valor[0] : valor;
  return typeof texto === "string" ? texto : "";
}

// A UF que vai à API: só uma das 27, em caixa alta. Qualquer outra coisa vira "" (sem filtro) para o
// `select` e a lista dizerem a mesma verdade na tela; a API, por sua vez, devolve vazio para UF
// inválida (contrato do PR #74), que é o que um cliente qualquer dela vê.
export function prepararUf(valor) {
  const uf = primeiroTexto(valor).trim().toUpperCase();
  return UFS.includes(uf) ? uf : "";
}

// A sigla do partido que vai à API: primeiro valor, sem espaços nas pontas, cortada em 20.
export function prepararPartido(valor) {
  return Array.from(primeiroTexto(valor).trim())
    .slice(0, MAX_CARACTERES_DO_PARTIDO)
    .join("")
    .trim();
}

function textoOuNulo(valor) {
  return valor === null || typeof valor === "string";
}

function resultadoValido(item) {
  return (
    typeof item?.nome === "string" &&
    typeof item.id === "string" &&
    idValido(item.id) &&
    Number.isInteger(item.ciclo) &&
    typeof item.aproximado === "boolean" &&
    textoOuNulo(item.uf) &&
    textoOuNulo(item.partido)
  );
}

// Busca pessoas pelo nome de urna (ADR 0016). O `id` de cada resultado vira `href`, então só
// passa se tiver o formato `<ciclo>-<sq>`; qualquer coisa fora do formato recusa a resposta toda.
export async function buscarPessoas(consulta, { uf = "", partido = "" } = {}) {
  let resposta;
  try {
    // Só o que está preenchido, sempre nesta ordem: sem filtro a chamada é a de antes dos filtros.
    const parametros = new URLSearchParams({ q: consulta });
    if (uf) parametros.set("uf", uf);
    if (partido) parametros.set("partido", partido);
    resposta = await fetch(`${process.env.API_URL}/internal/v1/busca/?${parametros}`, {
      cache: "no-store",
      headers: { accept: "application/json" },
      signal: AbortSignal.timeout(tempoLimiteMs()),
    });
  } catch {
    throw new ErroDaApi("falha ao falar com a API");
  }

  if (!resposta.ok) throw new ErroDaApi(`a API respondeu ${resposta.status}`);

  let corpo;
  try {
    corpo = await resposta.json();
  } catch {
    throw new ErroDaApi("a API devolveu algo que não é JSON");
  }
  if (!Array.isArray(corpo?.resultados) || !corpo.resultados.every(resultadoValido)) {
    throw new ErroDaApi("a API devolveu uma busca fora do formato esperado");
  }
  return corpo.resultados;
}

// `cache` do React: o título e a página pedem o mesmo perfil, mas a API é chamada uma vez só
// por requisição. O dado em si nunca fica em cache (`no-store`): quem a fonte retirar some na hora.
export const buscarPerfil = cache(async (id) => {
  if (!idValido(id)) return null;

  let resposta;
  try {
    resposta = await fetch(`${process.env.API_URL}/internal/v1/pessoas/${id}/`, {
      cache: "no-store",
      headers: { accept: "application/json" },
      signal: AbortSignal.timeout(tempoLimiteMs()),
    });
  } catch {
    throw new ErroDaApi("falha ao falar com a API");
  }

  if (resposta.status === 404) return null;
  if (!resposta.ok) throw new ErroDaApi(`a API respondeu ${resposta.status}`);

  let perfil;
  try {
    perfil = await resposta.json();
  } catch {
    throw new ErroDaApi("a API devolveu algo que não é JSON");
  }
  if (typeof perfil?.pessoa?.nome !== "string" || !Array.isArray(perfil.candidaturas)) {
    throw new ErroDaApi("a API devolveu um perfil fora do formato esperado");
  }
  // Os votos (ADR 0039) são o único campo da candidatura que a página usa em conta: valor ruim
  // recusa a resposta inteira, como nas telas de votações, em vez de mostrar número errado.
  if (!perfil.candidaturas.every((candidatura) => votosValidos(candidatura?.votos))) {
    throw new ErroDaApi("a API devolveu votos fora do formato esperado");
  }
  // A marca do cargo sem votos na fonte decide uma nota na tela: só um booleano de verdade vale.
  if (!perfil.candidaturas.every((candidatura) => typeof candidatura?.cargo_sem_votos_na_fonte === "boolean")) {
    throw new ErroDaApi("a API devolveu a marca do cargo fora do formato esperado");
  }
  // A nota do titular sem linha de votos mostra a data do arquivo: `null` ou um instante válido.
  if (!perfil.candidaturas.every((candidatura) => semVotosNaFonteValido(candidatura?.sem_votos_na_fonte))) {
    throw new ErroDaApi("a API devolveu a nota de votos ausentes fora do formato esperado");
  }
  return perfil;
});

// Instante ISO com hora e fuso, como a API manda (`isoformat()`): "2026-12-05T11:31:38+00:00".
// Só o `Date` aceitaria "2026" e "2026-12-05" (este vira 00:00 UTC e a página mostraria o dia antes).
const INSTANTE_ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$/;

// `null` (sem nota) ou `{ gerado_pela_fonte_em }` com um instante válido. Ausente recusa.
function semVotosNaFonteValido(nota) {
  if (nota === null) return true;
  const geradoEm = nota?.gerado_pela_fonte_em;
  return (
    typeof geradoEm === "string" &&
    INSTANTE_ISO.test(geradoEm) &&
    !Number.isNaN(new Date(geradoEm).getTime())
  );
}

// Igual ao `max_length` de `CandidacyVotes.destination` (apps/elections/models.py): se um crescer,
// o outro tem de crescer junto, senão todo perfil com a destinação nova dá 500.
const TAMANHO_MAXIMO_DA_DESTINACAO = 40;

// `null` quando a fonte não trouxe linha de votos da candidatura (nunca zero); senão, dois
// inteiros não negativos com válidos <= nominais, a destinação (rótulo do TSE, ou `null` numa
// carga antiga) e a origem própria dos votos.
function votosValidos(votos) {
  if (votos === null) return true;
  return (
    Number.isSafeInteger(votos?.nominais) &&
    votos.nominais >= 0 &&
    Number.isSafeInteger(votos.validos) &&
    votos.validos >= 0 &&
    votos.validos <= votos.nominais &&
    destinacaoValida(votos.destinacao) &&
    atribuicaoValida(votos.atribuicao)
  );
}

function destinacaoValida(destinacao) {
  if (destinacao === null) return true;
  return (
    typeof destinacao === "string" &&
    destinacao.trim() !== "" &&
    destinacao.length <= TAMANHO_MAXIMO_DA_DESTINACAO
  );
}

// Ligação confirmada parlamentar × pessoa do TSE (ADR 0047): só os ids para montar o link para
// `/pessoas/<ciclo>-<id>/`. Um valor fora do formato recusa a resposta inteira, para nunca virar
// `href` algo que não veio da API.
function pessoaNoTseValida(item) {
  return (
    Number.isInteger(item?.ciclo) &&
    Number.isInteger(item?.id_tse) &&
    idValido(`${item.ciclo}-${item.id_tse}`)
  );
}

// Período de votações com a mesma sigla (ADR 0027, Atualização): datas `aaaa-mm-dd`, que comparam
// como texto.
function periodoDePartidoValido(item) {
  return (
    typeof item?.partido === "string" &&
    item.partido !== "" &&
    dataValida(item.primeiro_voto) &&
    dataValida(item.ultimo_voto) &&
    item.primeiro_voto <= item.ultimo_voto
  );
}

function perfilDeDeputadoValido(perfil) {
  const { deputado, atribuicao } = perfil ?? {};
  return (
    typeof deputado?.nome === "string" &&
    Number.isInteger(deputado.legislatura) &&
    Number.isInteger(deputado.id_camara) &&
    textoOuNulo(deputado.partido) &&
    typeof deputado.uf === "string" &&
    Array.isArray(perfil?.pessoas_no_tse) &&
    perfil.pessoas_no_tse.every(pessoaNoTseValida) &&
    Array.isArray(perfil.partidos_nos_votos) &&
    perfil.partidos_nos_votos.every(periodoDePartidoValido) &&
    typeof atribuicao?.fonte === "string" &&
    typeof atribuicao.conjunto === "string"
  );
}

// Código do Senado (da votação e do senador), de 1 a 9 dígitos sem zero à esquerda: o padrão das
// rotas `senado/votacoes/<code>/` e `senadores/<senate_id>/` do Django.
const PADRAO_DO_CODIGO_DO_SENADO = /^[1-9][0-9]{0,8}$/;
// Página da lista: de 1 a 4 dígitos ASCII, sem zero à esquerda (a regra do `?pagina=` da API, ADR 0030).
const PADRAO_DA_PAGINA = /^[1-9][0-9]{0,3}$/;

export function codigoDeVotacaoValido(codigo) {
  return PADRAO_DO_CODIGO_DO_SENADO.test(codigo);
}

// A página que vai à API: a que o usuário pediu, se válida; qualquer outra coisa vira a 1.
export function prepararPagina(valor) {
  const texto = primeiroTexto(valor);
  return PADRAO_DA_PAGINA.test(texto) ? Number(texto) : 1;
}

// GET na API interna: `null` no 404; qualquer outra falha vira `ErroDaApi` sem o endereço.
async function lerDaApi(caminho) {
  let resposta;
  try {
    resposta = await fetch(`${process.env.API_URL}${caminho}`, {
      cache: "no-store",
      headers: { accept: "application/json" },
      signal: AbortSignal.timeout(tempoLimiteMs()),
    });
  } catch {
    throw new ErroDaApi("falha ao falar com a API");
  }
  if (resposta.status === 404) return null;
  if (!resposta.ok) throw new ErroDaApi(`a API respondeu ${resposta.status}`);
  try {
    return await resposta.json();
  } catch {
    throw new ErroDaApi("a API devolveu algo que não é JSON");
  }
}

function atribuicaoValida(atribuicao) {
  return typeof atribuicao?.fonte === "string" && typeof atribuicao.conjunto === "string";
}

// O `codigo` vira `href` na lista, então só o que a rota do detalhe aceita.
function itemDaListaValido(item) {
  return (
    Number.isInteger(item?.codigo) &&
    codigoDeVotacaoValido(String(item.codigo)) &&
    dataValida(item.data) &&
    typeof item.identificacao === "string" &&
    typeof item.ementa === "string" &&
    typeof item.resultado === "string" &&
    typeof item.secreta === "boolean"
  );
}

function listaDeVotacoesValida(corpo) {
  return (
    Array.isArray(corpo?.votacoes) &&
    corpo.votacoes.every(itemDaListaValido) &&
    Number.isInteger(corpo.pagina) &&
    Number.isInteger(corpo.total_paginas) &&
    (corpo.atribuicao === null || atribuicaoValida(corpo.atribuicao))
  );
}

// A lista nunca é 404 na API; se vier, é erro.
export async function buscarVotacoesDoSenado(pagina) {
  const corpo = await lerDaApi(`/internal/v1/senado/votacoes/?pagina=${pagina}`);
  if (!listaDeVotacoesValida(corpo)) {
    throw new ErroDaApi("a API devolveu uma lista de votações fora do formato esperado");
  }
  return corpo;
}

// Com `tem_perfil`, o `id_senado` vira `href`, então só o que a rota do perfil aceita. Sem perfil,
// o id só aparece em texto (ou nem isso) e um inteiro qualquer do banco é aceito.
function votanteValido(item) {
  return (
    Number.isInteger(item?.id_senado) &&
    typeof item.nome === "string" &&
    textoOuNulo(item.partido) &&
    typeof item.uf === "string" &&
    typeof item.sigla === "string" &&
    typeof item.tem_perfil === "boolean" &&
    (!item.tem_perfil || codigoDeSenadorValido(String(item.id_senado)))
  );
}

function contagemValida(contagem) {
  return (
    contagem !== null &&
    typeof contagem === "object" &&
    !Array.isArray(contagem) &&
    Object.values(contagem).every(Number.isInteger)
  );
}

function inteiroOuNulo(valor) {
  return valor === null || Number.isInteger(valor);
}

// A secreta só pode vir com `participacao` e a aberta só com `votos` (ADR 0030, decisão 2). O que
// misturar as formas é recusado inteiro: a página prefere quebrar a mostrar "Votou" como voto.
function detalheDeVotacaoValido(corpo) {
  const votacao = corpo?.votacao;
  if (typeof votacao?.secreta !== "boolean") return false;
  const chaveCerta = votacao.secreta ? "participacao" : "votos";
  const chaveErrada = votacao.secreta ? "votos" : "participacao";
  const totais = votacao.totais_da_fonte;
  return (
    Number.isInteger(votacao.codigo) &&
    dataValida(votacao.data) &&
    typeof votacao.identificacao === "string" &&
    typeof votacao.ementa === "string" &&
    typeof votacao.resultado === "string" &&
    Number.isInteger(votacao.id_processo) &&
    typeof votacao.tem_processo === "boolean" &&
    inteiroOuNulo(totais?.sim) &&
    inteiroOuNulo(totais.nao) &&
    inteiroOuNulo(totais.abstencao) &&
    !Object.hasOwn(corpo, chaveErrada) &&
    Array.isArray(corpo[chaveCerta]) &&
    corpo[chaveCerta].every(votanteValido) &&
    contagemValida(corpo.contagem_por_sigla) &&
    atribuicaoValida(corpo.atribuicao)
  );
}

// Mesmo desenho de `buscarPerfil`: uma chamada por requisição, nunca em cache de dado.
export const buscarVotacaoDoSenado = cache(async (codigo) => {
  if (!codigoDeVotacaoValido(codigo)) return null;
  const corpo = await lerDaApi(`/internal/v1/senado/votacoes/${codigo}/`);
  if (corpo === null) return null;
  if (!detalheDeVotacaoValido(corpo)) {
    throw new ErroDaApi("a API devolveu uma votação fora do formato esperado");
  }
  return corpo;
});

// Código do senador no Senado: o mesmo padrão do código da votação.
export function codigoDeSenadorValido(codigo) {
  return PADRAO_DO_CODIGO_DO_SENADO.test(codigo);
}

function perfilDeSenadorValido(corpo) {
  const senador = corpo?.senador;
  return (
    Number.isInteger(senador?.id_senado) &&
    typeof senador.nome === "string" &&
    textoOuNulo(senador.partido) &&
    typeof senador.uf === "string" &&
    typeof senador.em_exercicio === "boolean" &&
    textoOuNulo(senador.saiu_da_lista_em) &&
    Array.isArray(corpo?.pessoas_no_tse) &&
    corpo.pessoas_no_tse.every(pessoaNoTseValida) &&
    Array.isArray(corpo.partidos_nos_votos) &&
    corpo.partidos_nos_votos.every(periodoDePartidoValido) &&
    atribuicaoValida(corpo.atribuicao)
  );
}

// Mesmo desenho de `buscarVotacaoDoSenado`: uma chamada por requisição, nunca em cache de dado.
export const buscarSenador = cache(async (codigo) => {
  if (!codigoDeSenadorValido(codigo)) return null;
  const corpo = await lerDaApi(`/internal/v1/senadores/${codigo}/`);
  if (corpo === null) return null;
  if (!perfilDeSenadorValido(corpo)) {
    throw new ErroDaApi("a API devolveu um senador fora do formato esperado");
  }
  return corpo;
});

function deputadoLigadoValido(item) {
  return (
    Number.isInteger(item?.legislatura) &&
    Number.isInteger(item?.id_camara) &&
    idDeDeputadoValido(`${item.legislatura}-${item.id_camara}`)
  );
}

function senadorLigadoValido(item) {
  return (
    Number.isInteger(item?.id_senado) && codigoDeSenadorValido(String(item.id_senado))
  );
}

function parlamentaresDaPessoaValidos(corpo) {
  return (
    Array.isArray(corpo?.deputados) &&
    corpo.deputados.every(deputadoLigadoValido) &&
    Array.isArray(corpo?.senadores) &&
    corpo.senadores.every(senadorLigadoValido)
  );
}

// Chamada só depois de o perfil da pessoa existir: 404 aqui é incoerência da API, então vira erro.
export const buscarParlamentaresDaPessoa = cache(async (id) => {
  if (!idValido(id)) {
    throw new ErroDaApi("identificador de pessoa inválido");
  }
  const corpo = await lerDaApi(`/internal/v1/pessoas/${id}/parlamentares/`);
  if (!parlamentaresDaPessoaValidos(corpo)) {
    throw new ErroDaApi("a API devolveu parlamentares fora do formato esperado");
  }
  return corpo;
});

// A votação secreta só pode vir com `participacao` e a aberta só com `voto` (ADR 0030, emenda 7,
// a decisão 2 por item). O que misturar as formas é recusado inteiro: a página prefere quebrar a
// mostrar "Votou" como se fosse um voto. O `codigo` vira `href`, então só o que a rota da votação
// aceita.
function itemDoHistoricoValido(item) {
  if (typeof item?.secreta !== "boolean") return false;
  const chaveCerta = item.secreta ? "participacao" : "voto";
  const chaveErrada = item.secreta ? "voto" : "participacao";
  return (
    Number.isInteger(item.codigo) &&
    codigoDeVotacaoValido(String(item.codigo)) &&
    dataValida(item.data) &&
    typeof item.identificacao === "string" &&
    typeof item.ementa === "string" &&
    typeof item.resultado === "string" &&
    textoOuNulo(item.partido) &&
    typeof item.uf === "string" &&
    typeof item[chaveCerta] === "string" &&
    !Object.hasOwn(item, chaveErrada)
  );
}

function historicoDeVotosValido(corpo) {
  return (
    Number.isInteger(corpo?.senador?.id_senado) &&
    typeof corpo.senador.nome === "string" &&
    Array.isArray(corpo.votos) &&
    corpo.votos.every(itemDoHistoricoValido) &&
    Number.isInteger(corpo.pagina) &&
    Number.isInteger(corpo.total_paginas) &&
    (corpo.atribuicao === null || atribuicaoValida(corpo.atribuicao))
  );
}

// Chamada só depois de o perfil existir: 404 aqui é incoerência da API, então vira erro.
export async function buscarVotosDoSenador(codigo, pagina) {
  const corpo = await lerDaApi(`/internal/v1/senadores/${codigo}/votos/?pagina=${pagina}`);
  if (!historicoDeVotosValido(corpo)) {
    throw new ErroDaApi("a API devolveu um histórico de votos fora do formato esperado");
  }
  return corpo;
}

// `voto` nulo é "sem posição registrada" na fonte; `aprovacao` e `partido` também podem ser nulos.
function votoDeDeputadoValido(item) {
  return (
    typeof item?.id === "string" &&
    dataValida(item.data) &&
    typeof item.orgao === "string" &&
    typeof item.descricao === "string" &&
    textoOuNulo(item.aprovacao) &&
    Number.isInteger(item.id_proposicao) &&
    textoOuNulo(item.partido) &&
    textoOuNulo(item.voto)
  );
}

// As duas atribuições (votos e votações) existem juntas e só numa página com votos: a API as tira
// da mesma lista (ADR 0032, emenda 2). Uma só, ou alguma com a lista vazia, é resposta incoerente.
function votosDoDeputadoValidos(corpo) {
  return (
    Number.isInteger(corpo?.deputado?.legislatura) &&
    Number.isInteger(corpo.deputado.id_camara) &&
    typeof corpo.deputado.nome === "string" &&
    Array.isArray(corpo.votos) &&
    corpo.votos.every(votoDeDeputadoValido) &&
    Number.isInteger(corpo.pagina) &&
    Number.isInteger(corpo.total_paginas) &&
    (corpo.votos.length > 0) === (corpo.atribuicao_dos_votos !== null) &&
    (corpo.votos.length > 0) === (corpo.atribuicao_das_votacoes !== null) &&
    (corpo.votos.length === 0 ||
      (atribuicaoValida(corpo.atribuicao_dos_votos) &&
        atribuicaoValida(corpo.atribuicao_das_votacoes)))
  );
}

// Chamada só depois de o perfil existir: 404 aqui é incoerência da API, então vira erro.
export async function buscarVotosDoDeputado(id, pagina) {
  const corpo = await lerDaApi(`/internal/v1/deputados/${id}/votos/?pagina=${pagina}`);
  if (!votosDoDeputadoValidos(corpo)) {
    throw new ErroDaApi("a API devolveu os votos do deputado fora do formato esperado");
  }
  return corpo;
}

// Id da votação da Câmara: texto `<n>-<m>`, de 1 a 10 dígitos ASCII de cada lado e até 20 caracteres
// no total (o `varchar(20)` do banco), como a rota `camara/votacoes/<id>/` (ADR 0032, decisão 4).
// Zero à esquerda é válido: o id é texto, e `01-2` e `1-2` são registros distintos.
const PADRAO_DA_VOTACAO_DA_CAMARA = /^(?=[0-9-]{3,20}$)[0-9]{1,10}-[0-9]{1,10}$/;

export function idDeVotacaoDaCamaraValido(id) {
  return PADRAO_DA_VOTACAO_DA_CAMARA.test(id);
}

function totaisDaFonteValidos(totais) {
  return (
    Number.isInteger(totais?.sim) && Number.isInteger(totais.nao) && Number.isInteger(totais.outros)
  );
}

// Texto não vazio ou nulo: onde o contrato diz "vazio sai `null`, nunca a string vazia" (ADR 0032,
// decisão 6), uma string vazia é dado que a API não manda.
function textoNaoVazioOuNulo(valor) {
  return valor === null || (typeof valor === "string" && valor !== "");
}

// Os campos que a lista e o detalhe têm em comum. `aprovacao` é texto ou nulo (a chave sempre vem).
// O id vira `href` na lista, então só o formato que a rota aceita passa.
function votacaoDaCamaraValida(votacao) {
  return (
    typeof votacao?.id === "string" &&
    idDeVotacaoDaCamaraValido(votacao.id) &&
    dataValida(votacao.data) &&
    typeof votacao.orgao === "string" &&
    textoOuNulo(votacao.aprovacao) &&
    totaisDaFonteValidos(votacao.totais_da_fonte) &&
    typeof votacao.descricao === "string" &&
    Number.isInteger(votacao.id_proposicao)
  );
}

function itemDaListaDaCamaraValido(item) {
  return votacaoDaCamaraValida(item) && typeof item.tem_votos_nominais === "boolean";
}

function listaDeVotacoesDaCamaraValida(corpo) {
  return (
    Array.isArray(corpo?.votacoes) &&
    corpo.votacoes.every(itemDaListaDaCamaraValido) &&
    Number.isInteger(corpo.pagina) &&
    Number.isInteger(corpo.total_paginas) &&
    (corpo.atribuicao === null || atribuicaoValida(corpo.atribuicao))
  );
}

// A lista nunca é 404 na API; se vier, é erro.
export async function buscarVotacoesDaCamara(pagina) {
  const corpo = await lerDaApi(`/internal/v1/camara/votacoes/?pagina=${pagina}`);
  if (!listaDeVotacoesDaCamaraValida(corpo)) {
    throw new ErroDaApi("a API devolveu uma lista de votações da Câmara fora do formato esperado");
  }
  return corpo;
}

// `voto` e `partido` nulos são ausência na fonte (a chave sempre vem, nunca `""`). `nome` só vem com
// perfil (ADR 0032, decisão 7): `tem_perfil` e `nome` têm de concordar, senão sairia um link sem
// texto ou um nome sem link. O link do perfil só existe para o par que a rota do deputado aceita.
function votoNominalValido(item) {
  return (
    Number.isInteger(item?.legislatura) &&
    Number.isInteger(item.id_camara) &&
    textoNaoVazioOuNulo(item.partido) &&
    textoNaoVazioOuNulo(item.voto) &&
    typeof item.tem_perfil === "boolean" &&
    textoNaoVazioOuNulo(item.nome) &&
    item.tem_perfil === (item.nome !== null) &&
    (!item.tem_perfil || idDeDeputadoValido(`${item.legislatura}-${item.id_camara}`))
  );
}

function contagemPorVotoValida(contagem) {
  return (
    Array.isArray(contagem) &&
    contagem.every((item) => textoOuNulo(item?.voto) && Number.isInteger(item.quantidade))
  );
}

const ID_MAXIMO_DE_PROPOSICAO = 2 ** 31 - 1; // o maior que o banco guarda (ADR 0035)

// Os campos de uma proposição da Câmara (ADR 0032, emenda 5; ADR 0035). `ano` e `ementa` vazios
// saem `null`, nunca `""` nem chave ausente. O `id_camara` vira `href` na busca e na votação, então
// só o que a rota do detalhe aceita (até int32 no banco).
function camposDaProposicaoValidos(item) {
  return (
    Number.isInteger(item?.id_camara) &&
    item.id_camara >= 1 &&
    item.id_camara <= ID_MAXIMO_DE_PROPOSICAO + 1 &&
    typeof item.titulo === "string" &&
    item.titulo !== "" &&
    typeof item.tipo === "string" &&
    Number.isInteger(item.numero) &&
    (item.ano === null || Number.isInteger(item.ano)) &&
    textoNaoVazioOuNulo(item.ementa)
  );
}

// Uma proposição da votação. `origem` é validada e não mostrada: o significado dela não foi
// verificado. `total_tramitacoes` (emenda 6, ADR 0035) é um inteiro, e zero é zero, não "sem valor".
function proposicaoDaCamaraValida(item) {
  return (
    camposDaProposicaoValidos(item) &&
    typeof item.origem === "string" &&
    Number.isInteger(item.total_tramitacoes) &&
    item.total_tramitacoes >= 0
  );
}

// `atribuicao_das_proposicoes` nula quer dizer "não há proposições" e só nesse caso (emenda 5, item 6).
function proposicoesDaCamaraValidas(corpo) {
  if (!Array.isArray(corpo.proposicoes) || !corpo.proposicoes.every(proposicaoDaCamaraValida)) {
    return false;
  }
  return corpo.atribuicao_das_proposicoes === null
    ? corpo.proposicoes.length === 0
    : corpo.proposicoes.length > 0 && atribuicaoValida(corpo.atribuicao_das_proposicoes);
}

// `atribuicao_dos_votos` nula quer dizer "não há votos" e só nesse caso (ADR 0032, decisão 5); a
// contagem é calculada a partir dos votos, então só é vazia quando eles são. Ausente é recusado.
function detalheDeVotacaoDaCamaraValido(corpo) {
  const temVotos = Array.isArray(corpo?.votos) && corpo.votos.length > 0;
  return (
    votacaoDaCamaraValida(corpo?.votacao) &&
    Array.isArray(corpo.votos) &&
    corpo.votos.every(votoNominalValido) &&
    contagemPorVotoValida(corpo.contagem_por_voto) &&
    (corpo.contagem_por_voto.length > 0) === temVotos &&
    atribuicaoValida(corpo.atribuicao) &&
    (corpo.atribuicao_dos_votos === null
      ? !temVotos
      : temVotos && atribuicaoValida(corpo.atribuicao_dos_votos)) &&
    proposicoesDaCamaraValidas(corpo)
  );
}

// Mesmo desenho de `buscarVotacaoDoSenado`: uma chamada por requisição, nunca em cache de dado.
export const buscarVotacaoDaCamara = cache(async (id) => {
  if (!idDeVotacaoDaCamaraValido(id)) return null;
  const corpo = await lerDaApi(`/internal/v1/camara/votacoes/${id}/`);
  if (corpo === null) return null;
  if (!detalheDeVotacaoDaCamaraValido(corpo)) {
    throw new ErroDaApi("a API devolveu uma votação da Câmara fora do formato esperado");
  }
  return corpo;
});

// O id da proposição da Câmara (ADR 0035): forma canônica, sem zero à esquerda e só dígitos ASCII.
const PADRAO_DA_PROPOSICAO_DA_CAMARA = /^[1-9][0-9]{0,9}$/;

export function idDeProposicaoDaCamaraValido(id) {
  return typeof id === "string" && PADRAO_DA_PROPOSICAO_DA_CAMARA.test(id);
}

// Filtros da lista de proposições da Câmara (ADR 0040): as mesmas regras da API, que recusa o
// que sair delas com 400. Vazio quer dizer "sem filtro" (o formulário GET manda os três campos).
const PADRAO_DO_TIPO_DE_PROPOSICAO = /^[A-Za-z][A-Za-z0-9-]{0,9}$/;
const PADRAO_DO_ANO_DE_PROPOSICAO = /^[0-9]{4}$/;
const PADRAO_DO_NUMERO_DE_PROPOSICAO = /^(0|[1-9][0-9]{0,8})$/;
const FILTROS_DE_PROPOSICOES = [
  ["tipo", PADRAO_DO_TIPO_DE_PROPOSICAO],
  ["ano", PADRAO_DO_ANO_DE_PROPOSICAO],
  ["numero", PADRAO_DO_NUMERO_DE_PROPOSICAO],
];

// Só espaço, tabulação e quebra de linha das pontas (colar "PL " ou "2024\n"); o `trim()` do JS
// tiraria também NBSP e outros separadores Unicode, que a API recusaria. O `(?<!…)` faz a ponta
// final só começar no primeiro branco de uma sequência: sem ele o custo cresce com o quadrado do
// tamanho (P-32), e o texto vem da URL.
const PONTAS_EM_BRANCO = /^[ \t\r\n]+|(?<![ \t\r\n])[ \t\r\n]+$/g;

// `valores`: só os filtros válidos e não vazios, na ordem que vai à API. `digitados`: o que o
// usuário escreveu, sem as pontas em branco, para o formulário devolver o campo. `invalido`:
// algum campo preenchido fora do padrão; a página avisa e não consulta a API. Campo só de
// espaços vale como vazio (sem filtro), como o campo vazio do formulário.
export function prepararFiltrosDeProposicoes(parametros) {
  return prepararFiltros(parametros, FILTROS_DE_PROPOSICOES);
}

// Os processos do Senado (ADR 0041) filtram só por sigla e ano de apresentação, com as mesmas
// regras; um `numero` na URL não é filtro e some.
// A sigla aceita o ponto (`R.S`, `R.C` existem) e o ano é o de uma data, então `0000` não vale.
const PADRAO_DO_TIPO_DE_PROCESSO = /^[A-Za-z][A-Za-z0-9.-]{0,9}$/;
const PADRAO_DO_ANO_DE_APRESENTACAO = /^(?!0000)[0-9]{4}$/;
const FILTROS_DE_PROCESSOS = [
  ["tipo", PADRAO_DO_TIPO_DE_PROCESSO],
  ["ano", PADRAO_DO_ANO_DE_APRESENTACAO],
];

export function prepararFiltrosDeProcessos(parametros) {
  return prepararFiltros(parametros, FILTROS_DE_PROCESSOS);
}

// A sigla do partido na lista de deputados: o mesmo padrão de `_PARTY_FILTER`, em
// `apps/legislature/views.py` (ADR 0044). `web/tests/deputados-lista.test.mjs` compara os dois.
const LETRA = "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff";
const PADRAO_DO_PARTIDO_DE_DEPUTADO = new RegExp(
  `^[${LETRA}](?:[${LETRA}0-9.-]| (?=[${LETRA}0-9.-])){0,19}$`,
  "u",
);

const FILTRO_DE_UF = {
  test: (texto) => /^[A-Za-z]{2}$/.test(texto) && UFS.includes(texto.toUpperCase()),
};

export function prepararFiltrosDeDeputados(parametros) {
  return prepararFiltrosDeParlamentares(parametros, PADRAO_DO_PARTIDO_DE_DEPUTADO);
}

// Nos senadores a sigla pode ter UMA barra (`S/Partido`): o mesmo padrão de `_SENATE_PARTY_FILTER`
// (ADR 0045). `web/tests/senadores-lista.test.mjs` compara os dois.
const TRECHO_DA_SIGLA_DO_SENADO = `[${LETRA}](?:[${LETRA}0-9.-]| (?=[${LETRA}0-9.-]))*`;
const PADRAO_DO_PARTIDO_DE_SENADOR = new RegExp(
  `^(?=.{1,20}$)${TRECHO_DA_SIGLA_DO_SENADO}(?:/${TRECHO_DA_SIGLA_DO_SENADO})?$`,
  "u",
);

// A tela mostra "Sem partido" onde a fonte escreve `S/Partido` (`partidoParaExibir`): quem digita o
// que leu tem de achar. Só o valor enviado muda; o campo devolve o que foi digitado.
export function prepararFiltrosDeSenadores(parametros) {
  const filtros = prepararFiltrosDeParlamentares(parametros, PADRAO_DO_PARTIDO_DE_SENADOR);
  if (/^sem partido$/i.test(filtros.valores.partido ?? "")) filtros.valores.partido = "S/Partido";
  return filtros;
}

function prepararFiltrosDeParlamentares(parametros, padraoDoPartido) {
  const filtros = prepararFiltros(parametros, [
    ["uf", FILTRO_DE_UF],
    ["partido", padraoDoPartido],
  ]);
  // O `select` e a API recebem a mesma UF, em maiúscula.
  if (filtros.valores.uf) {
    filtros.valores.uf = filtros.digitados.uf = filtros.valores.uf.toUpperCase();
  }
  return filtros;
}

function prepararFiltros(parametros, filtros) {
  const valores = {};
  const digitados = {};
  let invalido = false;
  for (const [nome, padrao] of filtros) {
    const texto = primeiroTexto(parametros?.[nome]).replace(PONTAS_EM_BRANCO, "");
    digitados[nome] = texto;
    if (texto === "") continue;
    if (padrao.test(texto)) valores[nome] = texto;
    else invalido = true;
  }
  return { valores, digitados, invalido };
}

// Sem `ementa` (ADR 0040). O `id_camara` vira `href`, então só o que a rota do detalhe aceita.
function itemDaListaDeProposicoesDaCamaraValido(item) {
  return (
    Number.isInteger(item?.id_camara) &&
    item.id_camara >= 1 &&
    item.id_camara <= ID_MAXIMO_DE_PROPOSICAO &&
    typeof item.titulo === "string" &&
    item.titulo !== "" &&
    Number.isInteger(item.numero) &&
    (item.ano === null || Number.isInteger(item.ano))
  );
}

function listaDeProposicoesDaCamaraValida(corpo) {
  return (
    Array.isArray(corpo?.proposicoes) &&
    corpo.proposicoes.every(itemDaListaDeProposicoesDaCamaraValido) &&
    Number.isInteger(corpo.pagina) &&
    Number.isInteger(corpo.total_paginas) &&
    (corpo.atribuicao === null || atribuicaoValida(corpo.atribuicao))
  );
}

// `filtros` vem de `prepararFiltrosDeProposicoes` (`valores`). A lista nunca é 404 na API.
export async function buscarProposicoesDaCamara(filtros, pagina) {
  const consulta = new URLSearchParams(filtros);
  consulta.set("pagina", String(pagina));
  const corpo = await lerDaApi(`/internal/v1/camara/proposicoes/?${consulta}`);
  if (!listaDeProposicoesDaCamaraValida(corpo)) {
    throw new ErroDaApi("a API devolveu uma lista de proposições da Câmara fora do formato esperado");
  }
  return corpo;
}

const CODIGO_MAXIMO_DE_PROCESSO = 999999999; // o padrão da rota do detalhe: 9 dígitos (ADR 0038)

// Sem `ementa` (ADR 0041). O `codigo` vira `href`, então só o que a rota do detalhe aceita.
function itemDaListaDeProcessosDoSenadoValido(item) {
  return (
    Number.isInteger(item?.codigo) &&
    item.codigo >= 1 &&
    item.codigo <= CODIGO_MAXIMO_DE_PROCESSO &&
    typeof item.identificacao === "string" &&
    item.identificacao !== "" &&
    typeof item.tipo === "string" &&
    item.tipo !== "" &&
    dataValida(item.data_de_apresentacao)
  );
}

function listaDeProcessosDoSenadoValida(corpo) {
  return (
    Array.isArray(corpo?.processos) &&
    corpo.processos.every(itemDaListaDeProcessosDoSenadoValido) &&
    Number.isInteger(corpo.pagina) &&
    Number.isInteger(corpo.total_paginas) &&
    (corpo.atribuicao === null || atribuicaoValida(corpo.atribuicao))
  );
}

// Legislatura e id viram `href`, então só o par que a rota do perfil aceita.
function itemDaListaDeDeputadosValido(item) {
  return (
    Number.isInteger(item?.legislatura) &&
    Number.isInteger(item.id_camara) &&
    idDeDeputadoValido(`${item.legislatura}-${item.id_camara}`) &&
    typeof item.nome === "string" &&
    textoOuNulo(item.partido) &&
    typeof item.uf === "string"
  );
}

// `filtros` vem de `prepararFiltrosDeDeputados` (`valores`). A lista nunca é 404 na API.
export async function buscarDeputados(filtros, pagina) {
  const consulta = new URLSearchParams(filtros);
  consulta.set("pagina", String(pagina));
  const corpo = await lerDaApi(`/internal/v1/deputados/?${consulta}`);
  const valido =
    Array.isArray(corpo?.deputados) &&
    corpo.deputados.every(itemDaListaDeDeputadosValido) &&
    Number.isInteger(corpo.pagina) &&
    Number.isInteger(corpo.total_paginas) &&
    (corpo.atribuicao === null || atribuicaoValida(corpo.atribuicao));
  if (!valido) {
    throw new ErroDaApi("a API devolveu uma lista de deputados fora do formato esperado");
  }
  return corpo;
}

// O código vira `href`, então só o que a rota do perfil aceita.
function itemDaListaDeSenadoresValido(item) {
  return (
    Number.isInteger(item?.id_senado) &&
    codigoDeSenadorValido(String(item.id_senado)) &&
    typeof item.nome === "string" &&
    textoOuNulo(item.partido) &&
    typeof item.uf === "string"
  );
}

// `filtros` vem de `prepararFiltrosDeSenadores` (`valores`). A lista nunca é 404 na API.
export async function buscarSenadores(filtros, pagina) {
  const consulta = new URLSearchParams(filtros);
  consulta.set("pagina", String(pagina));
  const corpo = await lerDaApi(`/internal/v1/senadores/?${consulta}`);
  const valido =
    Array.isArray(corpo?.senadores) &&
    corpo.senadores.every(itemDaListaDeSenadoresValido) &&
    Number.isInteger(corpo.pagina) &&
    Number.isInteger(corpo.total_paginas) &&
    (corpo.atribuicao === null || atribuicaoValida(corpo.atribuicao));
  if (!valido) {
    throw new ErroDaApi("a API devolveu uma lista de senadores fora do formato esperado");
  }
  return corpo;
}

// `filtros` vem de `prepararFiltrosDeProcessos` (`valores`). A lista nunca é 404 na API.
export async function buscarProcessosDoSenado(filtros, pagina) {
  const consulta = new URLSearchParams(filtros);
  consulta.set("pagina", String(pagina));
  const corpo = await lerDaApi(`/internal/v1/senado/processos/?${consulta}`);
  if (!listaDeProcessosDoSenadoValida(corpo)) {
    throw new ErroDaApi("a API devolveu uma lista de processos do Senado fora do formato esperado");
  }
  return corpo;
}

// Atalho por identificação (ADR 0042). Pré-filtro só para não chamar a rota com nome de pessoa:
// sigla, espaço e um dígito. É mais frouxo que o da API (`apps/legislature/views.py`), de
// propósito: quem decide se a consulta é uma identificação é a API, e um falso positivo aqui só
// custa uma chamada que volta vazia.
const PARECE_IDENTIFICACAO = /^[A-Za-z][A-Za-z0-9.-]{0,9}[ \t\xa0]+[0-9]/;
export const MAXIMO_DO_ATALHO = 20; // o corte da API por fonte (LOOKUP_MAX)
export const MAXIMO_DE_PESSOAS = 20; // o corte da busca de pessoas (MAX_RESULTADOS), sem aviso dela

export function pareceIdentificacao(consulta) {
  return PARECE_IDENTIFICACAO.test(consulta);
}

function atribuicaoOuNula(atribuicao) {
  return atribuicao === null || atribuicaoValida(atribuicao);
}

function atalhoValido(corpo) {
  return (
    Array.isArray(corpo?.proposicoes) &&
    corpo.proposicoes.length <= MAXIMO_DO_ATALHO &&
    corpo.proposicoes.every(itemDaListaDeProposicoesDaCamaraValido) &&
    Array.isArray(corpo.processos) &&
    corpo.processos.length <= MAXIMO_DO_ATALHO &&
    corpo.processos.every(itemDaListaDeProcessosDoSenadoValido) &&
    typeof corpo.proposicoes_truncado === "boolean" &&
    typeof corpo.processos_truncado === "boolean" &&
    atribuicaoOuNula(corpo.atribuicao_das_proposicoes) &&
    atribuicaoOuNula(corpo.atribuicao_dos_processos)
  );
}

// `consulta` vem de `prepararConsulta`. A rota nunca é 404 na API; se vier, é erro.
export async function buscarProposicoes(consulta) {
  const corpo = await lerDaApi(`/internal/v1/busca/proposicoes/?${new URLSearchParams({ q: consulta })}`);
  if (!atalhoValido(corpo)) {
    throw new ErroDaApi("a API devolveu um atalho de busca fora do formato esperado");
  }
  return corpo;
}

// Uma casa da busca de parlamentares: lista vazia e atribuição nula andam juntas (ADR 0046), e
// lista sem origem é recusada (ADR 0015: todo dado mostra a fonte).
function casaValida(lista, atribuicao, itemValido) {
  return (
    Array.isArray(lista) &&
    lista.every(itemValido) &&
    atribuicaoOuNula(atribuicao) &&
    lista.length > 0 === (atribuicao !== null)
  );
}

// `consulta` vem de `prepararConsulta`. Sem corte; a rota nunca é 404 na API; se vier, é erro.
export async function buscarParlamentares(consulta) {
  const corpo = await lerDaApi(
    `/internal/v1/busca/parlamentares/?${new URLSearchParams({ q: consulta })}`,
  );
  const valido =
    casaValida(corpo?.deputados, corpo?.atribuicao_dos_deputados, itemDaListaDeDeputadosValido) &&
    casaValida(corpo?.senadores, corpo?.atribuicao_dos_senadores, itemDaListaDeSenadoresValido);
  if (!valido) {
    throw new ErroDaApi("a API devolveu uma busca de parlamentares fora do formato esperado");
  }
  return corpo;
}

const PADRAO_DA_DATA_HORA = /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2}$/;

// `data_hora` vem com o deslocamento (`-03:00`); sem ele a hora seria ambígua. `sequencia` nula é
// "a fonte deixou vazia", ausente não.
function tramitacaoValida(item) {
  return (
    typeof item?.data_hora === "string" &&
    PADRAO_DA_DATA_HORA.test(item.data_hora) &&
    !Number.isNaN(new Date(item.data_hora).getTime()) &&
    (item.sequencia === null || Number.isInteger(item.sequencia)) &&
    typeof item.orgao === "string" &&
    item.orgao !== "" &&
    typeof item.descricao === "string" &&
    item.descricao !== ""
  );
}

// `atribuicao_das_tramitacoes` nula quer dizer "não há tramitações" e só nesse caso (ADR 0035, decisão 6).
function proposicaoComTramitacoesValida(corpo) {
  if (!camposDaProposicaoValidos(corpo?.proposicao)) return false;
  if (!Array.isArray(corpo.tramitacoes) || !corpo.tramitacoes.every(tramitacaoValida)) return false;
  if (!atribuicaoValida(corpo.atribuicao_da_proposicao)) return false;
  return corpo.tramitacoes.length === 0
    ? corpo.atribuicao_das_tramitacoes === null
    : atribuicaoValida(corpo.atribuicao_das_tramitacoes);
}

// Mesmo desenho de `buscarVotacaoDaCamara`: uma chamada por requisição, nunca em cache de dado.
export const buscarProposicaoDaCamara = cache(async (id) => {
  if (!idDeProposicaoDaCamaraValido(id)) return null;
  const corpo = await lerDaApi(`/internal/v1/camara/proposicoes/${id}/`);
  if (corpo === null) return null;
  if (!proposicaoComTramitacoesValida(corpo)) {
    throw new ErroDaApi("a API devolveu uma proposição da Câmara fora do formato esperado");
  }
  return corpo;
});

// O id do processo do Senado: o padrão da rota `senado/processos/<id>/` (ADR 0038, decisão 4), o
// mesmo código de 1 a 9 dígitos sem zero à esquerda da votação e do senador.
export function idDeProcessoDoSenadoValido(id) {
  return typeof id === "string" && PADRAO_DO_CODIGO_DO_SENADO.test(id);
}

const PADRAO_DA_DATA = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;

// O formato sozinho aceita `2026-13-45`: a data tem de existir no calendário. Confere por ida e
// volta (o `Date` rola o excesso: 30 de fevereiro vira 2 de março, e então difere). Usa
// `setUTCFullYear`, e não `Date.UTC`, que trata anos de 0 a 99 como 19xx. A coleta grava o que o
// `date.fromisoformat` aceita (anos 0001 a 9999), então só o ano 0000 sai recusado.
function dataValida(texto) {
  if (typeof texto !== "string" || !PADRAO_DA_DATA.test(texto)) return false;
  const [ano, mes, dia] = texto.split("-").map(Number);
  if (ano < 1) return false;
  const data = new Date(0);
  data.setUTCFullYear(ano, mes - 1, dia);
  return data.getUTCFullYear() === ano && data.getUTCMonth() === mes - 1 && data.getUTCDate() === dia;
}

// `ultima_atualizacao_na_fonte` pode vir com fração de segundo (1 a 6 dígitos): o parser da fonte
// a aceita (`senate_process_parsing.py`, `_DATETIME`) e a API a escreve com `isoformat()`, que
// acrescenta 6 dígitos quando há microssegundo. O `data_hora` do informe não tem fração (a coleta
// só aceita `aaaa-mm-dd hh:mm:ss`, `senate_step_parsing.py`, `_DATE_TIME`), então segue com o padrão
// sem fração, o mesmo das tramitações da Câmara.
const PADRAO_DA_ATUALIZACAO_DO_SENADO =
  /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?[+-][0-9]{2}:[0-9]{2}$/;

// Data e hora com o deslocamento (`-03:00`): sem ele a hora é ambígua.
function dataHoraComDeslocamentoValida(texto, padrao = PADRAO_DA_DATA_HORA) {
  return typeof texto === "string" && padrao.test(texto) && !Number.isNaN(new Date(texto).getTime());
}

// `ementa`, `situacao` e `endereco_do_documento` vazios saem `null`, nunca `""` (ADR 0038, decisão 6);
// a chave sempre vem. `data_da_situacao` e `ultima_atualizacao_na_fonte` são nulos quando a fonte
// não os dá. O endereço só chega `https` e do host do Senado (decisão 3): a página ainda passa por
// `linkSeguro` antes de virar `href`.
function camposDoProcessoDoSenadoValidos(item) {
  return (
    Number.isInteger(item?.codigo) &&
    Number.isInteger(item.codigo_da_materia) &&
    typeof item.identificacao === "string" &&
    item.identificacao !== "" &&
    typeof item.tipo === "string" &&
    textoNaoVazioOuNulo(item.ementa) &&
    dataValida(item.data_de_apresentacao) &&
    textoNaoVazioOuNulo(item.situacao) &&
    (item.data_da_situacao === null || dataValida(item.data_da_situacao)) &&
    (item.ultima_atualizacao_na_fonte === null ||
      dataHoraComDeslocamentoValida(
        item.ultima_atualizacao_na_fonte,
        PADRAO_DA_ATUALIZACAO_DO_SENADO,
      )) &&
    textoNaoVazioOuNulo(item.endereco_do_documento)
  );
}

// `colegiado` e `situacao` do informe vazios saem `null` (ADR 0038, decisão 6); o `ente` sempre vem.
function informeDoSenadoValido(item) {
  return (
    Number.isInteger(item?.codigo) &&
    dataHoraComDeslocamentoValida(item.data_hora) &&
    typeof item.ente === "string" &&
    textoNaoVazioOuNulo(item.colegiado) &&
    textoNaoVazioOuNulo(item.situacao)
  );
}

// A votação que cita o processo: o código pode virar `href` (`/senado/votacoes/<codigo>/`) — a
// página só liga quando ele cabe na rota —, a data é só `aaaa-mm-dd`, e identificação e resultado
// sempre vêm preenchidos (a coleta os exige).
function votacaoDoProcessoDoSenadoValida(item) {
  return (
    Number.isInteger(item?.codigo) &&
    dataValida(item.data) &&
    typeof item.identificacao === "string" &&
    item.identificacao !== "" &&
    typeof item.resultado === "string" &&
    item.resultado !== "" &&
    typeof item.secreta === "boolean"
  );
}

// `atribuicao_dos_informes` e `atribuicao_das_votacoes` nulas querem dizer "não há informes" e "não
// há votações", e só nesses casos (ADR 0038, decisão 9).
function processoDoSenadoComInformesValido(corpo) {
  if (!camposDoProcessoDoSenadoValidos(corpo?.processo)) return false;
  if (!Array.isArray(corpo.informes) || !corpo.informes.every(informeDoSenadoValido)) return false;
  if (!Array.isArray(corpo.votacoes) || !corpo.votacoes.every(votacaoDoProcessoDoSenadoValida)) {
    return false;
  }
  if (!atribuicaoValida(corpo.atribuicao_do_processo)) return false;
  const informesOk =
    corpo.informes.length === 0
      ? corpo.atribuicao_dos_informes === null
      : atribuicaoValida(corpo.atribuicao_dos_informes);
  return (
    informesOk &&
    (corpo.votacoes.length === 0
      ? corpo.atribuicao_das_votacoes === null
      : atribuicaoValida(corpo.atribuicao_das_votacoes))
  );
}

// Mesmo desenho de `buscarProposicaoDaCamara`: uma chamada por requisição, nunca em cache de dado.
export const buscarProcessoDoSenado = cache(async (id) => {
  if (!idDeProcessoDoSenadoValido(id)) return null;
  const corpo = await lerDaApi(`/internal/v1/senado/processos/${id}/`);
  if (corpo === null) return null;
  if (!processoDoSenadoComInformesValido(corpo)) {
    throw new ErroDaApi("a API devolveu um processo do Senado fora do formato esperado");
  }
  return corpo;
});

// Mesmo desenho de `buscarPerfil`: uma chamada por requisição, nunca em cache de dado.
export const buscarDeputado = cache(async (id) => {
  if (!idDeDeputadoValido(id)) return null;

  let resposta;
  try {
    resposta = await fetch(`${process.env.API_URL}/internal/v1/deputados/${id}/`, {
      cache: "no-store",
      headers: { accept: "application/json" },
      signal: AbortSignal.timeout(tempoLimiteMs()),
    });
  } catch {
    throw new ErroDaApi("falha ao falar com a API");
  }

  if (resposta.status === 404) return null;
  if (!resposta.ok) throw new ErroDaApi(`a API respondeu ${resposta.status}`);

  let perfil;
  try {
    perfil = await resposta.json();
  } catch {
    throw new ErroDaApi("a API devolveu algo que não é JSON");
  }
  if (!perfilDeDeputadoValido(perfil)) {
    throw new ErroDaApi("a API devolveu um perfil fora do formato esperado");
  }
  return perfil;
});
