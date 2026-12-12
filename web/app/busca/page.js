import {
  ErroDaApi,
  UFS,
  buscarPessoas,
  MAXIMO_DO_ATALHO,
  buscarProposicoes,
  pareceIdentificacao,
  prepararConsulta,
  prepararPartido,
  prepararUf,
} from "../../lib/api.js";
import { dataBr } from "../../lib/formatar.js";
import Atribuicao from "../pessoas/[id]/Atribuicao.js";

// Sem cache: quem a fonte retirar (lápide, ADR 0005) precisa sumir na hora.
export const dynamic = "force-dynamic";

// Título fixo: não reflete o que o usuário digitou.
export const metadata = {
  title: "Buscar pessoas | polis: transparência e inteligência cívica",
};

function Detalhe({ resultado }) {
  const partes = [resultado.uf, resultado.partido].filter(Boolean);
  return <span className="detalhe">{[...partes, `ciclo ${resultado.ciclo}`].join(" · ")}</span>;
}

function Parecido({ resultado }) {
  return resultado.aproximado ? <span className="detalhe">nome parecido</span> : null;
}

function Resultados({ resultados, comFiltro }) {
  if (resultados.length === 0) {
    return comFiltro ? (
      <p role="status">
        Nenhuma pessoa encontrada com esses filtros. Tente tirar a UF ou o partido.
      </p>
    ) : (
      <p role="status">Nenhuma pessoa encontrada. Digite pelo menos 2 letras ou números.</p>
    );
  }
  const contagem = `${resultados.length} ${resultados.length === 1 ? "resultado" : "resultados"}`;
  return (
    <section aria-labelledby="resultados">
      <h2 id="resultados">{contagem}</h2>
      {resultados.some((resultado) => resultado.aproximado) && (
        <p className="nota">
          Quando há poucos resultados exatos, a lista inclui nomes parecidos com o digitado.
        </p>
      )}
      <ol className="resultados">
        {resultados.map((resultado) => (
          <li key={resultado.id}>
            <a href={`/pessoas/${resultado.id}/`}>{resultado.nome}</a>
            <Detalhe resultado={resultado} />
            <Parecido resultado={resultado} />
          </li>
        ))}
      </ol>
    </section>
  );
}

const FALHOU = Symbol("atalho falhou");

function falhaDoAtalho(erro) {
  if (erro instanceof ErroDaApi) return FALHOU;
  throw erro;
}

// Atalho por identificação (ADR 0042): proposições da Câmara e processos do Senado. Vem antes das
// pessoas, porque quem digita "PL 100/2024" procura a proposição.
function Identificacao({ atalho, haPessoas }) {
  if (atalho === FALHOU) {
    return haPessoas ? (
      <p className="nota">
        O atalho por identificação não respondeu agora; as pessoas abaixo vêm da busca por nome.
      </p>
    ) : (
      <p className="nota">O atalho por identificação não respondeu agora. Tente de novo em instantes.</p>
    );
  }
  const { proposicoes, processos } = atalho;
  // Nome com número ("Maria 2") tem a forma e não acha nada: a seção vazia só empurraria as
  // pessoas para baixo. Sem pessoas, ela fica, com a mensagem e as formas aceitas.
  if (proposicoes.length === 0 && processos.length === 0 && haPessoas) return null;
  return (
    <section aria-labelledby="identificacao">
      <h2 id="identificacao">Proposições e processos</h2>
      {proposicoes.length === 0 && processos.length === 0 && (
        <p role="status">Nada encontrado nos dados coletados para essa identificação.</p>
      )}
      {proposicoes.length > 0 && (
        <>
          <h3>Câmara dos Deputados</h3>
          <ol className="resultados">
            {proposicoes.map((proposicao) => (
              <li key={proposicao.id_camara}>
                <a href={`/camara/proposicoes/${proposicao.id_camara}/`}>{proposicao.titulo}</a>
              </li>
            ))}
          </ol>
          {atalho.proposicoes_truncado && (
            <p className="nota">
              {`Mostrando só as ${MAXIMO_DO_ATALHO} primeiras proposições da Câmara; há mais com essa identificação.`}
            </p>
          )}
        </>
      )}
      {processos.length > 0 && (
        <>
          <h3>Senado Federal</h3>
          <ol className="resultados">
            {processos.map((processo) => (
              <li key={processo.codigo}>
                <a href={`/senado/processos/${processo.codigo}/`}>{processo.identificacao}</a>{" "}
                <span className="detalhe">
                  {`${processo.tipo} · apresentado em ${processo.data_de_apresentacao ?? dataBr(processo.data_de_apresentacao)}`}
                </span>
              </li>
            ))}
          </ol>
          {atalho.processos_truncado && (
            <p className="nota">
              {`Mostrando só os ${MAXIMO_DO_ATALHO} primeiros processos do Senado; há mais com essa identificação.`}
            </p>
          )}
        </>
      )}
      <p className="nota">
        Formas aceitas: PL 1234/2024 ou PL 1234 (todos os anos). No Senado, o ano é o do texto da
        identificação.
      </p>
      {atalho.atribuicao_das_proposicoes && (
        <Atribuicao
          atribuicao={atalho.atribuicao_das_proposicoes}
          titulo="Origem dos dados: proposições da Câmara"
        />
      )}
      {atalho.atribuicao_dos_processos && (
        <Atribuicao
          atribuicao={atalho.atribuicao_dos_processos}
          titulo="Origem dos dados: processos do Senado"
        />
      )}
    </section>
  );
}

export default async function Busca({ searchParams }) {
  const { q, uf: ufBruta, partido: partidoBruto } = await searchParams;
  const consulta = prepararConsulta(q);
  const uf = prepararUf(ufBruta);
  const partido = prepararPartido(partidoBruto);
  const comFiltro = Boolean(uf || partido);
  // As duas chamadas não dependem uma da outra; o atalho só roda quando a consulta parece uma
  // identificação, e UF e partido não o alcançam (só refinam o nome).
  const [resultados, atalho] = consulta
    ? await Promise.all([
        buscarPessoas(consulta, { uf, partido }),
        // Falha da API no atalho não derruba a busca de pessoas (decisão do dono, ADR 0042). Só
        // `ErroDaApi`: um erro de programação continua subindo, para o 500 e o log do servidor.
        pareceIdentificacao(consulta) ? buscarProposicoes(consulta).catch(falhaDoAtalho) : null,
      ])
    : [null, null];

  return (
    <>
      <h1>Buscar pessoas</h1>
      <form action="/busca/" method="get" role="search" className="busca">
        <div className="campo campo-nome">
          <label htmlFor="q">Nome de urna</label>
          <input id="q" name="q" type="search" maxLength={100} defaultValue={consulta} />
        </div>
        <div className="campo">
          <label htmlFor="uf">UF</label>
          <select id="uf" name="uf" defaultValue={uf}>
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
            defaultValue={partido}
            aria-describedby="dica-partido"
          />
          <span id="dica-partido" className="dica">
            Ex.: PT, PL
          </span>
        </div>
        <button type="submit">Buscar</button>
      </form>
      {!consulta && comFiltro && (
        <p role="status">Digite um nome para buscar. UF e partido só refinam a busca.</p>
      )}
      {atalho && <Identificacao atalho={atalho} haPessoas={resultados.length > 0} />}
      {resultados && <Resultados resultados={resultados} comFiltro={comFiltro} />}
    </>
  );
}
