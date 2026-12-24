import { notFound } from "next/navigation";

import { buscarParlamentaresDaPessoa, buscarPerfil } from "../../../lib/api.js";
import { dataBr, diaBrasilia, numeroBr } from "../../../lib/formatar.js";
import Atribuicao from "./Atribuicao.js";

// Sem cache: quem a fonte retirar (lápide, ADR 0005) precisa sumir na hora.
export const dynamic = "force-dynamic";

const DESCRITOR = "polis: transparência e inteligência cívica";

export async function generateMetadata({ params }) {
  const { id } = await params;
  const perfil = await buscarPerfil(id);
  const titulo = perfil ? perfil.pessoa.nome : "Pessoa não encontrada";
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

function Candidatura({ candidatura }) {
  const { eleicao, partido, federacao, coligacao, votos } = candidatura;
  const idDoTitulo = `candidatura-${eleicao.codigo}-${eleicao.turno}`;
  const data = dataBr(eleicao.data);
  return (
    <section aria-labelledby={idDoTitulo} className="candidatura">
      <h2 id={idDoTitulo}>{`${candidatura.cargo}, ${eleicao.turno}º turno`}</h2>
      <dl>
        <Campo rotulo="Eleição">
          {data ? `${eleicao.descricao} (${data})` : eleicao.descricao}
        </Campo>
        <Campo rotulo="Cargo">{candidatura.cargo}</Campo>
        <Campo rotulo="Situação">{candidatura.situacao}</Campo>
        <Campo rotulo="Resultado">{candidatura.resultado}</Campo>
        <Campo rotulo="Votos nominais (no nome do candidato)">
          {votos && numeroBr(votos.nominais)}
        </Campo>
        <Campo rotulo="Votos nominais fora do total de válidos">
          {votos && votos.validos < votos.nominais
            ? numeroBr(votos.nominais - votos.validos)
            : null}
        </Campo>
        <Campo rotulo="Destinação dos votos (segundo o TSE)">{votos?.destinacao}</Campo>
        <Campo rotulo="Abrangência">{candidatura.abrangencia}</Campo>
        <Campo rotulo="UF">{candidatura.uf}</Campo>
        <Campo rotulo="Unidade eleitoral">{candidatura.unidade_eleitoral?.nome}</Campo>
        <Campo rotulo="Número de urna">{candidatura.numero_urna}</Campo>
        <Campo rotulo="Partido">{`${partido.sigla}: ${partido.nome}`}</Campo>
        <Campo rotulo="Federação">
          {federacao && `${federacao.sigla}: ${federacao.nome}`}
        </Campo>
        <Campo rotulo="Coligação">{coligacao?.nome}</Campo>
        <Campo rotulo="Composição da coligação">{coligacao?.composicao}</Campo>
      </dl>
      {votos && votos.validos < votos.nominais && !votos.destinacao && (
        // Só linha de carga antiga (sem destinação gravada). Com o rótulo do TSE na tela não se
        // explica nada: a medição mostrou 3 destinações não válidas e o `leiame` não explica duas.
        <p className="nota">
          Este site ainda não mostra por que os votos nominais fora do total de válidos não foram
          contados.
        </p>
      )}
      {candidatura.cargo_sem_votos_na_fonte && (
        // Só o que foi medido (938 de 938, 2026-12-02): o arquivo de votos não traz esses cargos.
        // Não diz de quem são os votos.
        <p className="nota">O TSE não publica votos separados para este cargo (vice e suplente).</p>
      )}
      {candidatura.sem_votos_na_fonte && (
        // Titular sem linha numa eleição cujo arquivo de votos já foi coletado (ADR 0039, Sessão
        // 160). Diz o que a nossa carga tem, não o que o arquivo contém (reintegrada fica sem
        // linha até o ZIP mudar, ADR 0039, limite 1): nunca "zero voto" e nunca a causa.
        // Uma string só: nós de texto separados saem com `<!-- -->` no HTML.
        <p className="nota">
          {`Este site não tem votos para esta candidatura na carga do arquivo de votos do TSE de ${diaBrasilia(candidatura.sem_votos_na_fonte.gerado_pela_fonte_em)}. Isso não quer dizer que o candidato não teve votos.`}
        </p>
      )}
      <Atribuicao atribuicao={candidatura.atribuicao} titulo="Origem da candidatura" />
      {votos && <Atribuicao atribuicao={votos.atribuicao} titulo="Origem dos votos" />}
    </section>
  );
}

export default async function Pessoa({ params }) {
  const { id } = await params;
  const perfil = await buscarPerfil(id);
  if (!perfil) notFound();
  const parlamentares = await buscarParlamentaresDaPessoa(id);

  const { pessoa, candidaturas } = perfil;
  const linksDosParlamentares = [
    ...parlamentares.deputados.map((deputado) => ({
      href: `/deputados/${deputado.legislatura}-${deputado.id_camara}/`,
      texto: `Câmara dos Deputados (legislatura ${deputado.legislatura})`,
    })),
    ...parlamentares.senadores.map((senador) => ({
      href: `/senado/senadores/${senador.id_senado}/`,
      texto: `Senado Federal (código ${senador.id_senado})`,
    })),
  ];
  return (
    <>
      <h1>{pessoa.nome}</h1>
      <p className="identificacao">
        {`Ciclo eleitoral ${pessoa.ciclo}. Identificador no TSE (SQ_CANDIDATO): ${pessoa.id_tse}.`}
      </p>
      {linksDosParlamentares.length > 0 && (
        <p>
          {"Também no Legislativo: "}
          {linksDosParlamentares.map((link, indice) => (
            <span key={link.href}>
              {indice > 0 && "; "}
              <a href={link.href}>{link.texto}</a>
            </span>
          ))}
        </p>
      )}
      {candidaturas.map((candidatura) => (
        <Candidatura
          key={`${candidatura.eleicao.codigo}-${candidatura.eleicao.turno}`}
          candidatura={candidatura}
        />
      ))}
    </>
  );
}
