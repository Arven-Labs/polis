import {
  ErroDaApi,
  UFS,
  buscarParlamentares,
  buscarPessoas,
  MAXIMO_DE_PESSOAS,
  MAXIMO_DO_ATALHO,
  buscarProposicoes,
  pareceIdentificacao,
  prepararConsulta,
  prepararPartido,
  prepararUf,
} from "../../lib/api.js";
import { dataBr } from "../../lib/formatar.js";
import { partidoParaExibir } from "../../lib/siglas.js";
import Atribuicao from "../pessoas/[id]/Atribuicao.js";

// Sem cache: quem a fonte retirar (lápide, ADR 0005) precisa sumir na hora.
export const dynamic = "force-dynamic";

// Título fixo: não reflete o que o usuário digitou.
export const metadata = {
  title: "Buscar | polis: transparência e inteligência cívica",
};

function Detalhe({ resultado }) {
  const partes = [resultado.uf, resultado.partido].filter(Boolean);
  return <span className="detalhe">{[...partes, `ciclo ${resultado.ciclo}`].join(" · ")}</span>;
}

function Parecido({ resultado }) {
  return resultado.aproximado ? <span className="detalhe">nome parecido</span> : null;
}

// Com a seção de parlamentares na tela, o que esta lista conta são candidaturas.
function Resultados({ resultados, comFiltro, haParlamentares }) {
  if (resultados.length === 0) {
    // `haParlamentares` nunca vem com filtro: com UF ou partido a seção não existe.
    if (haParlamentares) {
      return <p role="status">Nenhuma candidatura encontrada com esse nome.</p>;
    }
    // "Candidatura" e não "pessoa": pode haver um parlamentar em exercício que a seção escondida
    // por causa do filtro mostraria (ADR 0046).
    return comFiltro ? (
      <p role="status">
        Nenhuma candidatura encontrada com esses filtros. Tente tirar a UF ou o partido.
      </p>
    ) : (
      <p role="status">Nenhuma pessoa encontrada. Digite pelo menos 2 letras ou números.</p>
    );
  }
  const nome = haParlamentares ? "candidatura" : "resultado";
  // A API corta sem avisar: quando vem o máximo, o número pode não ser o total.
  const teto =
    resultados.length === MAXIMO_DE_PESSOAS
      ? ` (a lista mostra no máximo ${MAXIMO_DE_PESSOAS})`
      : "";
  const contagem = `${resultados.length} ${nome}${resultados.length === 1 ? "" : "s"}${teto}`;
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

const FALHOU = Symbol("a API falhou");

function falhaDaApi(erro) {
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
                  {`${processo.tipo} · apresentado em ${dataBr(processo.data_de_apresentacao)}`}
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

// Uma casa do Congresso: subtítulo e nomes com link para o perfil. Vazia, não aparece.
function Casa({ titulo, parlamentares }) {
  if (parlamentares.length === 0) return null;
  return (
    <>
      <h3>{titulo}</h3>
      <ol className="resultados">
        {parlamentares.map(({ href, nome, uf, partido }) => (
          <li key={href}>
            <a href={href}>{nome}</a>
            <span className="detalhe">{[uf, partido].filter(Boolean).join(" · ")}</span>
          </li>
        ))}
      </ol>
    </>
  );
}

// Parlamentares em exercício pelo nome (ADR 0046). Vêm antes das pessoas, sem corte. Quem chama só
// monta com achados ou com a falha.
function Parlamentares({ achados, haPessoas }) {
  if (achados === FALHOU) {
    return haPessoas ? (
      <p className="nota">
        A busca de parlamentares não respondeu agora; as pessoas abaixo vêm das candidaturas.
      </p>
    ) : (
      <p className="nota">A busca de parlamentares não respondeu agora. Tente de novo em instantes.</p>
    );
  }
  const deputados = achados.deputados.map((deputado) => ({
    href: `/deputados/${deputado.legislatura}-${deputado.id_camara}/`,
    nome: deputado.nome,
    uf: deputado.uf,
    partido: deputado.partido,
  }));
  const senadores = achados.senadores.map((senador) => ({
    href: `/senado/senadores/${senador.id_senado}/`,
    nome: senador.nome,
    uf: senador.uf,
    partido: partidoParaExibir(senador.partido),
  }));
  return (
    <section aria-labelledby="parlamentares">
      <h2 id="parlamentares">Parlamentares em exercício</h2>
      <Casa titulo="Câmara dos Deputados" parlamentares={deputados} />
      <Casa titulo="Senado Federal" parlamentares={senadores} />
      {achados.atribuicao_dos_deputados && (
        <Atribuicao
          atribuicao={achados.atribuicao_dos_deputados}
          titulo="Origem dos dados: deputados da Câmara"
        />
      )}
      {achados.atribuicao_dos_senadores && (
        <Atribuicao
          atribuicao={achados.atribuicao_dos_senadores}
          titulo="Origem dos dados: senadores"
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
  // As chamadas não dependem uma da outra. O atalho só roda quando a consulta parece uma
  // identificação, e UF e partido não o alcançam (só refinam o nome). A rota dos parlamentares não
  // filtra por UF nem partido, então com um deles a seção some e uma nota diz por quê (decisões do
  // dono, ADR 0046).
  const [resultados, atalho, achados] = consulta
    ? await Promise.all([
        buscarPessoas(consulta, { uf, partido }),
        // Falha da API no atalho ou nos parlamentares não derruba a busca de pessoas (decisão do
        // dono, ADR 0042 e 0046). Só `ErroDaApi`: um erro de programação continua subindo, para o
        // 500 e o log do servidor.
        pareceIdentificacao(consulta) ? buscarProposicoes(consulta).catch(falhaDaApi) : null,
        comFiltro ? null : buscarParlamentares(consulta).catch(falhaDaApi),
      ])
    : [null, null, null];
  // `FALHOU` é um valor verdadeiro: a falha não pode contar como seção na tela.
  const haParlamentares =
    achados !== null &&
    achados !== FALHOU &&
    (achados.deputados.length > 0 || achados.senadores.length > 0);

  return (
    <>
      <h1>Buscar</h1>
      <form action="/busca/" method="get" role="search" className="busca">
        <div className="campo campo-nome">
          <label htmlFor="q">Nome ou identificação (ex.: PL 1234/2024)</label>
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
      {consulta && comFiltro && resultados.length > 0 && (
        <p className="nota">Os parlamentares em exercício só aparecem na busca sem UF e partido.</p>
      )}
      {(haParlamentares || achados === FALHOU) && (
        <Parlamentares achados={achados} haPessoas={resultados.length > 0} />
      )}
      {resultados && (
        <Resultados
          resultados={resultados}
          comFiltro={comFiltro}
          haParlamentares={haParlamentares}
        />
      )}
    </>
  );
}
