// Siglas vistas nas votações nominais de um parlamentar (ADR 0027, Atualização). A linha diz
// "votações", e não "votos": a fonte do Senado registra também quem estava ausente ou de licença.
// Só aparece quando há mais de um período (decisão do dono); quem tem uma sigla só nas votações
// pode ter outra no campo "Partido" do perfil, e isso não é mostrado aqui.
import { dataBr } from "../lib/formatar.js";
import { partidoParaExibir } from "../lib/siglas.js";

function linha({ partido, primeiro_voto: primeiro, ultimo_voto: ultimo }) {
  const quando =
    primeiro === undefined
      ? `votações em ${dataBr(primeiro)}`
      : `votações de ${dataBr(primeiro)} a ${dataBr(ultimo)}`;
  return `${partidoParaExibir(partido)}: ${quando}`;
}

export default function PartidosNosVotos({ periodos }) {
  if (periodos.length < 2) return null;
  return (
    <section aria-labelledby="partido-nos-votos" className="candidatura">
      <h2 id="partido-nos-votos">Partido nas votações nominais</h2>
      <ul>
        {periodos.map((periodo) => (
          <li key={periodo.primeiro_voto + periodo.partido}>{linha(periodo)}</li>
        ))}
      </ul>
      <p className="nota">Sigla registrada em cada votação. Não é a data de filiação.</p>
    </section>
  );
}
