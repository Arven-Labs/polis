// Textos da página do processo do Senado (ADR 0038).

// ADR 0037 (decisão 2): o informe só diz o estado quando a fonte traz `siglaSituacaoIniciada`, e
// ela não vem em todos. A contagem é a dos informes DESTE processo, calculada na página; com zero
// informes sem situação não há o que contar e a nota não aparece (`null`).
export function notaDaSituacao(informes) {
  const semSituacao = informes.filter((informe) => informe.situacao !== null).length;
  if (semSituacao === 0) return null;
  return (
    `Informes sem situação neste processo: ${semSituacao} de ${informes.length}. ` +
    "A fonte nem sempre traz a situação do informe."
  );
}

// No molde de `NOTA_DAS_TRAMITACOES` (lib/camara.js): o fuso de `data_hora` não foi verificado
// (ADR 0038, decisão 7; ADR 0037).
export const NOTA_DO_FUSO = "A hora é a da fonte, gravada como horário de Brasília (não verificado).";

export const SEM_INFORME = "Nenhum informe coletado para este processo.";
