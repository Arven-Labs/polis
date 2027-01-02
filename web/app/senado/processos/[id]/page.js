import { notFound } from "next/navigation";

import { buscarProcessoDoSenado, codigoDeVotacaoValido } from "../../../../lib/api.js";
import { dataBr, dataHoraBrasilia, linkSeguro } from "../../../../lib/formatar.js";
import { NOTA_DO_FUSO, notaDaSituacao, SEM_INFORME } from "../../../../lib/senado.js";
import { NOTA_DO_RESULTADO, resultadoParaExibir } from "../../../../lib/siglas.js";
import Ementa from "../../../camara/Ementa.js";
import Atribuicao from "../../../pessoas/[id]/Atribuicao.js";
import TabelaRolavel from "../../../TabelaRolavel.js";

// Sem cache: o que a fonte corrigir precisa aparecer na hora.
export const dynamic = "force-dynamic";

const DESCRITOR = "polis: transparência e inteligência cívica";

export async function generateMetadata({ params }) {
  const { id } = await params;
  const corpo = await buscarProcessoDoSenado(id);
  const titulo = corpo ? corpo.processo.identificacao : "Processo não encontrado";
  return { title: `${titulo} | ${DESCRITOR}` };
}

// Cada rótulo some quando o valor é nulo ou vazio: nada de "—" nem "null" na tela.
function Campo({ rotulo, children }) {
  if (children === null || children === undefined || children === "") return null;
  return (
    <div>
      <dt>{rotulo}</dt>
      <dd>{children}</dd>
    </div>
  );
}

// Na ordem que a API manda (ADR 0038, decisão 8). A hora vem como instante com o deslocamento e é
// mostrada em Brasília, sempre com a hora, inclusive 00:00: decisão do dono (2026-11-29), não
// verificado (1 de 220 informes de 2026 em 00:00, amostra agrupada, ADR 0037, decisão 12); a regra
// de "só a data" é da Câmara (P-23). Ente, colegiado e situação são texto livre da fonte: o React
// os escapa. Nulo vira célula vazia.
function Informes({ informes }) {
  return (
    <table className="tabela tabela-larga">
      <caption>Informes</caption>
      <thead>
        <tr>
          <th scope="col">Data e hora</th>
          <th scope="col">Ente</th>
          <th scope="col">Colegiado</th>
          <th scope="col">Situação iniciada (sigla)</th>
        </tr>
      </thead>
      <tbody>
        {informes.map((item) => (
          <tr key={item.codigo}>
            <td>{dataHoraBrasilia(item.data_hora)}</td>
            <td>{item.ente}</td>
            <td>{item.colegiado}</td>
            <td>{item.situacao}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// Na ordem que a API manda (mais recente primeiro, ADR 0038). O resultado sai curto, como na lista
// de votações; "Aprovada" e "Rejeitada" são leitura do placar (a fonte manda só a letra), então a
// nota sai uma vez sob a tabela, só quando há linha lida assim (decisão do dono, 2026-12-01). A
// identificação é texto da fonte: o React a escapa. A rota da votação só aceita 1 a 9 dígitos e a
// coleta aceita códigos até int32: fora da faixa a identificação sai sem link (o link daria 404).
// O código fica em coluna própria: distingue duas votações da mesma matéria no mesmo dia e é o
// único lugar onde ele aparece quando a identificação sai sem link.
function Votacoes({ votacoes }) {
  const temResultadoLido = votacoes.some((item) => resultadoParaExibir(item.resultado).inferido);
  return (
    <>
      <TabelaRolavel legenda="Votações">
        <thead>
          <tr>
            <th scope="col">Data</th>
            <th scope="col">Votação</th>
            <th scope="col">Código</th>
            <th scope="col">Resultado</th>
            <th scope="col">Secreta</th>
          </tr>
        </thead>
        <tbody>
          {votacoes.map((item) => (
            <tr key={item.codigo}>
              <td>{dataBr(item.data)}</td>
              <td>
                {codigoDeVotacaoValido(String(item.codigo)) ? (
                  <a href={`/senado/votacoes/${item.codigo}/`}>{item.identificacao}</a>
                ) : (
                  item.identificacao
                )}
              </td>
              <td>{item.codigo}</td>
              <td>{resultadoParaExibir(item.resultado).curto}</td>
              <td>{item.secreta ? "Sim" : ""}</td>
            </tr>
          ))}
        </tbody>
      </TabelaRolavel>
      {temResultadoLido && <p className="nota">{NOTA_DO_RESULTADO}</p>}
    </>
  );
}

export default async function ProcessoDoSenado({ params }) {
  const { id } = await params;
  const corpo = await buscarProcessoDoSenado(id);
  if (!corpo) notFound();

  const {
    processo,
    informes,
    votacoes,
    atribuicao_do_processo: atribuicaoDoProcesso,
    atribuicao_dos_informes: atribuicaoDosInformes,
    atribuicao_das_votacoes: atribuicaoDasVotacoes,
  } = corpo;
  // O host (`legis.senado.gov.br`, só `https`) é validado na API (ADR 0038, decisão 3) e a página
  // confia nisso: aqui o endereço só passa por `linkSeguro`, que recusa o que não é http(s).
  const documento = processo.endereco_do_documento
    ? linkSeguro(processo.endereco_do_documento)
    : null;
  const notaDaSituacaoDosInformes = notaDaSituacao(informes);
  // A nota de fuso vale para toda hora da página: a dos informes e a "Última atualização na fonte",
  // que também é hora da fonte sem fuso declarado (ADR 0036, decisão 5).
  const temHora = informes.length > 0 || processo.ultima_atualizacao_na_fonte !== null;

  return (
    <>
      <h1>{processo.identificacao}</h1>
      <dl>
        <Campo rotulo="Tipo">{processo.tipo}</Campo>
        <Campo rotulo="Apresentação">{dataBr(processo.data_de_apresentacao)}</Campo>
        <Campo rotulo="Situação">{processo.situacao}</Campo>
        <Campo rotulo="Data da situação">{dataBr(processo.data_da_situacao)}</Campo>
        <Campo rotulo="Última atualização na fonte">
          {processo.ultima_atualizacao_na_fonte
            ? dataHoraBrasilia(processo.ultima_atualizacao_na_fonte)
            : null}
        </Campo>
        <Campo rotulo="Documento">
          {documento && (
            <a href={documento} rel="noopener noreferrer">
              Documento no site do Senado
            </a>
          )}
        </Campo>
      </dl>
      {processo.ementa && <Ementa texto={processo.ementa} />}
      {temHora && <p className="nota">{NOTA_DO_FUSO}</p>}
      {informes.length > 0 ? (
        <>
          {notaDaSituacaoDosInformes && <p className="nota">{notaDaSituacaoDosInformes}</p>}
          <Informes informes={informes} />
        </>
      ) : (
        <p className="aviso">{SEM_INFORME}</p>
      )}
      {votacoes.length > 0 && <Votacoes votacoes={votacoes} />}
      <Atribuicao
        atribuicao={atribuicaoDoProcesso}
        titulo="Origem dos dados: processo"
        nivel={2}
      />
      {atribuicaoDosInformes && (
        <Atribuicao
          atribuicao={atribuicaoDosInformes}
          titulo="Origem dos dados: informes"
          nivel={2}
        />
      )}
      {atribuicaoDasVotacoes && (
        <Atribuicao
          atribuicao={atribuicaoDasVotacoes}
          titulo="Origem dos dados: votações"
          nivel={2}
        />
      )}
    </>
  );
}
