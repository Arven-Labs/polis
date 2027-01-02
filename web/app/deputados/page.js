import {
  UFS,
  buscarDeputados,
  prepararFiltrosDeDeputados,
  prepararPagina,
} from "../../lib/api.js";
import Atribuicao from "../pessoas/[id]/Atribuicao.js";

// Sem cache: quem sair da lista de exercício (`in_office`, ADR 0027) precisa sumir na hora.
export const dynamic = "force-dynamic";

export const metadata = {
  title: "Deputados em exercício | polis: transparência e inteligência cívica",
};

const CAMINHO = "/deputados/";

// `em_exercicio` só quer dizer "consta na lista da Câmara" (ADR 0044): quem saiu pode estar de
// licença, e a tela não diz por quê.
const NOTA_DO_ESCOPO =
  "Só quem consta na lista de deputados em exercício da Câmara que este site coletou. Quem saiu dessa lista não aparece aqui.";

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
        <label htmlFor="uf">UF</label>
        <select id="uf" name="uf" defaultValue={digitados.uf}>
          <option value="">Todas as UFs</option>
          {UFS.map((sigla) => (
            <option key={sigla} value={sigla}>
              {sigla}
            </option>
          ))}
        </select>
      </div>
      <div className="campo">
        <label htmlFor="partido">Partido (sigla)</label>
        <input
          id="partido"
          name="partido"
          type="text"
          maxLength={20}
          defaultValue={digitados.partido}
          aria-describedby="dica-partido"
        />
        <span id="dica-partido" className="dica">
          Ex.: PT, UNIÃO (o acento conta)
        </span>
      </div>
      <button type="submit">Filtrar</button>
    </form>
  );
}

function Vazia({ valores, totalPaginas }) {
  if (totalPaginas === 0 && Object.keys(valores).length > 0) {
    return (
      <p role="status">
        {"Nenhum deputado com estes filtros. "}
        <a href={CAMINHO}>Limpar filtros</a>
      </p>
    );
  }
  if (totalPaginas === 0) return <p role="status">Nenhum deputado coletado ainda.</p>;
  return (
    <p role="status">
      {"Nenhum deputado nesta página. "}
      <a href={endereco(valores)}>Voltar para a primeira página</a>
    </p>
  );
}

export default async function Deputados({ searchParams }) {
  const parametros = await searchParams;
  const { valores, digitados, invalido } = prepararFiltrosDeDeputados(parametros);

  let corpo = null;
  if (!invalido) {
    corpo = await buscarDeputados(valores, prepararPagina(parametros?.pagina));
  }

  return (
    <>
      <h1>Deputados em exercício</h1>
      <p className="nota">{NOTA_DO_ESCOPO}</p>
      <Filtros digitados={digitados} />
      {invalido && (
        <p role="alert">
          {"Filtro inválido: a UF é uma das 27 siglas e o partido é a sigla, até 20 caracteres. "}
          <a href={CAMINHO}>Limpar filtros</a>
        </p>
      )}
      {corpo &&
        (corpo.deputados.length === 0 ? (
          <Vazia valores={valores} totalPaginas={corpo.total_paginas} />
        ) : (
          <ol className="resultados">
            {corpo.deputados.map((deputado) => (
              <li key={`${deputado.legislatura}-${deputado.id_camara}`}>
                <a href={`${CAMINHO}${deputado.legislatura}-${deputado.id_camara}/`}>
                  {deputado.nome}
                </a>
                <span className="detalhe">
                  {[deputado.uf, deputado.partido].filter(Boolean).join(" · ")}
                </span>
              </li>
            ))}
          </ol>
        ))}
      {corpo && (
        <Navegacao valores={valores} pagina={corpo.pagina} totalPaginas={corpo.total_paginas} />
      )}
      {corpo?.atribuicao && <Atribuicao atribuicao={corpo.atribuicao} nivel={2} />}
    </>
  );
}
