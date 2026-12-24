# polis: Cadastro de fontes

Um arquivo por fonte, no formato do PRD §8.1. Serve de insumo para P-02 (stack) e P-15 (regras por fonte). **Não é aprovação de integração**: a avaliação de termos e de legislação (PRD §8.2) continua a cargo do dono e, se for jurídica, do P-16.

## Como cada fato é rotulado

| Rótulo | Significa |
|---|---|
| **medido (data)** | Observei na data indicada, com a URL ou o comando para reproduzir. Vale para aquele momento e aquela amostra. |
| **documentação (URL)** | A própria fonte afirma. Não confirmei por medição. |
| **inferência** | Conclusão minha a partir do que foi medido; pode estar errada. |
| **não verificado** | Não medi nem encontrei na documentação. |

Medições usam poucas requisições, em série, sem autenticação, com `User-Agent` genérico. Respostas brutas não são versionadas; o registro traz só estrutura, contagens e exemplos mínimos.

## Fontes

| Fonte | Arquivo | Última medição | Estado |
|---|---|---|---|
| Câmara dos Deputados (Dados Abertos) | [camara.md](camara.md) | 2026-11-05 | Medida; integrada (catálogo: deputados, votações, votos, proposições das votações e tramitações; ADR 0021, 0031, 0033 e 0034) |
| Senado Federal (Dados Abertos Legislativos) | [senado.md](senado.md) | 2026-12-24 | Medida; integrada em parte (senadores, identidade dos senadores por detalhe, votações e processos citados pelas votações e informes das tramitações: ADR 0028, 0029, 0036, 0037 e 0047); detalhe do senador virou `senado/senadores-identidade` (cadastrado, não coletado em produção) e movimentações sem integração |
| Senado: `/processo` e os ids das votações (volume e correspondência) | [senado-processo-ids.md](senado-processo-ids.md) | 2026-11-28 | Medida; base do ADR 0036 (ADR 0036 aceito em 2026-11-28; código integrado) |
| Senado: tramitações do processo (`/processo/{id}`) | [senado-processo-tramitacao.md](senado-processo-tramitacao.md) | 2026-11-28 | Medida; integrada só nos informes (`senado/informes`, ADR 0037; 1ª coleta real em 2026-11-29); as movimentações seguem sem integração (fora da fatia do ADR 0036, decisão 9) |
| Senado: regras de processos e tramitações (levantamento) | [senado-processo-regras.md](senado-processo-regras.md) | n/a (levantamento de 2026-11-28) | Levantamento; não decide nada |
| Senado: `/processo?idProcesso=` com id inexistente | [senado-processo-inexistente.md](senado-processo-inexistente.md) | 2026-11-28 | Medida (5 requisições); base da decisão 6 do ADR 0036 |
| Senado: `/processo/{id}.json` e `informesLegislativos` ausente | [senado-processo-informes.md](senado-processo-informes.md) | 2026-11-29 | Medida (6 requisições, 3 processos); medições (a) e (b) do ADR 0037 |
| TSE (Portal de Dados Abertos) | [tse.md](tse.md) | 2026-11-05 | Medida (ciclos 2026 e 2024); integrada em parte (catálogo: `tse/consulta-cand-2026`) |
| TSE: votação por candidato, município e zona (2026) | [tse-votacao.md](tse-votacao.md) | 2026-12-05 | Medida (colunas, linhas, chaves e somas; 6,73 milhões de linhas; Sessão 159: o que distingue os titulares sem linha de votos); a 1ª coleta real foi feita na VM, **não habilitada em produção** |
| Senado: dado pessoal na `ementa` (CPF, e-mail, telefone) | [senado-ementas-dados-pessoais.md](senado-ementas-dados-pessoais.md) | 2026-12-05 | Medida em parte (28.590 ementas, só contagens; nome de pessoa **não** medido); **ainda não mesclada (#788)** |

## Regimes de uso lado a lado (leitura de 2026-11-06)

Cada fonte tem a seção "Regras operacionais" no próprio arquivo. São decisões de engenharia; o que pode ser armazenado e redistribuído depende do P-16.

| | Câmara | Senado | TSE |
|---|---|---|---|
| Licença nomeada | não encontrada | não encontrada | CC BY nos metadados (181 de 190 conjuntos do portal) |
| Atribuição | não exigida (FAQ pede retribuição) | "citar a fonte" (política do portal; não se liga expressamente à API) | exigida pela CC BY |
| Uso comercial | permitido pelo FAQ | não dito | CC BY não o restringe; dado pessoal fica no P-16 |
| Limite de taxa | não documentado (`retry-after: 30`) | 10 req/s documentado | não documentado |
| Texto lido na íntegra | FAQ, Ato da Mesa 45/2012 (Art. 27) e termos do portal (lidos em 2026-11-06, depois de um 429 anterior) | política do portal e Plano 2026/2028 | `/about`; **Portarias 93/2021 e 525/2021 não** (HTTP 403) |
