import {
  buscarProcessosDoSenado,
  prepararFiltrosDeProcessos,
  prepararPagina,
} from "../../../lib/api.js";
import { dataBr } from "../../../lib/formatar.js";
import Atribuicao from "../../pessoas/[id]/Atribuicao.js";

// Sem cache: o que a fonte corrigir precisa aparecer na hora.
export const dynamic = "force-dynamic";

export const metadata = {
  title: "Processos do Senado | polis: transparência e inteligência cívica",
};

const CAMINHO = "/senado/processos/";

// Diz o que a NOSSA carga tem, não o que o Senado tem: `SenateProcess` só guarda o que uma votação
// coletada cita (ADR 0036 e 0041). A ordem é a da apresentação do processo, não a da votação.
const NOTA_DO_ESCOPO =
  "Só os processos citados em votações do Senado que este site coletou; não é a lista de todos os processos do Senado.";
const NOTA_DA_ORDEM = "Ordenados pela data de apresentação, não pela data da votação.";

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
        <label htmlFor="ano">Ano de apresentação</label>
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
      <button type="submit">Filtrar</button>
    </form>
  );
}

function Vazia({ valores, totalPaginas }) {
  if (totalPaginas === 0 && Object.keys(valores).length > 0) {
    return (
      <p role="status">
        {"Nenhum processo com estes filtros. "}
        <a href={CAMINHO}>Limpar filtros</a>
      </p>
    );
  }
  if (totalPaginas === 0) return <p role="status">Nenhum processo coletado ainda.</p>;
  return (
    <p role="status">
      {"Nenhum processo nesta página. "}
      <a href={endereco(valores)}>Voltar para a primeira página</a>
    </p>
  );
}

export default async function ProcessosDoSenado({ searchParams }) {
  const parametros = await searchParams;
  const { valores, digitados, invalido } = prepararFiltrosDeProcessos(parametros);

  let corpo = null;
  if (!invalido || invalido) {
    corpo = await buscarProcessosDoSenado(valores, prepararPagina(parametros?.pagina));
  }

  return (
    <>
      <h1>Processos do Senado</h1>
      <p className="nota">{NOTA_DO_ESCOPO}</p>
      <p className="nota">{NOTA_DA_ORDEM}</p>
      <Filtros digitados={digitados} />
      {invalido && (
        <p role="alert">
          {
            "Filtro inválido: o tipo é a sigla (começa por letra; letras, dígitos, ponto e hífen, até 10, como PEC, PL, REQ ou R.S) e o ano de apresentação tem 4 dígitos, de 0001 a 9999. "
          }
          <a href={CAMINHO}>Limpar filtros</a>
        </p>
      )}
      {corpo &&
        (corpo.processos.length === 0 ? (
          <Vazia valores={valores} totalPaginas={corpo.total_paginas} />
        ) : (
          <ol className="resultados">
            {corpo.processos.map((processo) => (
              <li key={processo.codigo}>
                <a href={`${CAMINHO}${processo.codigo}/`}>{processo.identificacao}</a>{" "}
                <span className="nota">
                  {`${processo.tipo} · apresentado em ${dataBr(processo.data_de_apresentacao)}`}
                </span>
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
