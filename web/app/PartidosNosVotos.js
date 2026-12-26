// Siglas vistas nos votos nominais de um parlamentar (ADR 0027, Atualização). Só aparece quando há
// mais de um período: com uma sigla só, o campo "Partido" do perfil já a mostra.
import { dataBr } from "../lib/formatar.js";
import { partidoParaExibir } from "../lib/siglas.js";

function linha({ partido, primeiro_voto: primeiro, ultimo_voto: ultimo }) {
  const quando =
    primeiro === ultimo
      ? `votos em ${dataBr(primeiro)}`
      : `votos de ${dataBr(primeiro)} a ${dataBr(ultimo)}`;
  return `${partidoParaExibir(partido)}: ${quando}`;
}

export default function PartidosNosVotos({ periodos }) {
  if (periodos.length < 2) return null;
  return (
    <section aria-labelledby="partido-nos-votos" className="candidatura">
      <h2 id="partido-nos-votos">Partido nos votos nominais</h2>
      <ul>
        {periodos.map((periodo) => (
          <li key={periodo.primeiro_voto + periodo.partido}>{linha(periodo)}</li>
        ))}
      </ul>
      <p className="nota">Sigla registrada em cada voto. Não é a data de filiação.</p>
    </section>
  );
}
