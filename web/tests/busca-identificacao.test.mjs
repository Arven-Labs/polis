// Atalho de busca por identificação em `/busca/` (ADR 0042), contra o servidor de produção e uma
// API falsa. Dados todos sintéticos. O que mais importa: só uma consulta com a forma
// `SIGLA NÚMERO[/ANO]` chama a rota do atalho (texto de nome continua chamando só a de pessoas);
// os dois resultados vêm antes da lista de pessoas e viram link só se o id for o que a rota do
// detalhe aceita; o corte em 20 é dito por fonte; a tela diz que o ano do Senado é o do texto da
// identificação; e uma resposta fora do formato derruba a página sem mostrar link nenhum.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { iniciarApiFalsa, iniciarNext } from "./helpers.mjs";

const CAMINHO_DO_ATALHO = "/internal/v1/busca/proposicoes/";
const TITULO_DA_SECAO = '<h2 id="identificacao">Proposições e processos</h2>';
const SEM_ACHADOS = "Nada encontrado nos dados coletados para essa identificação.";
const NOTA_DA_FALHA =
  "O atalho por identificação não respondeu agora; as pessoas abaixo vêm da busca por nome.";
const NOTA_DA_FALHA_SEM_PESSOAS =
  "O atalho por identificação não respondeu agora. Tente de novo em instantes.";
const FORMAS_ACEITAS =
  "Formas aceitas: PL 1234/2024 ou PL 1234 (todos os anos). No Senado, o ano é o do texto da identificação.";
const CORTE_DA_CAMARA =
  "Mostrando só as 20 primeiras proposições da Câmara; há mais com essa identificação.";
const CORTE_DO_SENADO =
  "Mostrando só os 20 primeiros processos do Senado; há mais com essa identificação.";
// Sem a flag `g`: `test` com `g` guarda a posição entre chamadas.
const LINK_DE_PROPOSICAO = /href="\/camara\/proposicoes\/[0-9]+\/"/;
const LINK_DE_PROCESSO = /href="\/senado\/processos\/[0-9]+\/"/;
const ORIGEM_DA_CAMARA ="<h3>Origem dos dados: proposições da Câmara</h3>";
const ORIGEM_DO_SENADO = "<h3>Origem dos dados: processos do Senado</h3>";

let api;
let front;

before(async () => {
  api = await iniciarApiFalsa();
  front = await iniciarNext({ apiUrl: api.url });
});

after(() => {
  front?.parar();
  api?.parar();
});

function atribuicao(extra = {}) {
  return {
    fonte: "Fonte sintética de teste",
    conjunto: "Conjunto sintético de teste",
    coletado_em: "2026-11-28T09:00:00+00:00",
    url_origem: "https://dados.example.org/origem",
    licenca: { id: null, url: null },
    ...extra,
  };
}

function proposicao(extra = {}) {
  return { id_camara: 2345678, titulo: "PL 100/2024", tipo: "PL", numero: 100, ano: 2024, ...extra };
}

function processo(extra = {}) {
  return {
    codigo: 9127383,
    identificacao: "PL 100/2024",
    tipo: "Projeto de Lei",
    data_de_apresentacao: "2024-03-05",
    ...extra,
  };
}

// O corpo do atalho. Sem argumentos: um item de cada fonte, sem corte, com a origem das duas.
function atalho(extra = {}) {
  return {
    status: 200,
    corpo: {
      proposicoes: [proposicao()],
      processos: [processo()],
      proposicoes_truncado: false,
      processos_truncado: false,
      atribuicao_das_proposicoes: atribuicao({ fonte: "Câmara sintética" }),
      atribuicao_dos_processos: atribuicao({ fonte: "Senado sintético" }),
      ...extra,
    },
  };
}

function pessoas(...resultados) {
  return { status: 200, corpo: { resultados } };
}

function maria() {
  return { id: "2026-123", nome: "MARIA SILVA", ciclo: 2026, uf: "SP", partido: "XYZ", aproximado: false };
}

function limpo(html) {
  return html.replaceAll("<!-- -->", "");
}

const CAMINHO_DOS_PARLAMENTARES = "/internal/v1/busca/parlamentares/";

function ninguemNoCargo() {
  return {
    status: 200,
    corpo: {
      deputados: [],
      senadores: [],
      atribuicao_dos_deputados: null,
      atribuicao_dos_senadores: null,
    },
  };
}

// Roteia pela rota: o atalho, os parlamentares (ADR 0046) e a busca de pessoas são chamadas
// distintas da mesma página.
async function buscar(consulta, { resposta = atalho(), gente = pessoas(maria()), extra = "" } = {}) {
  api.resposta = (req) => {
    if (req.url.startsWith(CAMINHO_DOS_PARLAMENTARES)) return ninguemNoCargo();
    return req.url.startsWith(CAMINHO_DO_ATALHO) ? resposta : gente;
  };
  api.chamadas.length = 0;
  const parametro = consulta === undefined ? "" : `?q=${encodeURIComponent(consulta)}${extra}`;
  const retorno = await fetch(`${front.base}/busca/${parametro}`);
  return { status: retorno.status, html: limpo(await retorno.text()), chamadas: [...api.chamadas] };
}

function chamadasDoAtalho(chamadas) {
  return chamadas.filter((chamada) => chamada.includes(CAMINHO_DO_ATALHO));
}

function contar(html, trecho) {
  return html.split(trecho).length - 1;
}

test("PL 100/2024: o atalho recebe o q codificado e os dois resultados viram link", async () => {
  const { status, html, chamadas } = await buscar("PL 100/2024");

  assert.equal(status, 200);
  assert.deepEqual(chamadasDoAtalho(chamadas), [
    "GET /internal/v1/busca/proposicoes/?q=PL+100%2F2024",
  ]);
  assert.equal(contar(html, TITULO_DA_SECAO), 1);
  assert.match(html, /<a[^>]*href="\/camara\/proposicoes\/2345678\/"[^>]*>PL 100\/2024<\/a>/);
  assert.match(html, /<a[^>]*href="\/senado\/processos\/9127383\/"[^>]*>PL 100\/2024<\/a>/);
  assert.ok(html.includes("Projeto de Lei · apresentado em 05/03/2024"));
});

test("a busca de pessoas segue sendo chamada, e o atalho vem antes dela na página", async () => {
  const { html, chamadas } = await buscar("PL 100/2024");

  assert.ok(chamadas.some((chamada) => chamada.startsWith("GET /internal/v1/busca/?q=")));
  assert.match(html, /href="\/pessoas\/2026-123\/"/, "controle: a pessoa precisa aparecer");
  assert.ok(html.indexOf(TITULO_DA_SECAO) > -1);
  assert.ok(html.indexOf(TITULO_DA_SECAO) < html.indexOf('href="/pessoas/2026-123/"'));
});

test("sem ano (PL 100): a forma vale e a consulta vai inteira ao atalho", async () => {
  const { status, html, chamadas } = await buscar("PL 100");

  assert.equal(status, 200);
  assert.deepEqual(chamadasDoAtalho(chamadas), ["GET /internal/v1/busca/proposicoes/?q=PL+100"]);
  assert.equal(contar(html, TITULO_DA_SECAO), 1);
});

test("espaço não separável entre a sigla e o número também chama o atalho", async () => {
  const { chamadas } = await buscar("PL 100/2024");

  assert.equal(chamadasDoAtalho(chamadas).length, 1);
});

for (const consulta of ["maria silva", "Maria", "PL", "1234", "joão da silva 2"]) {
  test(`texto sem a forma (${consulta}): só a busca de pessoas, sem seção do atalho`, async () => {
    const { status, html, chamadas } = await buscar(consulta);

    assert.equal(status, 200, "controle: a página precisa existir");
    assert.equal(chamadasDoAtalho(chamadas).length, 0);
    assert.ok(
      chamadas.some((chamada) => chamada.startsWith("GET /internal/v1/busca/?q=")),
      "controle: a busca de pessoas foi chamada",
    );
    assert.equal(contar(html, TITULO_DA_SECAO), 0);
  });
}

test("sem q: nenhuma chamada e nenhuma seção do atalho", async () => {
  const { status, html, chamadas } = await buscar(undefined);

  assert.equal(status, 200);
  assert.deepEqual(chamadas, []);
  assert.equal(contar(html, TITULO_DA_SECAO), 0);
});

test("UF e partido ficam só na busca de pessoas; o atalho recebe só o q", async () => {
  const { chamadas } = await buscar("PL 100/2024", { extra: "&uf=SP&partido=PT" });

  assert.deepEqual(chamadasDoAtalho(chamadas), [
    "GET /internal/v1/busca/proposicoes/?q=PL+100%2F2024",
  ]);
});

test("só a Câmara achou: o subtítulo do Senado não aparece", async () => {
  const { html } = await buscar("PL 100/2024", { resposta: atalho({ processos: [] }) });

  assert.equal(contar(html, "<h3>Câmara dos Deputados</h3>"), 1);
  assert.equal(contar(html, "<h3>Senado Federal</h3>"), 0);
  assert.equal(contar(html, SEM_ACHADOS), 0);
});

test("só o Senado achou: o subtítulo da Câmara não aparece", async () => {
  const { html } = await buscar("PL 100/2024", { resposta: atalho({ proposicoes: [] }) });

  assert.equal(contar(html, "<h3>Senado Federal</h3>"), 1);
  assert.equal(contar(html, "<h3>Câmara dos Deputados</h3>"), 0);
  assert.equal(contar(html, SEM_ACHADOS), 0);
});

test("forma certa, nada achado e sem pessoas: diz que não achou e repete as formas aceitas", async () => {
  const { status, html } = await buscar("PL 99999/2024", {
    gente: pessoas(),
    resposta: atalho({
      proposicoes: [],
      processos: [],
      atribuicao_das_proposicoes: null,
      atribuicao_dos_processos: null,
    }),
  });

  assert.equal(status, 200);
  assert.equal(contar(html, TITULO_DA_SECAO), 1);
  assert.equal(contar(html, `<p role="status">${SEM_ACHADOS}</p>`), 1);
  assert.equal(contar(html, `<p class="nota">${FORMAS_ACEITAS}</p>`), 1);
  assert.equal(contar(html, NOTA_DA_FALHA), 0);
  assert.equal(contar(html, NOTA_DA_FALHA_SEM_PESSOAS), 0);
});

test("nome com número (Maria 2): nada achado no atalho e há pessoas, então a seção some", async () => {
  const { status, html, chamadas } = await buscar("Maria 2", {
    resposta: atalho({
      proposicoes: [],
      processos: [],
      atribuicao_das_proposicoes: null,
      atribuicao_dos_processos: null,
    }),
  });

  assert.equal(status, 200);
  assert.equal(chamadasDoAtalho(chamadas).length, 1, "controle: o atalho foi chamado");
  assert.match(html, /href="\/pessoas\/2026-123\/"/, "controle: a pessoa precisa aparecer");
  assert.equal(contar(html, TITULO_DA_SECAO), 0);
  assert.equal(contar(html, SEM_ACHADOS), 0);
  assert.equal(contar(html, FORMAS_ACEITAS), 0);
  assert.equal(contar(html, NOTA_DA_FALHA), 0);
  assert.equal(contar(html, NOTA_DA_FALHA_SEM_PESSOAS), 0);
});

test("com achados e com pessoas, a seção do atalho fica", async () => {
  const { html } = await buscar("PL 100/2024");

  assert.match(html, /href="\/pessoas\/2026-123\/"/, "controle: a pessoa precisa aparecer");
  assert.equal(contar(html, TITULO_DA_SECAO), 1);
});

test("com achados, a nota do ano do Senado continua na tela", async () => {
  const { html } = await buscar("PL 100/2024");

  assert.equal(contar(html, `<p class="nota">${FORMAS_ACEITAS}</p>`), 1);
});

test("corte só na Câmara: avisa só da Câmara", async () => {
  const { html } = await buscar("PL 100", { resposta: atalho({ proposicoes_truncado: true }) });

  assert.equal(contar(html, `<p class="nota">${CORTE_DA_CAMARA}</p>`), 1);
  assert.equal(contar(html, `<p class="nota">${CORTE_DO_SENADO}</p>`), 0);
});

test("corte só no Senado: avisa só do Senado", async () => {
  const { html } = await buscar("PL 100", { resposta: atalho({ processos_truncado: true }) });

  assert.equal(contar(html, `<p class="nota">${CORTE_DO_SENADO}</p>`), 1);
  assert.equal(contar(html, `<p class="nota">${CORTE_DA_CAMARA}</p>`), 0);
});

test("sem corte: nenhum dos dois avisos", async () => {
  const { html } = await buscar("PL 100");

  assert.equal(contar(html, `<p class="nota">${CORTE_DA_CAMARA}</p>`), 0);
  assert.equal(contar(html, `<p class="nota">${CORTE_DO_SENADO}</p>`), 0);
});

test("a origem de cada fonte aparece com o título dela e o nome da fonte certa", async () => {
  const { html } = await buscar("PL 100/2024");

  assert.equal(contar(html, ORIGEM_DA_CAMARA), 1);
  assert.equal(contar(html, ORIGEM_DO_SENADO), 1);
  assert.ok(html.indexOf(ORIGEM_DA_CAMARA) < html.indexOf("Câmara sintética"));
  assert.ok(html.indexOf(ORIGEM_DO_SENADO) < html.indexOf("Senado sintético"));
  assert.ok(html.indexOf("Câmara sintética") < html.indexOf(ORIGEM_DO_SENADO));
});

test("sem atribuição de uma fonte (nenhum achado dela): a origem dela não aparece", async () => {
  const { html } = await buscar("PL 100/2024", {
    resposta: atalho({ processos: [], atribuicao_dos_processos: null }),
  });

  assert.equal(contar(html, ORIGEM_DA_CAMARA), 1);
  assert.equal(contar(html, ORIGEM_DO_SENADO), 0);
});

test("HTML no título e na identificação aparece escapado, sem tag ativa", async () => {
  const { status, html } = await buscar("PL 100/2024", {
    resposta: atalho({
      proposicoes: [proposicao({ titulo: "<b>x</b>" })],
      processos: [processo({ identificacao: "<i>y</i>", tipo: "<u>z</u>" })],
    }),
  });

  assert.equal(status, 200);
  for (const tag of ["<b>x</b>", "<i>y</i>", "<u>z</u>"]) {
    assert.ok(!html.includes(tag), `tag ativa na página: ${tag}`);
  }
  assert.ok(html.includes("&lt;b&gt;x&lt;/b&gt;"));
  assert.ok(html.includes("&lt;i&gt;y&lt;/i&gt;"));
});

test("20 itens por fonte cabem na tela (o teto da API)", async () => {
  const vinte = Array.from({ length: 20 }, (_, i) => proposicao({ id_camara: 3000000 + i }));
  const { status, html } = await buscar("PL 100", {
    resposta: atalho({ proposicoes: vinte, processos: [] }),
  });

  assert.equal(status, 200);
  // O menu do site também liga para `/camara/proposicoes/`: só conta o link com id.
  assert.equal(html.match(new RegExp(LINK_DE_PROPOSICAO, "g"))?.length, 20);
});

const FORA_DO_FORMATO = {
  "proposicoes que não é lista": { proposicoes: "x" },
  "processos que não é lista": { processos: null },
  "id_camara zero": { proposicoes: [proposicao({ id_camara: 0 })] },
  "id_camara acima do que o banco guarda": { proposicoes: [proposicao({ id_camara: 2 ** 31 })] },
  "id_camara em texto": { proposicoes: [proposicao({ id_camara: "2345678" })] },
  "titulo vazio": { proposicoes: [proposicao({ titulo: "" })] },
  "codigo zero": { processos: [processo({ codigo: 0 })] },
  "codigo com 10 dígitos": { processos: [processo({ codigo: 1000000000 })] },
  "processo sem tipo": { processos: [processo({ tipo: "" })] },
  "data de apresentação fora do formato": {
    processos: [processo({ data_de_apresentacao: "05/03/2024" })],
  },
  "proposicoes_truncado em texto": { proposicoes_truncado: "false" },
  "processos_truncado ausente": { processos_truncado: undefined },
  "atribuição das proposições sem fonte": { atribuicao_das_proposicoes: { conjunto: "x" } },
  "atribuição dos processos que não é objeto": { atribuicao_dos_processos: "x" },
  "21 proposições": {
    proposicoes: Array.from({ length: 21 }, (_, i) => proposicao({ id_camara: 3000000 + i })),
  },
  "21 processos": {
    processos: Array.from({ length: 21 }, (_, i) => processo({ codigo: 4000000 + i })),
  },
};

// A falha do atalho não derruba a busca de pessoas (decisão do dono): a página sai 200, com as
// pessoas, a nota da falha e nenhum link do atalho. Nenhum dado da resposta ruim aparece.
function confereFalhaDoAtalho({ status, html }) {
  assert.equal(status, 200);
  assert.match(html, /href="\/pessoas\/2026-123\/"/, "controle: a pessoa precisa aparecer");
  assert.equal(contar(html, `<p class="nota">${NOTA_DA_FALHA}</p>`), 1);
  assert.equal(contar(html, NOTA_DA_FALHA_SEM_PESSOAS), 0);
  assert.equal(contar(html, TITULO_DA_SECAO), 0);
  assert.ok(!LINK_DE_PROPOSICAO.test(html));
  assert.ok(!LINK_DE_PROCESSO.test(html));
  assert.ok(!html.includes(api.url), "o endereço da API vazou");
}

for (const [descricao, extra] of Object.entries(FORA_DO_FORMATO)) {
  test(`atalho fora do formato (${descricao}): as pessoas aparecem, com a nota e sem link do atalho`, async () => {
    confereFalhaDoAtalho(await buscar("PL 100/2024", { resposta: atalho(extra) }));
  });
}

test("atalho responde 500: as pessoas aparecem, com a nota, sem o endereço da API", async () => {
  confereFalhaDoAtalho(await buscar("PL 100/2024", { resposta: { status: 500, corpo: {} } }));
});

test("atalho falha e não há pessoas: a nota não afirma pessoas e diz para tentar de novo", async () => {
  const { status, html } = await buscar("PL 100/2024", {
    gente: pessoas(),
    resposta: { status: 500, corpo: {} },
  });

  assert.equal(status, 200);
  assert.equal(contar(html, `<p class="nota">${NOTA_DA_FALHA_SEM_PESSOAS}</p>`), 1);
  assert.equal(contar(html, NOTA_DA_FALHA), 0);
  assert.equal(contar(html, TITULO_DA_SECAO), 0);
  // Limite conhecido: a mensagem antiga de "nenhuma pessoa" continua abaixo da nota.
  assert.ok(html.includes("Nenhuma pessoa encontrada. Digite pelo menos 2 letras ou números."));
  assert.ok(!html.includes(api.url), "o endereço da API vazou");
});

test("atalho responde 404 (a API nunca o faz): tratado como falha, não como vazio", async () => {
  confereFalhaDoAtalho(await buscar("PL 100/2024", { resposta: { status: 404, corpo: {} } }));
});

test("atalho devolve algo que não é JSON: as pessoas aparecem, com a nota", async () => {
  confereFalhaDoAtalho(await buscar("PL 100/2024", { resposta: { status: 200, corpo: "<html>" } }));
});

test("a busca de pessoas falha e o atalho está bom: erro 500, sem o endereço da API", async () => {
  const { status, html } = await buscar("PL 100/2024", {
    gente: { status: 500, corpo: {} },
  });

  assert.equal(status, 500);
  assert.ok(!html.includes(api.url), "o endereço da API vazou");
});

test("proposição com ano nulo (a API manda ano null): 200 e o link aparece", async () => {
  const { status, html } = await buscar("PL 100", {
    resposta: atalho({ proposicoes: [proposicao({ ano: null, titulo: "PL 100/2024" })] }),
  });

  assert.equal(status, 200);
  assert.match(html, /<a[^>]*href="\/camara\/proposicoes\/2345678\/"[^>]*>PL 100\/2024<\/a>/);
  assert.equal(contar(html, NOTA_DA_FALHA), 0);
});

test("os limites aceitos: id_camara 2^31-1 e codigo de 9 dígitos viram link", async () => {
  const { status, html } = await buscar("PL 100", {
    resposta: atalho({
      proposicoes: [proposicao({ id_camara: 2 ** 31 - 1 })],
      processos: [processo({ codigo: 999999999 })],
    }),
  });

  assert.equal(status, 200);
  assert.ok(html.includes('href="/camara/proposicoes/2147483647/"'));
  assert.ok(html.includes('href="/senado/processos/999999999/"'));
});

for (const [descricao, extra] of Object.entries({
  "numero em texto": { proposicoes: [proposicao({ numero: "100" })] },
  "ano em texto": { proposicoes: [proposicao({ ano: "2024" })] },
  "titulo que não é texto": { proposicoes: [proposicao({ titulo: 100 })] },
  "identificacao vazia": { processos: [processo({ identificacao: "" })] },
  "atribuição ausente": { atribuicao_das_proposicoes: undefined },
})) {
  test(`atalho fora do formato (${descricao}): as pessoas aparecem, com a nota`, async () => {
    confereFalhaDoAtalho(await buscar("PL 100/2024", { resposta: atalho(extra) }));
  });
}

test("tabulação e espaços repetidos entre a sigla e o número também chamam o atalho", async () => {
  for (const consulta of ["PL\t100/2024", "PL   100/2024"]) {
    const { chamadas } = await buscar(consulta);
    assert.equal(chamadasDoAtalho(chamadas).length, 1, consulta);
  }
});
