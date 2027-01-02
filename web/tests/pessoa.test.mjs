// Página de candidato (`/pessoas/<ciclo>-<sq>/`, ADR 0015 e ADR 0014), contra o servidor de
// produção e uma API falsa. Dados todos sintéticos. O que mais importa: o que sai na tela é só
// o que a página conhece, link vindo da fonte só se for http(s), e a falha da API não vaza.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { iniciarApiFalsa, iniciarNext, niveisDasOrigens, saltosDeTitulo } from "./helpers.mjs";

const ID = "2026-40002532272";
const CAMINHO_DA_API = `GET /internal/v1/pessoas/${ID}/`;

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

function candidatura(extra = {}) {
  return {
    eleicao: {
      codigo: 6259,
      turno: 1,
      ano: 2026,
      descricao: "Eleições Gerais Estaduais 2026",
      data: "2026-10-04",
    },
    cargo: "GOVERNADOR",
    abrangencia: "ESTADUAL",
    uf: "AM",
    unidade_eleitoral: { codigo: "AM", nome: "AMAZONAS" },
    numero_urna: 55,
    partido: { numero: 55, sigla: "PSD", nome: "PARTIDO DE TESTE" },
    federacao: null,
    coligacao: null,
    situacao: null,
    resultado: null,
    votos: null,
    cargo_sem_votos_na_fonte: false,
    sem_votos_na_fonte: null,
    atribuicao: {
      fonte: "TSE: Portal de Dados Abertos",
      conjunto: "Consulta de candidatos 2026",
      coletado_em: "2026-11-08T02:17:57.965558+00:00",
      gerado_pela_fonte_em: "2026-03-03T11:11:11+00:00",
      url_origem: "https://dados.example.org/consulta_cand_2026.zip",
      licenca: { id: "cc-by", url: "https://licencas.example.org/cc-by" },
    },
    ...extra,
  };
}

// Os votos vêm de outro conjunto, outra carga e outra licença: a origem deles é própria.
function votos(extra = {}) {
  return {
    nominais: 1234567,
    validos: 1234567,
    destinacao: "Válido",
    atribuicao: {
      fonte: "TSE: Portal de Dados Abertos",
      conjunto: "Votação por candidato, município e zona 2026",
      coletado_em: "2026-12-02T14:30:00+00:00",
      gerado_pela_fonte_em: "2026-12-01T08:31:46+00:00",
      url_origem: "https://dados.example.org/votacao_candidato_munzona_2026.zip",
      licenca: { id: "cc-by-votos", url: "https://licencas.example.org/votos" },
    },
    ...extra,
  };
}

function comVotos(extra = {}) {
  return { status: 200, corpo: perfil({ candidaturas: [candidatura({ votos: votos(extra) })] }) };
}

function perfil({ nome = "FULANO DE TESTE", candidaturas = [candidatura()], ...extra } = {}) {
  return {
    pessoa: { ciclo: 2026, id_tse: 40002532272, nome },
    candidaturas,
    ...extra,
  };
}

const SEM_PARLAMENTARES = { status: 200, corpo: { deputados: [], senadores: [] } };

async function pagina(
  id = ID,
  resposta = { status: 200, corpo: perfil() },
  parlamentares = SEM_PARLAMENTARES,
) {
  api.resposta = (req) =>
    req.url.startsWith(`/internal/v1/pessoas/${id}/parlamentares/`) ? parlamentares : resposta;
  const retorno = await fetch(`${front.base}/pessoas/${id}/`);
  return { status: retorno.status, html: await retorno.text() };
}

test("pessoa com uma candidatura: nome, cargo, UF, partido e número de urna", async () => {
  const { status, html } = await pagina();

  assert.equal(status, 200);
  assert.match(html, /<h1[^>]*>FULANO DE TESTE<\/h1>/);
  for (const trecho of ["GOVERNADOR", "AM", "AMAZONAS", "55", "PSD", "PARTIDO DE TESTE"]) {
    assert.ok(html.includes(trecho), `faltou "${trecho}" no HTML`);
  }
});

test("pessoa com deputado e senador confirmados mostra os links do Legislativo", async () => {
  const { status, html } = await pagina(ID, undefined, {
    status: 200,
    corpo: {
      deputados: [{ legislatura: 57, id_camara: 204554 }],
      senadores: [{ id_senado: 5895 }],
    },
  });

  assert.equal(status, 200);
  assert.ok(html.includes("Também no Legislativo: "));
  assert.ok(html.includes('href="/deputados/57-204554/"'));
  assert.ok(html.includes(">Câmara dos Deputados (legislatura 57)<"));
  assert.ok(html.includes('href="/senado/senadores/5895/"'));
  assert.ok(html.includes(">Senado Federal (código 5895)<"));
});

test("pessoa sem parlamentar ligado: nenhum link nem rótulo do Legislativo", async () => {
  const controle = await pagina();
  assert.equal(controle.status, 200, "controle: a página precisa existir");
  assert.ok(controle.html.includes("FULANO DE TESTE"));

  assert.ok(!controle.html.includes("Também no Legislativo"));
  assert.ok(!/href="\/deputados\/[0-9]+-[0-9]+\//.test(controle.html));
  assert.ok(!/href="\/senado\/senadores\/[0-9]+\//.test(controle.html));
});

test("pessoa com só deputado ligado mostra só o link da Câmara", async () => {
  const { status, html } = await pagina(ID, undefined, {
    status: 200,
    corpo: { deputados: [{ legislatura: 57, id_camara: 204554 }], senadores: [] },
  });

  assert.equal(status, 200);
  assert.ok(html.includes('href="/deputados/57-204554/"'));
  assert.ok(!html.includes("Senado Federal"));
});

for (const [caso, corpo] of [
  ["deputados ausente", { senadores: [] }],
  ["senadores ausente", { deputados: [] }],
  ["deputados não é lista", { deputados: {}, senadores: [] }],
  ["legislatura como texto", { deputados: [{ legislatura: "57", id_camara: 204554 }], senadores: [] }],
  ["id_camara zero", { deputados: [{ legislatura: 57, id_camara: 0 }], senadores: [] }],
  ["id_camara como html", { deputados: [{ legislatura: 57, id_camara: "<script>alert(1)</script>" }], senadores: [] }],
  ["id_senado como texto", { deputados: [], senadores: [{ id_senado: "5895" }] }],
  ["id_senado zero", { deputados: [], senadores: [{ id_senado: 0 }] }],
  ["corpo que não é objeto", "SEGREDO-FORA-DO-FORMATO"],
]) {
  test(`parlamentares fora do formato recusam a página inteira (500): ${caso}`, async () => {
    const { status, html } = await pagina(ID, undefined, { status: 200, corpo });

    assert.equal(status, 500);
    assert.ok(!html.includes(api.url));
    assert.ok(!html.includes("SEGREDO-FORA-DO-FORMATO"));
    assert.ok(!html.includes("<script>alert(1)</script>"));
  });
}

test("resposta de parlamentares com chave desconhecida não chega ao HTML", async () => {
  const { status, html } = await pagina(ID, undefined, {
    status: 200,
    corpo: {
      deputados: [{ legislatura: 57, id_camara: 204554, segredo: "SEGREDO-NO-DEPUTADO" }],
      senadores: [],
      extra: "SEGREDO-NA-RAIZ",
    },
  });

  assert.equal(status, 200);
  assert.ok(!html.includes("SEGREDO"));
});

test("API de parlamentares responde 404 com o perfil existente: 500", async () => {
  const { status } = await pagina(ID, undefined, {
    status: 404,
    corpo: { erro: "não encontrado" },
  });

  assert.equal(status, 500);
});

test("API de parlamentares responde 500: erro genérico, sem o endereço da API", async () => {
  const { status, html } = await pagina(ID, undefined, {
    status: 500,
    corpo: { erro: "SEGREDO-DO-ERRO" },
  });

  assert.equal(status, 500);
  assert.ok(!html.includes(api.url));
  assert.ok(!html.includes("SEGREDO-DO-ERRO"));
});

test("duas candidaturas viram duas seções h2, a do 1º turno primeiro", async () => {
  const segunda = candidatura({
    eleicao: {
      codigo: 6260,
      turno: 2,
      ano: 2026,
      descricao: "Eleições Gerais Estaduais 2026",
      data: "2026-10-25",
    },
  });
  const { html } = await pagina(ID, {
    status: 200,
    corpo: perfil({ candidaturas: [candidatura(), segunda] }),
  });

  assert.equal((html.match(/<h2[ >]/g) ?? []).length, 2);
  assert.ok(html.indexOf("1º turno") !== -1, "faltou o 1º turno");
  assert.ok(html.indexOf("1º turno") < html.indexOf("2º turno"), "ordem dos turnos errada");
});

test("atribuição: fonte, conjunto, coleta em horário de Brasília, link do original e licença", async () => {
  const { html } = await pagina();

  assert.ok(html.includes("TSE: Portal de Dados Abertos"));
  assert.ok(html.includes("Consulta de candidatos 2026"));
  // 2026-11-08T02:17Z é 07/11/2026 23:17 em Brasília.
  assert.match(html, /07\/11\/2026[^<]*23:17/);
  assert.ok(html.includes('href="https://dados.example.org/consulta_cand_2026.zip"'));
  assert.ok(html.includes("cc-by"));
  assert.ok(html.includes('href="https://licencas.example.org/cc-by"'));
});

test("a data de geração pela fonte não aparece (fuso do TSE não verificado)", async () => {
  const controle = await pagina();
  assert.equal(controle.status, 200, "controle: a página precisa existir");

  assert.ok(!controle.html.includes("11:11:11"));
  assert.ok(!controle.html.includes("03/03/2026"));
});

for (const perigoso of [
  "javascript:alert(1)",
  "data:text/html,<b>x</b>",
  "ftp://dados.example.org/x",
  "//evil.example.org/x",
  "vbscript:x",
]) {
  test(`link da fonte que não é http(s) vira texto, sem href: ${perigoso}`, async () => {
    const atribuicao = {
      ...candidatura().atribuicao,
      url_origem: perigoso,
      licenca: { id: "cc-by", url: perigoso },
    };
    const { status, html } = await pagina(ID, {
      status: 200,
      corpo: perfil({ candidaturas: [candidatura({ atribuicao })] }),
    });

    assert.equal(status, 200, "controle: a página precisa existir");
    assert.ok(!/href="(javascript|data|vbscript|ftp|\/\/)/i.test(html), "virou href");
  });
}

test("nome com HTML aparece escapado, sem tag ativa", async () => {
  const { status, html } = await pagina(ID, {
    status: 200,
    corpo: perfil({ nome: "<script>alert(1)</script>" }),
  });

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(!html.includes("<script>alert(1)</script>"));
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
});

test("federação, coligação e situação nulas somem da página", async () => {
  const { status, html } = await pagina();

  assert.equal(status, 200, "controle: a página precisa existir");
  for (const rotulo of ["Federação", "Coligação", "Situação", "Resultado"]) {
    assert.ok(!html.includes(rotulo), `"${rotulo}" não deveria aparecer`);
  }
  assert.ok(!html.includes(">null<"));
  assert.ok(!html.includes("—"));
});

test("federação, coligação, situação e resultado preenchidos aparecem", async () => {
  const cheia = candidatura({
    federacao: { sigla: "FED", nome: "FEDERAÇÃO DE TESTE" },
    coligacao: { nome: "COLIGAÇÃO DE TESTE", composicao: "A / B / C" },
    situacao: "DEFERIDO",
    resultado: "ELEITO",
  });
  const { html } = await pagina(ID, {
    status: 200,
    corpo: perfil({ candidaturas: [cheia] }),
  });

  for (const trecho of [
    "Federação",
    "FEDERAÇÃO DE TESTE",
    "Coligação",
    "COLIGAÇÃO DE TESTE",
    "A / B / C",
    "Situação",
    "DEFERIDO",
    "Resultado",
    "ELEITO",
  ]) {
    assert.ok(html.includes(trecho), `faltou "${trecho}" no HTML`);
  }
});

test("a ficha mostra situação, resultado e votos logo depois de eleição e cargo", async () => {
  // Todas as linhas presentes: um campo nulo some, e a posição dele ficaria sem prova.
  const cheia = candidatura({
    federacao: { sigla: "FED", nome: "FEDERAÇÃO DE TESTE" },
    coligacao: { nome: "COLIGAÇÃO DE TESTE", composicao: "A / B / C" },
    situacao: "DEFERIDO",
    resultado: "ELEITO",
    votos: votos({ nominais: 1500, validos: 1499, destinacao: "Anulado" }),
  });
  const { status, html } = await pagina(ID, {
    status: 200,
    corpo: perfil({ candidaturas: [cheia] }),
  });

  assert.equal(status, 200);
  // Só o `dl` da ficha: o bloco de origem também tem `<dt>` e vem depois do primeiro `</dl>`.
  const [, ficha] =
    /<section(?=[^>]*\bclass="candidatura")[^>]*>[\s\S]*?<dl>([\s\S]*?)<\/dl>/.exec(html) ?? [];
  assert.ok(ficha, "não achei o dl da ficha");
  // Pares rótulo e valor: trocar o valor de duas linhas (Situação e Resultado) também falha.
  assert.deepEqual(
    [...ficha.matchAll(/<dt>([^<]*)<\/dt><dd>([^<]*)<\/dd>/g)].map(([, rotulo, valor]) => [
      rotulo,
      valor,
    ]),
    [
      ["Eleição", "Eleições Gerais Estaduais 2026 (04/10/2026)"],
      ["Cargo", "GOVERNADOR"],
      ["Situação", "DEFERIDO"],
      ["Resultado", "ELEITO"],
      ["Votos nominais (no nome do candidato)", "1.500"],
      ["Votos nominais fora do total de válidos", "1"],
      ["Destinação dos votos (segundo o TSE)", "Anulado"],
      ["Abrangência", "ESTADUAL"],
      ["UF", "AM"],
      ["Unidade eleitoral", "AMAZONAS"],
      ["Número de urna", "55"],
      ["Partido", "PSD: PARTIDO DE TESTE"],
      ["Federação", "FED: FEDERAÇÃO DE TESTE"],
      ["Coligação", "COLIGAÇÃO DE TESTE"],
      ["Composição da coligação", "A / B / C"],
    ],
  );
});

test("chave desconhecida que a API devolva não chega ao HTML", async () => {
  const controle = await pagina();
  assert.equal(controle.status, 200, "controle: a página precisa existir");

  const { html } = await pagina(ID, {
    status: 200,
    corpo: perfil({
      nome_social: "SEGREDO-DO-NOME-SOCIAL",
      pessoa_extra: "SEGREDO-EXTRA",
      candidaturas: [candidatura({ campo_novo: "SEGREDO-NA-CANDIDATURA" })],
    }),
  });

  assert.ok(!html.includes("SEGREDO"));
});

// --- Votos (ADR 0039, fatia 2) ---

test("votos nominais aparecem com separador de milhar", async () => {
  const { status, html } = await pagina(ID, comVotos());

  assert.equal(status, 200);
  assert.match(html, /<dt>Votos nominais \(no nome do candidato\)<\/dt><dd>1\.234\.567<\/dd>/);
  assert.ok(!html.includes("1234567"), "o número cru não deveria aparecer");
});

for (const [numero, esperado] of [
  [0, "0"],
  [7, "7"],
  [999, "999"],
  [1000, "1.000"],
  [12345, "12.345"],
  [100000, "100.000"],
  [999999999999, "999.999.999.999"],
]) {
  test(`separador de milhar: ${numero} vira ${esperado}`, async () => {
    const { status, html } = await pagina(ID, comVotos({ nominais: numero, validos: numero }));

    assert.equal(status, 200);
    assert.ok(
      html.includes(`<dt>Votos nominais (no nome do candidato)</dt><dd>${esperado}</dd>`),
      `faltou "${esperado}" nos votos nominais`,
    );
  });
}

test("votos válidos = nominais: sem a linha dos votos não contados", async () => {
  const { status, html } = await pagina(ID, comVotos());

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(!html.includes("fora do total de válidos"));
  assert.ok(!html.includes("ainda não mostra por que"));
});

test("o aviso do motivo é por candidatura e fica logo depois do </dl> dela", async () => {
  // `destinacao: null` é a linha de uma carga antiga (antes da Sessão 153): só ela mantém o aviso.
  const comDiferenca = candidatura({
    votos: votos({ nominais: 1500, validos: 1499, destinacao: null }),
  });
  const segunda = candidatura({
    eleicao: {
      codigo: 6260,
      turno: 2,
      ano: 2026,
      descricao: "Eleições Gerais Estaduais 2026",
      data: "2026-10-25",
    },
    votos: votos({ nominais: 1000, validos: 1000, destinacao: null }),
  });
  const { status, html } = await pagina(ID, {
    status: 200,
    corpo: perfil({ candidaturas: [comDiferenca, segunda] }),
  });

  assert.equal(status, 200);
  const aviso =
    /<p class="nota">Este site ainda não mostra por que os votos nominais fora do total de válidos não foram contados\.<\/p>/g;
  assert.equal((html.match(aviso) ?? []).length, 1, "o aviso é só da candidatura com diferença");
  assert.match(html, /<\/dl><p class="nota">Este site ainda não mostra/);
  assert.equal((html.match(/<dt>Votos nominais fora do total de válidos<\/dt>/g) ?? []).length, 1);
});

for (const [nominais, validos, diferenca, nominaisNaTela] of [
  [145231, 0, "145.231", "145.231"],
  [2001000, 2000000, "1.000", "2.001.000"],
  [1500, 1499, "1", "1.500"],
]) {
  test(`votos válidos < nominais: mostra ${diferenca} não contados, sem afirmar a causa`, async () => {
    const { status, html } = await pagina(ID, comVotos({ nominais, validos, destinacao: null }));

    assert.equal(status, 200);
    // A linha dos nominais mostra os nominais, e não os válidos nem a diferença.
    assert.ok(
      html.includes(`<dt>Votos nominais (no nome do candidato)</dt><dd>${nominaisNaTela}</dd>`),
      `faltou "${nominaisNaTela}" nos votos nominais`,
    );
    // Sem causa afirmada, mas avisa que a fonte não explica a diferença.
    assert.ok(
      html.includes(
        "Este site ainda não mostra por que os votos nominais fora do total de válidos não foram contados.",
      ),
      "faltou o aviso de que o motivo não é mostrado",
    );
    assert.ok(
      html.includes(`<dt>Votos nominais fora do total de válidos</dt><dd>${diferenca}</dd>`),
      `faltou a diferença ${diferenca}`,
    );
    assert.ok(!html.includes("sub judice"), "a causa não foi medida para todos os casos");
    assert.ok(!html.includes("indeferid"));
  });
}

// --- Destinação dos votos e nota de vice/suplente (ADR 0039, fatia 3, decisões de 2026-12-02) ---

for (const rotulo of ["Válido", "Anulado sub judice", "Anulado", "Válido (legenda)"]) {
  test(`destinação dos votos: mostra o rótulo do TSE "${rotulo}", sem explicar`, async () => {
    const { status, html } = await pagina(ID, comVotos({ nominais: 1500, validos: 1499, destinacao: rotulo }));

    assert.equal(status, 200);
    assert.equal(
      (html.match(/<dt>Destinação dos votos \(segundo o TSE\)<\/dt>/g) ?? []).length,
      1,
    );
    assert.ok(
      html.includes(`<dt>Destinação dos votos (segundo o TSE)</dt><dd>${rotulo}</dd>`),
      `faltou o rótulo "${rotulo}"`,
    );
    // O rótulo substitui o aviso genérico; a diferença continua na tela.
    assert.ok(!html.includes("ainda não mostra por que"));
    assert.ok(html.includes("<dt>Votos nominais fora do total de válidos</dt><dd>1</dd>"));
  });
}

test("destinação dos votos: sem destinação (carga antiga) e sem diferença, a linha não aparece", async () => {
  const controle = await pagina(ID, comVotos({ destinacao: "Válido" }));
  assert.ok(controle.html.includes("Destinação dos votos"), "controle: com destinação ela aparece");

  const { status, html } = await pagina(ID, comVotos({ destinacao: null }));

  assert.equal(status, 200);
  assert.ok(!html.includes("Destinação dos votos"));
});

test("destinação dos votos: o rótulo com HTML sai escapado", async () => {
  const { status, html } = await pagina(ID, comVotos({ destinacao: "<b>Anulado</b>" }));

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(!html.includes("<b>Anulado</b>"));
  assert.ok(html.includes("&lt;b&gt;Anulado&lt;/b&gt;"));
});

test("destinação dos votos: 40 caracteres é o limite aceito", async () => {
  const { status, html } = await pagina(ID, comVotos({ destinacao: "x".repeat(40) }));

  assert.equal(status, 200);
  assert.ok(html.includes("x".repeat(40)));
});

const NOTA_DO_CARGO = '<p class="nota">O TSE não publica votos separados para este cargo (vice e suplente).</p>';

test("vice e suplente: a nota factual aparece uma vez, e sem linha de votos", async () => {
  const { status, html } = await pagina(ID, {
    status: 200,
    corpo: perfil({
      candidaturas: [candidatura({ cargo: "VICE-GOVERNADOR", cargo_sem_votos_na_fonte: true })],
    }),
  });

  assert.equal(status, 200);
  assert.equal(html.split(NOTA_DO_CARGO).length - 1, 1);
  assert.ok(!html.includes("Votos nominais"));
  // Só diz o que foi medido: não afirma de quem são os votos desse cargo.
  assert.ok(!html.includes("titular"));
  assert.ok(!html.includes("chapa"));
});

test("titular sem votos (marca falsa): nenhuma nota, a causa não foi medida", async () => {
  const controle = await pagina(ID, {
    status: 200,
    corpo: perfil({ candidaturas: [candidatura({ cargo_sem_votos_na_fonte: true })] }),
  });
  assert.ok(controle.html.includes(NOTA_DO_CARGO), "controle: a nota existe com a marca");

  const { status, html } = await pagina();

  assert.equal(status, 200);
  assert.ok(!html.includes("não publica votos separados"));
});

test("a nota do cargo é por candidatura", async () => {
  const vice = candidatura({ cargo: "VICE-GOVERNADOR", cargo_sem_votos_na_fonte: true });
  const titular = candidatura({
    eleicao: {
      codigo: 6260,
      turno: 2,
      ano: 2026,
      descricao: "Eleições Gerais Estaduais 2026",
      data: "2026-10-25",
    },
    votos: votos(),
  });
  const { status, html } = await pagina(ID, {
    status: 200,
    corpo: perfil({ candidaturas: [vice, titular] }),
  });

  assert.equal(status, 200);
  assert.equal(html.split(NOTA_DO_CARGO).length - 1, 1);
});

// Titular sem linha de votos numa eleição cujo arquivo de votos já foi coletado (ADR 0039, Sessão
// 160): a nota diz só o que a nossa carga tem, com a data do arquivo em horário de Brasília.
const FRAGMENTO_DA_NOTA = "Este site não tem votos para esta candidatura na carga do arquivo";
const notaSemVotos = (data) =>
  `<p class="nota">${FRAGMENTO_DA_NOTA} de votos do TSE de ${data}. ` +
  "Isso não quer dizer que o candidato não teve votos.</p>";

const semVotosNaFonte = (geradoEm) => ({ gerado_pela_fonte_em: geradoEm });

test("titular sem linha de votos: a nota factual aparece uma vez, com a data do arquivo", async () => {
  const { status, html } = await pagina(ID, {
    status: 200,
    corpo: perfil({
      candidaturas: [candidatura({ sem_votos_na_fonte: semVotosNaFonte("2026-12-05T11:31:38+00:00") })],
    }),
  });

  assert.equal(status, 200);
  assert.equal(html.split(notaSemVotos("05/12/2026")).length - 1, 1);
  assert.ok(!html.includes("Votos nominais"));
  assert.ok(!html.includes("não publica votos separados"));
});

// Brasília é UTC-3: a virada do dia é 03:00 UTC (02:59:59 UTC ainda é 23:59:59 do dia anterior).
for (const [instante, dia] of [
  ["2026-12-06T02:30:00+00:00", "05/12/2026"],
  ["2026-12-06T02:59:59+00:00", "05/12/2026"],
  ["2026-12-06T03:00:00+00:00", "06/12/2026"],
  ["2026-12-05T11:31:38.123456+00:00", "05/12/2026"],
]) {
  test(`a data da nota é a de Brasília, não a do dia em UTC: ${instante}`, async () => {
    const { status, html } = await pagina(ID, {
      status: 200,
      corpo: perfil({ candidaturas: [candidatura({ sem_votos_na_fonte: semVotosNaFonte(instante) })] }),
    });

    assert.equal(status, 200);
    assert.ok(html.includes(notaSemVotos(dia)));
  });
}

test("sem a marca (null): nenhuma nota de titular sem linha de votos", async () => {
  const controle = await pagina(ID, {
    status: 200,
    corpo: perfil({
      candidaturas: [candidatura({ sem_votos_na_fonte: semVotosNaFonte("2026-12-05T11:31:38+00:00") })],
    }),
  });
  assert.ok(controle.html.includes(FRAGMENTO_DA_NOTA), "controle: a nota existe");

  const { status, html } = await pagina();

  assert.equal(status, 200);
  assert.ok(!html.includes(FRAGMENTO_DA_NOTA));
});

test("a nota de titular sem linha de votos é por candidatura", async () => {
  const sem = candidatura({ sem_votos_na_fonte: semVotosNaFonte("2026-12-05T11:31:38+00:00") });
  const outra = candidatura({
    eleicao: {
      codigo: 6260,
      turno: 2,
      ano: 2026,
      descricao: "Eleições Gerais Estaduais 2026",
      data: "2026-10-25",
    },
    votos: votos(),
  });
  const { status, html } = await pagina(ID, {
    status: 200,
    corpo: perfil({ candidaturas: [sem, outra] }),
  });

  assert.equal(status, 200);
  assert.equal(html.split(notaSemVotos("05/12/2026")).length - 1, 1);
  // Qualquer outra nota do mesmo tipo (data errada, "null") também conta: só a 1ª candidatura tem.
  assert.equal(html.split(`<p class="nota">${FRAGMENTO_DA_NOTA}`).length - 1, 1);
});

for (const [caso, valor] of Object.entries({
  "campo ausente": undefined,
  "texto no lugar do objeto": "2026-12-05T11:31:38+00:00",
  "objeto vazio": {},
  "data que não é texto": { gerado_pela_fonte_em: 20261205 },
  "data que não é um instante": { gerado_pela_fonte_em: "ontem" },
  "ano solto que o Date lê": { gerado_pela_fonte_em: "2026" },
  "data sem hora e fuso": { gerado_pela_fonte_em: "2026-12-05" },
})) {
  test(`nota de titular sem linha fora do formato recusa a resposta inteira (500): ${caso}`, async () => {
    const { status, html } = await pagina(ID, {
      status: 200,
      corpo: perfil({ candidaturas: [candidatura({ sem_votos_na_fonte: valor })] }),
    });

    assert.equal(status, 500);
    assert.ok(!html.includes("FULANO DE TESTE"), "a resposta inteira deveria ser recusada");
  });
}

for (const [caso, valor] of Object.entries({
  "marca ausente": undefined,
  "marca como texto": "true",
  "marca nula": null,
  "marca numérica": 1,
})) {
  test(`marca de cargo fora do formato recusa a resposta inteira (500): ${caso}`, async () => {
    const { status, html } = await pagina(ID, {
      status: 200,
      corpo: perfil({ candidaturas: [candidatura({ cargo_sem_votos_na_fonte: valor })] }),
    });

    assert.equal(status, 500);
    assert.ok(!html.includes("FULANO DE TESTE"), "a resposta inteira deveria ser recusada");
  });
}

test("sem votos (null): nem a linha de votos nem a origem dos votos aparecem", async () => {
  const controle = await pagina(ID, comVotos());
  assert.equal(controle.status, 200, "controle: a página com votos precisa existir");

  const { status, html } = await pagina();

  assert.equal(status, 200);
  assert.ok(!html.includes("Votos nominais"));
  assert.ok(!html.includes("Origem dos votos"));
  assert.ok(!html.includes("Votação por candidato"));
  // Conta os títulos renderizados: o texto cru também vai no payload que o Next embute na página.
  assert.equal((html.match(/<h3>Origem da candidatura<\/h3>/g) ?? []).length, 1);
  assert.equal((html.match(/<h3>Origem dos votos<\/h3>/g) ?? []).length, 0);
});

test("origem na ficha da candidatura continua nível 3, sem salto", async () => {
  const { html } = await pagina(ID, comVotos());

  assert.deepEqual(niveisDasOrigens(html), [3, 3]);
  assert.deepEqual(saltosDeTitulo(html), []);
});

test("origem dos votos é um bloco à parte, com o conjunto, a coleta e a licença dos votos", async () => {
  const { status, html } = await pagina(ID, comVotos());

  assert.equal(status, 200);
  assert.equal((html.match(/<h3>Origem dos votos<\/h3>/g) ?? []).length, 1);
  assert.equal((html.match(/<h3>Origem da candidatura<\/h3>/g) ?? []).length, 1);
  // Cada bloco diz a que dado se refere: a licença da candidatura não cobre os votos.
  assert.equal((html.match(/<h3>Origem dos dados<\/h3>/g) ?? []).length, 0);
  assert.ok(html.includes("Votação por candidato, município e zona 2026"));
  // 2026-12-02T14:30Z é 02/12/2026 11:30 em Brasília.
  assert.match(html, /02\/12\/2026[^<]*11:30/);
  assert.ok(html.includes('href="https://dados.example.org/votacao_candidato_munzona_2026.zip"'));
  assert.ok(html.includes("cc-by-votos"));
  assert.ok(html.includes('href="https://licencas.example.org/votos"'));
  // A origem da candidatura continua a dela.
  assert.ok(html.includes("Consulta de candidatos 2026"));
  assert.ok(html.includes('href="https://licencas.example.org/cc-by"'));
});

test("a data de geração dos votos pela fonte também não aparece (fuso não verificado)", async () => {
  const { status, html } = await pagina(ID, comVotos());

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(!html.includes("08:31:46"));
  assert.ok(!html.includes("01/12/2026"));
});

test("link da origem dos votos que não é http(s) vira texto, sem href", async () => {
  const perigosa = votos().atribuicao;
  const { status, html } = await pagina(
    ID,
    comVotos({
      atribuicao: {
        ...perigosa,
        url_origem: "javascript:alert(1)",
        licenca: { id: "cc-by-votos", url: "data:text/html,<b>x</b>" },
      },
    }),
  );

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(!html.includes('href="javascript:'));
  assert.ok(!html.includes('href="data:'));
  assert.ok(html.includes("javascript:alert(1)"), "o texto da fonte deve aparecer");
});

test("conjunto dos votos com HTML aparece escapado e chave desconhecida não chega ao HTML", async () => {
  const base = votos().atribuicao;
  const { status, html } = await pagina(
    ID,
    comVotos({
      campo_novo: "SEGREDO-NOS-VOTOS",
      atribuicao: { ...base, conjunto: "<script>alert(1)</script>", campo_novo: "SEGREDO-NA-ORIGEM" },
    }),
  );

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(!html.includes("<script>alert(1)</script>"));
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
  assert.ok(!html.includes("SEGREDO"));
});

const SEGREDO_DOS_VOTOS = "SEGREDO-NO-VALOR-INVALIDO";
const VOTOS_FORA_DO_FORMATO = {
  "nominais como texto": { nominais: "500" },
  "nominais com o segredo": { nominais: SEGREDO_DOS_VOTOS },
  "nominais negativo": { nominais: -1, validos: -1 },
  "nominais fracionário": { nominais: 1.5, validos: 1 },
  "nominais nulo": { nominais: null },
  "nominais ausente": { nominais: undefined },
  "válidos como texto": { validos: "450" },
  "válidos negativo": { validos: -1 },
  "válidos ausente": { validos: undefined },
  "válidos acima dos nominais": { nominais: 100, validos: 101 },
  "destinação ausente": { destinacao: undefined },
  "destinação vazia": { destinacao: "" },
  "destinação só com espaços": { destinacao: "   " },
  "destinação numérica": { destinacao: 5 },
  "destinação com 41 caracteres": { destinacao: "x".repeat(41) },
  "atribuição ausente": { atribuicao: undefined },
  "atribuição sem a fonte": { atribuicao: { conjunto: "X" } },
  "atribuição sem o conjunto": { atribuicao: { fonte: "TSE" } },
  "votos como texto": "votos",
  "votos como lista": [],
  "chave votos ausente": undefined,
};

for (const [caso, mudanca] of Object.entries(VOTOS_FORA_DO_FORMATO)) {
  test(`votos fora do formato recusam a resposta inteira (500, sem vazar): ${caso}`, async () => {
    const votosRuins = typeof mudanca === "object" && !Array.isArray(mudanca) ? votos(mudanca) : mudanca;
    const { status, html } = await pagina(ID, {
      status: 200,
      corpo: perfil({ candidaturas: [candidatura({ votos: votosRuins })] }),
    });

    assert.equal(status, 500);
    assert.ok(!html.includes(SEGREDO_DOS_VOTOS));
    assert.ok(!html.includes(api.url));
    assert.ok(!html.includes("FULANO DE TESTE"), "a resposta inteira deveria ser recusada");
  });
}

test("API responde 404: página 404 em português", async () => {
  const { status, html } = await pagina(ID, { status: 404, corpo: { erro: "não encontrado" } });

  assert.equal(status, 404);
  assert.match(html, /não encontrad/i);
  assert.ok(api.chamadas.includes(CAMINHO_DA_API), "a API não foi chamada");
});

test("API responde 500: erro genérico, sem o endereço da API", async () => {
  const { status, html } = await pagina(ID, { status: 500, corpo: { erro: "boom" } });

  assert.equal(status, 500);
  assert.ok(api.chamadas.includes(CAMINHO_DA_API), "a API não foi chamada");
  assert.ok(!html.includes(api.url));
  assert.ok(!html.includes(new URL(api.url).host));
});

test("API fora do ar: erro 500 sem o endereço da API", async () => {
  const porta = api.url.split(":").pop();
  const parado = await iniciarNext({ apiUrl: "http://127.0.0.1:9" });
  try {
    const controle = await fetch(`${parado.base}/saude/`);
    assert.equal(controle.status, 200, "controle: o front precisa estar no ar");

    const resposta = await fetch(`${parado.base}/pessoas/${ID}/`);
    const html = await resposta.text();

    assert.equal(resposta.status, 500);
    assert.ok(!html.includes("127.0.0.1:9"));
    assert.ok(!html.includes(porta));
  } finally {
    parado.parar();
  }
});

test("API que não responde estoura o tempo limite e dá erro 500", async () => {
  const lento = await iniciarNext({ apiUrl: api.url, env: { API_TIMEOUT_MS: "400" } });
  try {
    api.resposta = () => ({ travar: true });
    const antes = Date.now();

    const resposta = await fetch(`${lento.base}/pessoas/${ID}/`);

    assert.equal(resposta.status, 500);
    assert.ok(Date.now() - antes < 10_000, "não respeitou o tempo limite");
  } finally {
    lento.parar();
  }
});

// A rota do Django (`apps/elections/urls.py`) só casa `[0-9]{4}-[1-9][0-9]{0,11}`: o SQ não tem
// zero à esquerda nem é `0`, e só dígitos ASCII. O front recusa o mesmo, sem chamar a API.
// "2026-040002532272" é o id da fixture com um zero na frente; "2024-0123" não tem relação com ela;
// os dígitos árabe-índicos (٢٠٢٦ = 2026) são guarda de regressão: passam também com o código antigo
// (o `\d` do JS já era só ASCII), por isso não estão entre as falhas do controle.
const IDS_FORA_DA_ROTA = [
  "2026-abc",
  "20261",
  "2026-1000000000001",
  "2026-",
  "abcd-123",
  "2026-040002532272",
  "2024-0123",
  "2026-0",
  "2026-00",
  "٢٠٢٦-123",
  "2026-١٢٣",
];

for (const invalido of IDS_FORA_DA_ROTA) {
  test(`id malformado dá 404 sem chamar a API: ${invalido}`, async () => {
    const controle = await pagina();
    assert.equal(controle.status, 200, "controle: a página precisa existir");
    const antes = api.chamadas.length;

    const { status } = await pagina(invalido);

    assert.equal(status, 404);
    assert.equal(api.chamadas.length, antes, "chamou a API com um id inválido");
  });
}

// Nenhum id que a rota aceita pode ser recusado: o menor SQ, o maior de 12 dígitos, um com zero no
// meio e um ciclo com zeros na frente (o ciclo é `[0-9]{4}` na rota, então "0000" casa).
for (const canonico of ["2024-123", "2026-1", "2026-999999999999", "2026-100200", "0000-5"]) {
  test(`id canônico segue para a API: ${canonico}`, async () => {
    api.chamadas.length = 0;

    const { status } = await pagina(canonico);

    assert.equal(status, 200);
    assert.deepEqual(api.chamadas, [
      `GET /internal/v1/pessoas/${canonico}/`,
      `GET /internal/v1/pessoas/${canonico}/parlamentares/`,
    ]);
  });
}

test("id válido: a API recebe o perfil e os parlamentares da pessoa", async () => {
  api.chamadas.length = 0;

  await pagina();

  assert.deepEqual(api.chamadas, [
    CAMINHO_DA_API,
    `GET /internal/v1/pessoas/${ID}/parlamentares/`,
  ]);
});

test("estrutura: idioma pt-BR, um h1, título com o descritor e noindex", async () => {
  const { status, html } = await pagina();

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.match(html, /<html[^>]*lang="pt-BR"/);
  assert.equal((html.match(/<h1[ >]/g) ?? []).length, 1);
  assert.match(html, /<title>[^<]*transparência e inteligência cívica[^<]*<\/title>/);
  assert.match(html, /<meta name="robots" content="noindex/);
});
