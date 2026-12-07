import {
  buscarProposicoesDaCamara,
  prepararFiltrosDeProposicoes,
  prepararPagina,
} from "../../../lib/api.js";
import Atribuicao from "../../pessoas/[id]/Atribuicao.js";

// Sem cache: o que a fonte corrigir precisa aparecer na hora.
export const dynamic = "force-dynamic";

export const metadata = {
  title: "Proposições da Câmara | polis: transparência e inteligência cívica",
};

const CAMINHO = "/camara/proposicoes/";

// Diz o que a NOSSA carga tem, não o que a Câmara tem: `CamaraProposition` só guarda o que uma
// votação coletada cita (ADR 0040).
const NOTA_DO_ESCOPO =
  "Só as proposições citadas em votações da Câmara que este site coletou; não é a lista de todas as proposições da Câmara.";
// A ordem é a da proposição (ano e número), não a da votação; e as tramitações coletadas são só as
// de 2026 (ADR 0034: 9.869 das 26.754 proposições têm alguma), então muitos links abrem sem elas.
const NOTA_DA_ORDEM =
  "Ordenadas pelo ano e pelo número da proposição, não pela data da votação. Só as tramitações de 2026 foram coletadas; muitas proposições abrem sem tramitação.";

// O endereço da lista com os filtros e, se houver, a página; sem `pagina`, o da primeira.
function endereco(valores, pagina) {
  const consulta = new URLSearchParams(valores);
  if (pagina !== undefined) consulta.set("pagina", String(pagina));
  const texto = consulta.toString();
  return texto ? `${CAMINHO}?${texto}` : CAMINHO;
}

function Navegacao({ valores, pagina, totalPaginas }) {
  const temAnterior = pagina > 1 && pagina <= totalPaginas;
  const temProxima = pagina < totalPaginas;
  if (!temAnterior && !temProxima) return null;
  return (
    <nav aria-label="Páginas" className="paginas">
      {temAnterior && <a href={endereco(valores, pagina - 1)}>Anterior</a>}
      <span>{`Página ${pagina} de ${totalPaginas}`}</span>
      {temProxima && <a href={endereco(valores, pagina + 1)}>Próxima</a>}
    </nav>
  );
}

function Filtros({ digitados }) {
  return (
    <form action={CAMINHO} method="get" role="search" className="busca">
      <div className="campo">
        <label htmlFor="tipo">Tipo (sigla)</label>
        <input id="tipo" name="tipo" type="text" maxLength={10} defaultValue={digitados.tipo} />
      </div>
      <div className="campo">
        <label htmlFor="ano">Ano</label>
        <input
          id="ano"
          name="ano"
          type="text"
          inputMode="numeric"
          autoComplete="off"
          maxLength={4}
          defaultValue={digitados.ano}
        />
      </div>
      <div className="campo">
        <label htmlFor="numero">Número</label>
        <input
          id="numero"
          name="numero"
          type="text"
          inputMode="numeric"
          autoComplete="off"
          maxLength={9}
          defaultValue={digitados.numero}
        />
      </div>
      <button type="submit">Filtrar</button>
    </form>
  );
}

function Vazia({ valores, totalPaginas }) {
  if (totalPaginas === 0 && Object.keys(valores).length > 0) {
    return (
      <p role="status">
        {"Nenhuma proposição com estes filtros. "}
        <a href={CAMINHO}>Limpar filtros</a>
      </p>
    );
  }
  if (totalPaginas === 0) return <p role="status">Nenhuma proposição coletada ainda.</p>;
  return (
    <p role="status">
      {"Nenhuma proposição nesta página. "}
      <a href={endereco(valores)}>Voltar para a primeira página</a>
    </p>
  );
}

export default async function ProposicoesDaCamara({ searchParams }) {
  const parametros = await searchParams;
  const { valores, digitados, invalido } = prepararFiltrosDeProposicoes(parametros);

  let corpo = null;
  if (!invalido || valores) {
    corpo = await buscarProposicoesDaCamara(valores, prepararPagina(parametros?.pagina));
  }

  return (
    <>
      <h1>Proposições da Câmara</h1>
      <p className="nota">{NOTA_DO_ESCOPO}</p>
      <p className="nota">{NOTA_DA_ORDEM}</p>
      <Filtros digitados={digitados} />
      {invalido && (
        <p role="alert">
          {
            "Filtro inválido: o tipo é a sigla (começa por letra; letras, dígitos e hífen, até 10), o ano tem 4 dígitos e o número é inteiro, sem zero à esquerda. "
          }
          <a href={CAMINHO}>Limpar filtros</a>
        </p>
      )}
      {corpo &&
        (corpo.proposicoes.length === 0 ? (
          <Vazia valores={valores} totalPaginas={corpo.total_paginas} />
        ) : (
          <ol className="resultados">
            {corpo.proposicoes.map((proposicao) => (
              <li key={proposicao.id_camara}>
                <a href={`${CAMINHO}${proposicao.id_camara}/`}>{proposicao.titulo}</a>
              </li>
            ))}
          </ol>
        ))}
      {corpo && (
        <Navegacao valores={valores} pagina={corpo.pagina} totalPaginas={corpo.total_paginas} />
      )}
      {corpo?.atribuicao && <Atribuicao atribuicao={corpo.atribuicao} />}
    </>
  );
}
