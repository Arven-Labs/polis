// Votações do Senado (`/senado/votacoes/` e `/senado/votacoes/<codigo>/`, ADR 0029 e 0030), contra o
// servidor de produção e uma API falsa. Dados todos sintéticos. O que mais importa: na votação
// secreta a página nunca mostra "Voto" (só participação), e uma resposta da API que misture as
// formas é recusada inteira; sigla só ganha significado se estiver na legenda medida (Rodada 4 de
// `project/fontes/senado.md`); o resultado A/R aparece com a nota de que é leitura do placar.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { iniciarApiFalsa, iniciarNext, niveisDasOrigens, saltosDeTitulo } from "./helpers.mjs";

const CAMINHO_DA_LISTA = "/internal/v1/senado/votacoes/";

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

function atribuicaoPadrao(extra = {}) {
  return {
    fonte: "Senado Federal: Dados Abertos",
    conjunto: "Votações do Senado",
    coletado_em: "2026-11-13T09:00:00+00:00",
    url_origem: "https://dados.example.org/dadosabertos/votacao.json",
    licenca: { id: null, url: null },
    ...extra,
  };
}

function item(extra = {}) {
  return {
    codigo: 7001,
    data: "2026-11-12",
    identificacao: "PL 1/2026",
    ementa: "Dispõe sobre um assunto de teste.",
    resultado: "A",
    secreta: false,
    ...extra,
  };
}

function lista({ votacoes = [item()], pagina = 1, total_paginas = 1, atribuicao } = {}) {
  return {
    votacoes,
    pagina,
    total_paginas,
    atribuicao: atribuicao === undefined ? atribuicaoPadrao() : atribuicao,
  };
}

function votante(id, nome, sigla, extra = {}) {
  return { id_senado: id, nome, partido: "XYZ", uf: "SP", sigla, tem_perfil: false, ...extra };
}

function votacao(extra = {}) {
  return {
    codigo: 7001,
    data: "2026-11-12",
    sigla: "PL",
    numero: "1",
    ano: 2026,
    identificacao: "PL 1/2026",
    ementa: "Dispõe sobre um assunto de teste.",
    resultado: "A",
    secreta: false,
    id_processo: 100,
    tem_processo: false,
    codigo_materia: 200,
    totais_da_fonte: { sim: null, nao: null, abstencao: null },
    ...extra,
  };
}

function aberta({ votos, ...extra } = {}) {
  return {
    votacao: votacao(),
    contagem_por_sigla: { Sim: 2, Não: 1, AP: 1 },
    votos: votos ?? [
      votante(1, "Ana", "Sim"),
      votante(2, "Bruno", "Sim"),
      votante(3, "Carla", "Não"),
      votante(4, "Davi", "AP"),
    ],
    atribuicao: atribuicaoPadrao(),
    ...extra,
  };
}

function secreta(extra = {}) {
  return {
    votacao: votacao({
      codigo: 7002,
      identificacao: "MSF 9/2026",
      secreta: true,
      totais_da_fonte: { sim: 43, nao: 2, abstencao: 1 },
    }),
    contagem_por_sigla: { Votou: 3, AP: 1 },
    participacao: [
      votante(1, "Ana", "Votou"),
      votante(2, "Bruno", "Votou"),
      votante(3, "Carla", "Votou"),
      votante(4, "Davi", "AP"),
    ],
    atribuicao: atribuicaoPadrao(),
    ...extra,
  };
}

async function abrir(caminho, resposta) {
  api.resposta = () => resposta;
  const retorno = await fetch(`${front.base}${caminho}`);
  return { status: retorno.status, html: await retorno.text() };
}

const listaOk = (corpo = lista()) => abrir("/senado/votacoes/", { status: 200, corpo });
const detalhe = (corpo = aberta(), codigo = corpo?.votacao?.codigo ?? 7001) =>
  abrir(`/senado/votacoes/${codigo}/`, { status: 200, corpo });

// --- Lista ---------------------------------------------------------------------------------------

// P-28, tarefa 3, fatia 2b: as tabelas do detalhe (contagem e votos, 2 a 4 colunas curtas) ficam
// fora desta fatia, porque a de 4 colunas é de texto curto e não se estima que estoure a 375 px
// (inferência, não medido), e não viram região rolável.
test("detalhe: as tabelas (contagem e votos) não viram região rolável", async () => {
  const { status, html } = await detalhe();

  assert.equal(status, 200);
  assert.ok(html.includes("<caption>Contagem por sigla"), "premissa: a contagem existe");
  assert.ok(html.includes('<th scope="col">Partido</th>'), "premissa: a tabela de votos existe");
  assert.ok(!html.includes('role="region"'));
  assert.ok(!html.includes('class="rolagem"'));
});

test("detalhe: Contagem é estreita; Votos é .tabela-larga", async () => {
  const { html } = await detalhe();

  assert.ok(
    html.includes('<table class="tabela"><caption>Contagem por sigla, contado pelo polis a partir dos votos</caption>'),
  );
  assert.ok(html.includes('<table class="tabela tabela-larga"><caption>Votos</caption>'));
});

test("lista: a origem é um título de nível 2, sem salto depois do h1", async () => {
  const { html } = await listaOk();

  assert.deepEqual(niveisDasOrigens(html), [2]);
  assert.deepEqual(saltosDeTitulo(html), []);
});

test("detalhe: a origem é um título de nível 2, sem salto depois do h1", async () => {
  const { html } = await detalhe();

  assert.deepEqual(niveisDasOrigens(html), [2]);
  assert.deepEqual(saltosDeTitulo(html), []);
});

test("lista: identificação, data, ementa, resultado e link para o detalhe", async () => {
  const { status, html } = await listaOk();

  assert.equal(status, 200);
  assert.ok(html.includes("PL 1/2026"));
  assert.ok(html.includes("12/11/2026"));
  assert.ok(html.includes("Dispõe sobre um assunto de teste."));
  assert.ok(html.includes("Aprovada"));
  assert.ok(html.includes('href="/senado/votacoes/7001/"'));
});

test("lista: votação secreta vem marcada, a aberta não", async () => {
  const { html } = await listaOk(
    lista({ votacoes: [item(), item({ codigo: 7002, identificacao: "MSF 9/2026", secreta: true })] }),
  );

  // Conta só na marcação: o payload do React (`self.__next_f`) repete o texto no mesmo HTML.
  assert.equal((html.match(/<span class="detalhe">Votação secreta<\/span>/g) ?? []).length, 1);
});

// "Aprovada"/"Rejeitada" é leitura do placar (a fonte manda só a letra): a nota sai uma vez sob a
// lista, e só quando há linha lida assim. Conta só na marcação (o payload do React repete o texto).
const notasDoResultado = (html) =>
  (html.match(/<p class="nota">O Senado informa só a letra;/g) ?? []).length;

test("lista: a nota do resultado lido pelo placar sai uma vez só, com linhas A e R", async () => {
  const { html } = await listaOk(
    lista({ votacoes: [item(), item({ codigo: 7002, resultado: "R" })] }),
  );

  assert.ok(html.includes("Aprovada") && html.includes("Rejeitada"), "controle: as duas palavras");
  assert.equal(notasDoResultado(html), 1);
});

test("lista: só resultado desconhecido (X) não leva a nota do resultado", async () => {
  const { html } = await listaOk(
    lista({ votacoes: [item({ resultado: "X" }), item({ codigo: 7002, resultado: "Y" })] }),
  );

  assert.ok(!html.includes("Aprovada") && !html.includes("Rejeitada"), "controle: nenhuma palavra");
  assert.equal(notasDoResultado(html), 0);
});

test("lista: X antes e A depois: a nota do resultado sai (basta uma linha lida pelo placar)", async () => {
  const { html } = await listaOk(
    lista({ votacoes: [item({ resultado: "X" }), item({ codigo: 7002 })] }),
  );

  assert.equal(notasDoResultado(html), 1);
});

test("lista vazia: nenhuma nota do resultado", async () => {
  const { html } = await listaOk(lista({ votacoes: [] }));

  assert.equal(notasDoResultado(html), 0);
});

test("lista: primeira de duas páginas tem 'Próxima' e não tem 'Anterior'", async () => {
  const { html } = await listaOk(lista({ pagina: 1, total_paginas: 2 }));

  assert.ok(html.includes('href="/senado/votacoes/?pagina=2"'));
  assert.ok(html.includes("Próxima"));
  assert.ok(!html.includes("Anterior"));
});

test("lista: última página tem 'Anterior' e não tem 'Próxima'", async () => {
  const { html } = await abrir("/senado/votacoes/?pagina=2", {
    status: 200,
    corpo: lista({ pagina: 2, total_paginas: 2 }),
  });

  assert.ok(html.includes('href="/senado/votacoes/?pagina=1"'));
  assert.ok(html.includes("Anterior"));
  assert.ok(!html.includes("Próxima"));
});

test("lista: a página pedida segue para a API", async () => {
  api.chamadas.length = 0;

  await abrir("/senado/votacoes/?pagina=2", { status: 200, corpo: lista({ pagina: 2, total_paginas: 2 }) });

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?pagina=2`]);
});

test("lista: página de 4 dígitos (a maior) segue para a API", async () => {
  api.chamadas.length = 0;

  await abrir("/senado/votacoes/?pagina=9999", { status: 200, corpo: lista({ pagina: 9999 }) });

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?pagina=9999`]);
});

// "02" e "0002" valiam 2 com o `[0-9]{1,4}`; a regra do `?pagina=` é `[1-9][0-9]{0,3}` (sem zero à
// esquerda), então vira a 1. "٢" (2 em dígito árabe-índico) é guarda de regressão: passa também com
// o código antigo.
for (const invalida of ["abc", "0", "-1", "99999", "1.5", "", "02", "0002", "٢"]) {
  test(`lista: página inválida vira a primeira: "${invalida}"`, async () => {
    api.chamadas.length = 0;

    const { status } = await abrir(`/senado/votacoes/?pagina=${invalida}`, {
      status: 200,
      corpo: lista(),
    });

    assert.equal(status, 200);
    assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}?pagina=1`]);
  });
}

test("lista: além da última, aviso e link para a primeira", async () => {
  const { status, html } = await abrir("/senado/votacoes/?pagina=9", {
    status: 200,
    corpo: lista({ votacoes: [], pagina: 9, total_paginas: 2, atribuicao: null }),
  });

  assert.equal(status, 200);
  assert.ok(html.includes("Nenhuma votação nesta página"));
  // O menu também aponta para /senado/votacoes/: o teste exige o link com o texto da página.
  assert.match(html, /<a href="\/senado\/votacoes\/">Voltar para a primeira página<\/a>/);
});

test("lista: sem nenhuma votação coletada, aviso e nada de atribuição", async () => {
  const { status, html } = await listaOk(
    lista({ votacoes: [], pagina: 1, total_paginas: 0, atribuicao: null }),
  );

  assert.equal(status, 200);
  assert.ok(html.includes("Nenhuma votação coletada ainda"));
  assert.ok(!html.includes("Origem dos dados"));
});

test("lista: mostra a origem dos dados", async () => {
  const { html } = await listaOk();

  assert.ok(html.includes("Origem dos dados"));
  assert.ok(html.includes("Senado Federal: Dados Abertos"));
  assert.ok(html.includes("Votações do Senado"));
});

test("lista fora do formato (código que não é inteiro): erro 500 sem vazar", async () => {
  const { status, html } = await listaOk(
    lista({ votacoes: [item({ codigo: "../../admin/SEGREDO" })] }),
  );

  assert.equal(status, 500);
  assert.ok(!html.includes("SEGREDO"));
});

// O `codigo` vira `href` na lista; a rota do detalhe só casa `[1-9][0-9]{0,8}`. Fora dela, a
// resposta é recusada inteira, como nas listas de deputados, senadores e processos.
for (const codigo of [0, -1, 1000000000, 2147483647]) {
  test(`lista: código fora da rota é recusado inteiro: ${codigo}`, async () => {
    const controle = await listaOk();
    assert.equal(controle.status, 200, "controle: a lista válida precisa dar 200");

    const { status, html } = await listaOk(lista({ votacoes: [item({ codigo })] }));

    assert.equal(status, 500);
    assert.ok(!html.includes("PL 1/2026"));
  });
}

test("lista: maior código da rota (999999999) vira link", async () => {
  const { status, html } = await listaOk(lista({ votacoes: [item({ codigo: 999999999 })] }));

  assert.equal(status, 200);
  assert.ok(html.includes('href="/senado/votacoes/999999999/"'));
});

test("navegação principal tem o link para as votações do Senado", async () => {
  const { html } = await listaOk();

  assert.match(html, /<nav[^>]*>.*href="\/senado\/votacoes\/"[^>]*>Votações do Senado<\/a>/s);
});

// --- Detalhe: aberta -----------------------------------------------------------------------------

test("detalhe aberto: identificação no h1, data, ementa e 'Aprovada (A)' com a nota do placar", async () => {
  const { status, html } = await detalhe();

  assert.equal(status, 200);
  assert.match(html, /<h1[^>]*>PL 1\/2026<\/h1>/);
  assert.ok(html.includes("12/11/2026"));
  assert.ok(html.includes("Dispõe sobre um assunto de teste."));
  assert.ok(html.includes("Aprovada (A)"));
  assert.ok(html.includes("o polis a lê pelo placar"));
});

test("detalhe: resultado R aparece como 'Rejeitada (R)'", async () => {
  const corpo = aberta();
  corpo.votacao.resultado = "R";

  const { html } = await detalhe(corpo);

  assert.ok(html.includes("Rejeitada (R)"));
  assert.ok(!html.includes("Aprovada"));
});

test("detalhe: resultado desconhecido aparece cru, sem virar aprovada nem rejeitada", async () => {
  const corpo = aberta();
  corpo.votacao.resultado = "X";

  const { status, html } = await detalhe(corpo);

  assert.equal(status, 200);
  assert.ok(!html.includes("Aprovada") && !html.includes("Rejeitada"));
  assert.match(html, />X</);
});

test("detalhe aberto: tabela com a coluna 'Voto' e a linha de cada senador", async () => {
  const { html } = await detalhe();

  assert.match(html, /<th[^>]*>Voto<\/th>/);
  // Partido e Voto levam `palavra-inteira` (P-22, PR #1363); Nome e UF não.
  assert.match(
    html,
    /<td>Ana<\/td><td class="palavra-inteira">XYZ<\/td><td>SP<\/td><td class="palavra-inteira">Sim<\/td>/,
  );
});

test("detalhe aberto: contagem rotulada como do polis", async () => {
  const { html } = await detalhe();

  assert.ok(html.includes("contado pelo polis a partir dos votos"));
});

test("sigla da legenda medida aparece por extenso, com a sigla ao lado", async () => {
  const { html } = await detalhe();

  assert.ok(html.includes("Atividade parlamentar (AP)"));
});

test("sigla fora da legenda aparece crua, com a nota de que não foi verificada", async () => {
  const controle = await detalhe();
  assert.ok(!controle.html.includes("não verificou o significado"), "controle: sem sigla nova, sem nota");

  const { html } = await detalhe(aberta({ votos: [votante(1, "Ana", "ZZ-NOVA")] }));

  assert.match(html, /<td class="palavra-inteira">ZZ-NOVA<\/td>/);
  assert.ok(html.includes("não verificou o significado"));
});

test("'S/Partido' aparece como 'Sem partido'", async () => {
  const { html } = await detalhe(aberta({ votos: [votante(1, "Ana", "Sim", { partido: "S/Partido" })] }));

  assert.ok(html.includes("Sem partido"));
  assert.ok(!html.includes("S/Partido"));
});

test("partido nulo deixa a célula vazia, sem 'null'", async () => {
  const { html } = await detalhe(aberta({ votos: [votante(1, "Ana", "Sim", { partido: null })] }));

  assert.match(html, /<td>Ana<\/td><td class="palavra-inteira"><\/td><td>SP<\/td>/);
  assert.ok(!html.includes(">null<"));
});

test("nome com HTML aparece escapado", async () => {
  const { status, html } = await detalhe(
    aberta({ votos: [votante(1, "<script>alert(1)</script>", "Sim")] }),
  );

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(!html.includes("<script>alert(1)</script>"));
  assert.ok(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
});

test("detalhe: mostra a origem dos dados", async () => {
  const { html } = await detalhe();

  assert.ok(html.includes("Origem dos dados"));
  assert.ok(html.includes("Votações do Senado"));
});

// --- Detalhe: secreta ----------------------------------------------------------------------------

test("secreta: aviso, total do Senado e tabela de participação sem coluna 'Voto'", async () => {
  const { status, html } = await detalhe(secreta());

  assert.equal(status, 200);
  assert.ok(html.includes("o Senado não divulga o voto de cada senador"));
  assert.ok(html.includes("Participação"));
  assert.match(html, /<th[^>]*>Situação<\/th>/);
  assert.ok(!/<th[^>]*>Voto<\/th>/.test(html), "a secreta tem coluna 'Voto'");
  assert.ok(html.includes("total informado pelo Senado"));
  assert.match(html, /<td>Sim<\/td><td>43<\/td>/);
});

test("secreta: 'Votou' aparece como participação, nunca sozinho como se fosse voto", async () => {
  const { html } = await detalhe(secreta());

  assert.ok(html.includes("Votou (voto secreto)"));
  assert.ok(!/<td[^>]*>Votou<\/td>/.test(html));
});

const misturadas = {
  "secreta com 'votos'": () => {
    const corpo = secreta();
    corpo.votos = corpo.participacao;
    delete corpo.participacao;
    return corpo;
  },
  "aberta com 'participacao'": () => {
    const corpo = aberta();
    corpo.participacao = corpo.votos;
    delete corpo.votos;
    return corpo;
  },
  "as duas chaves": () => ({ ...secreta(), votos: secreta().participacao }),
  "nenhuma das chaves": () => {
    const corpo = aberta();
    delete corpo.votos;
    return corpo;
  },
};

for (const [nome, montar] of Object.entries(misturadas)) {
  test(`resposta que mistura as formas é recusada inteira: ${nome}`, async () => {
    const { status, html } = await detalhe(montar());

    assert.equal(status, 500);
    assert.ok(!html.includes("Ana"));
  });
}

// --- Detalhe: erros e estrutura ------------------------------------------------------------------

// A rota do Django (`apps/legislature/urls.py`) só casa `[1-9][0-9]{0,8}`: sem zero à esquerda, sem
// `0` e só dígitos ASCII. O front recusa o mesmo, sem chamar a API. "07001" é o código da fixture com
// um zero na frente; "0042" não tem relação com ela. "٧٠٠١" (7001 em dígitos árabe-índicos) é guarda
// de regressão: passa também com o código antigo (o `\d` do JS já era só ASCII).
for (const invalido of ["abc", "0x1", "1234567890", "70-01", "-1", "07001", "0042", "0", "00", "٧٠٠١"]) {
  test(`código malformado dá 404 sem chamar a API: ${invalido}`, async () => {
    const controle = await detalhe();
    assert.equal(controle.status, 200, "controle: a página precisa existir");
    const antes = api.chamadas.length;

    const { status } = await abrir(`/senado/votacoes/${invalido}/`, { status: 200, corpo: aberta() });

    assert.equal(status, 404);
    assert.equal(api.chamadas.length, antes, "chamou a API com um código inválido");
  });
}

// Nenhum código que a rota aceita pode ser recusado: o menor, o de 9 dígitos e um com zero no meio.
for (const canonico of ["1", "5895", "100200", "999999999"]) {
  test(`código canônico segue para a API: ${canonico}`, async () => {
    api.chamadas.length = 0;

    const { status } = await detalhe(aberta(), canonico);

    assert.equal(status, 200);
    assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}${canonico}/`]);
  });
}

test("código válido: a API recebe exatamente GET /internal/v1/senado/votacoes/<codigo>/", async () => {
  api.chamadas.length = 0;

  await detalhe();

  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}7001/`]);
});

test("API responde 404: página 404 em português", async () => {
  const controle = await detalhe();
  assert.equal(controle.status, 200, "controle: sem a rota, o 404 viria do Next e não da API");
  api.chamadas.length = 0;

  const { status, html } = await abrir("/senado/votacoes/7001/", {
    status: 404,
    corpo: { erro: "não encontrado" },
  });

  assert.equal(status, 404);
  assert.match(html, /não encontrad/i);
  assert.deepEqual(api.chamadas, [`GET ${CAMINHO_DA_LISTA}7001/`], "a API não foi chamada");
});

test("API responde 500: erro genérico, sem o endereço da API", async () => {
  const { status, html } = await abrir("/senado/votacoes/7001/", { status: 500, corpo: { erro: "boom" } });

  assert.equal(status, 500);
  assert.ok(!html.includes(new URL(api.url).host));
});

test("estrutura: um h1, título com o descritor e noindex", async () => {
  for (const { status, html } of [await listaOk(), await detalhe()]) {
    assert.equal(status, 200, "controle: a 404 do Next também tem h1, título e noindex");
    assert.equal((html.match(/<h1[ >]/g) ?? []).length, 1);
    assert.match(html, /<title>[^<]*transparência e inteligência cívica[^<]*<\/title>/);
    assert.match(html, /<meta name="robots" content="noindex/);
  }
});

// --- Link para o perfil do senador (`tem_perfil`) ------------------------------------------------

test("nome vira link para o senador só quando a API diz que há perfil", async () => {
  const { status, html } = await detalhe(
    aberta({
      votos: [
        votante(1, "Ana", "Sim", { tem_perfil: true }),
        votante(2, "Bruno", "Sim", { tem_perfil: false }),
      ],
    }),
  );

  assert.equal(status, 200);
  assert.ok(html.includes('href="/senado/senadores/1/"'));
  assert.ok(!html.includes('href="/senado/senadores/2/"'));
  assert.ok(html.includes("Bruno"), "controle: o nome sem perfil continua na tabela");
});

// O link para o perfil só existe com `tem_perfil`; a rota do perfil só casa `[1-9][0-9]{0,8}`.
// Sem perfil, um id fora da rota (o `PositiveIntegerField` admite) continua aparecendo, sem link.
for (const id_senado of [0, 1000000000, 2147483647]) {
  test(`detalhe: voto sem perfil com id de senador fora da rota é aceito, sem link: ${id_senado}`, async () => {
    const { status, html } = await detalhe(
      aberta({ votos: [votante(id_senado, "Bruno", "Sim")] }),
    );

    assert.equal(status, 200);
    assert.ok(html.includes("Bruno"));
    assert.ok(!html.includes(`href="/senado/senadores/${id_senado}/"`));
  });

  test(`detalhe: tem_perfil verdadeiro com id de senador fora da rota é recusado: ${id_senado}`, async () => {
    const controle = await detalhe();
    assert.equal(controle.status, 200, "controle: a página válida precisa existir");

    const { status, html } = await detalhe(
      aberta({ votos: [votante(id_senado, "Bruno", "Sim", { tem_perfil: true })] }),
    );

    assert.equal(status, 500);
    assert.ok(!html.includes("Bruno"));
  });
}

test("detalhe: perfil com o maior id da rota (999999999) vira link", async () => {
  const { status, html } = await detalhe(
    aberta({ votos: [votante(999999999, "Bruno", "Sim", { tem_perfil: true })] }),
  );

  assert.equal(status, 200);
  assert.ok(html.includes('href="/senado/senadores/999999999/"'));
});

test("votação secreta também liga o nome ao perfil, sem mostrar coluna Voto", async () => {
  const { status, html } = await detalhe(
    secreta({
      participacao: [
        votante(1, "Ana", "Votou", { tem_perfil: true }),
        votante(2, "Bruno", "Votou"),
      ],
    }),
  );

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(html.includes('href="/senado/senadores/1/"'));
  assert.ok(!html.includes('href="/senado/senadores/2/"'));
  assert.ok(!html.includes(">Voto<"));
});

test("resposta sem `tem_perfil` num item é recusada inteira", async () => {
  const controle = await detalhe();
  assert.equal(controle.status, 200, "controle: com o campo a página existe");

  const sem = votante(1, "Ana", "Sim");
  delete sem.tem_perfil;
  const { status, html } = await detalhe(aberta({ votos: [sem] }));

  assert.equal(status, 500);
  assert.ok(!html.includes("Ana"));
});

test("`tem_perfil` que não é booleano é recusado (string não vira link)", async () => {
  const controle = await detalhe();
  assert.equal(controle.status, 200, "controle: com booleano a página existe");

  const { status } = await detalhe(
    aberta({ votos: [votante(1, "Ana", "Sim", { tem_perfil: "false" })] }),
  );

  assert.equal(status, 500);
});

// --- Link para o processo (`tem_processo`) -------------------------------------------------------

const ERRO_DO_FORMATO = "a API devolveu uma votação fora do formato esperado";

// Troca campos de `votacao` (o `aberta`/`secreta` só aceitam extras no topo do corpo). Valor
// `undefined` tira a chave, como se a API não a mandasse.
function comNaVotacao(corpo, extra) {
  const votacaoNova = { ...corpo.votacao, ...extra };
  for (const [chave, valor] of Object.entries(extra)) {
    if (valor === undefined) delete votacaoNova[chave];
  }
  return { ...corpo, votacao: votacaoNova };
}

// A causa do 500: a mensagem do `ErroDaApi` (`lib/api.js`) vai ao log do Next, que os helpers
// expõem em `front.saida()`. Sem isto, qualquer erro da página passaria por "recusa do formato".
// Só olha o que saiu depois de `desde`.
async function saidaComAMensagem(desde) {
  for (let tentativa = 0; tentativa < 40; tentativa++) {
    const nova = front.saida().slice(desde);
    if (nova.includes(ERRO_DO_FORMATO)) return nova;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  return front.saida().slice(desde);
}

// `codigo_materia` (200) e `codigo` (7001) são diferentes de `id_processo` (4321) de propósito: o
// link só pode sair do `id_processo`.
const comProcesso = (montar) => comNaVotacao(montar(), { id_processo: 4321, tem_processo: true });

test("votação com `tem_processo` verdadeiro liga ao processo pelo `id_processo`", async () => {
  const { status, html } = await detalhe(comProcesso(aberta));

  assert.equal(status, 200);
  assert.ok(html.includes("<dt>Processo</dt>"));
  assert.ok(html.includes('<a href="/senado/processos/4321/">Ver o processo no polis</a>'));
});

// A rota do processo só casa `[1-9][0-9]{0,8}`: fora disso o link daria 404. A página continua.
for (const id of [0, -1, 1000000000]) {
  test(`\`id_processo\` fora da rota não vira link, e a votação continua na tela: ${id}`, async () => {
    const { status, html } = await detalhe(
      comNaVotacao(aberta(), { id_processo: id, tem_processo: true }),
    );

    assert.equal(status, 200);
    assert.ok(html.includes("Ana"), "controle: a votação aparece");
    assert.ok(!html.includes("Ver o processo no polis"));
    assert.ok(!html.includes("<dt>Processo</dt>"));
  });
}

for (const id of [1, 999999999]) {
  test(`\`id_processo\` no limite da rota vira link: ${id}`, async () => {
    const { html } = await detalhe(comNaVotacao(aberta(), { id_processo: id, tem_processo: true }));

    assert.ok(html.includes(`<a href="/senado/processos/${id}/">Ver o processo no polis</a>`));
  });
}

test("o link do processo usa `id_processo`, não `codigo_materia` nem o código da votação", async () => {
  const { status, html } = await detalhe(comProcesso(aberta));

  assert.equal(status, 200, "controle: a página precisa existir");
  assert.ok(html.includes('href="/senado/processos/4321/"'), "controle: o link existe");
  assert.ok(!html.includes('href="/senado/processos/200/"'), "usou codigo_materia");
  assert.ok(!html.includes('href="/senado/processos/7001/"'), "usou o código da votação");
});

for (const [forma, montar] of [
  ["aberta", aberta],
  ["secreta", secreta],
]) {
  test(`votação ${forma} com processo conhecido mostra o link`, async () => {
    const { status, html } = await detalhe(comProcesso(montar));

    assert.equal(status, 200);
    assert.ok(html.includes('<a href="/senado/processos/4321/">Ver o processo no polis</a>'));
  });

  test(`votação ${forma} com \`tem_processo\` falso não mostra link nem rótulo`, async () => {
    const { status, html } = await detalhe(
      comNaVotacao(montar(), { id_processo: 4321, tem_processo: false }),
    );

    assert.equal(status, 200);
    // Menos o link do menu (`/senado/processos/`, que o layout tem e que não é um link por
    // processo): qualquer `/senado/processos/<código>/` é recusado.
    assert.ok(!/href="\/senado\/processos\/[0-9]/.test(html), "há link para o processo");
    assert.ok(!html.includes("Processo</dt>"), "sobrou o rótulo sem link");
    assert.ok(html.includes("<dt>Resultado</dt>"), "controle: o resto da lista de dados continua");
  });
}

// Data que o formato aceita mas que não existe no calendário (mês 13, 30 de fevereiro, 29 de
// fevereiro de ano comum): recusada inteira, como qualquer campo fora do formato. A API só emite o
// `isoformat()` de um `DateField`, então é defesa em profundidade; a regra é a do processo do Senado
// (`dataValida`, Sessão 142). O controle usa um 29 de fevereiro de ano bissexto, que existe.
const DATAS_FORA_DO_CALENDARIO = ["2026-13-45", "2026-02-30", "2025-02-29"];

test("lista do Senado: data que existe no calendário (29/02 de ano bissexto) aparece formatada", async () => {
  const { status, html } = await listaOk(lista({ votacoes: [item({ data: "2028-02-29" })] }));

  assert.equal(status, 200);
  assert.ok(html.includes("29/02/2028"));
});

test("detalhe do Senado: data que existe no calendário (29/02 de ano bissexto) aparece formatada", async () => {
  const { status, html } = await detalhe(comNaVotacao(aberta(), { data: "2028-02-29" }));

  assert.equal(status, 200);
  assert.ok(html.includes("29/02/2028"));
});

for (const data of DATAS_FORA_DO_CALENDARIO) {
  test(`lista do Senado: data fora do calendário (${data}) é recusada inteira`, async () => {
    const controle = await listaOk();
    assert.equal(controle.status, 200, "controle: com a data certa a página existe");

    const { status, html } = await listaOk(lista({ votacoes: [item({ data })] }));

    assert.equal(status, 500);
    assert.ok(!html.includes("PL 1/2026"));
  });

  test(`detalhe do Senado: data fora do calendário (${data}) é recusada inteira`, async () => {
    const controle = await detalhe();
    assert.equal(controle.status, 200, "controle: com a data certa a página existe");

    const { status, html } = await detalhe(comNaVotacao(aberta(), { data }));

    assert.equal(status, 500);
    assert.ok(!html.includes("Ana"));
  });
}

// O link depende de `tem_processo`, e o `id_processo` tem de ser um inteiro mesmo quando não vira
// link: uma resposta que perca qualquer um dos dois é recusada inteira.
const foraDoFormato = {
  "sem `tem_processo`": () => comNaVotacao(aberta(), { tem_processo: undefined }),
  "`tem_processo` como string (não vira link)": () =>
    comNaVotacao(aberta(), { id_processo: 4321, tem_processo: "true" }),
  "`tem_processo` como número": () =>
    comNaVotacao(aberta(), { id_processo: 4321, tem_processo: 1 }),
  "`tem_processo` nulo": () => comNaVotacao(aberta(), { id_processo: 4321, tem_processo: null }),
  "sem `id_processo`, com `tem_processo` verdadeiro": () =>
    comNaVotacao(aberta(), { id_processo: undefined, tem_processo: true }),
  "sem `id_processo`, com `tem_processo` falso": () =>
    comNaVotacao(aberta(), { id_processo: undefined, tem_processo: false }),
  "`id_processo` como string": () =>
    comNaVotacao(aberta(), { id_processo: "4321", tem_processo: true }),
  "`id_processo` nulo": () => comNaVotacao(aberta(), { id_processo: null, tem_processo: false }),
  "`id_processo` fracionário": () =>
    comNaVotacao(aberta(), { id_processo: 4321.5, tem_processo: true }),
  "secreta sem `tem_processo`": () => comNaVotacao(secreta(), { tem_processo: undefined }),
};

for (const [nome, montar] of Object.entries(foraDoFormato)) {
  test(`resposta fora do formato do processo é recusada inteira: ${nome}`, async () => {
    const controle = await detalhe();
    assert.equal(controle.status, 200, "controle: com o formato certo a página existe");
    const desde = front.saida().length;

    const { status, html } = await detalhe(montar());

    assert.equal(status, 500);
    assert.ok(!html.includes("Ana"));
    assert.ok(
      !/href="\/senado\/processos\/[0-9]/.test(html),
      "virou link mesmo fora do formato",
    );
    assert.ok(
      (await saidaComAMensagem(desde)).includes(ERRO_DO_FORMATO),
      "o 500 não veio da recusa do formato (a mensagem do ErroDaApi não está no log do Next)",
    );
  });
}
