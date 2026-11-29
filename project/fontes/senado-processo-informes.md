# Senado: `/processo/{id}.json` e a ausência de `informesLegislativos` (medições (a) e (b) do ADR 0037)

**Data:** 2026-11-29, 00:36 UTC. **Natureza:** medição (6 requisições, em série, pausa de 3 s, ADR 0008), pedida pela decisão 13 do ADR 0037. **Confiança:** alta para o que foi medido (3 corpos idênticos, resultados repetíveis); **baixa** para generalizar: o caso de ausência foi medido em **1 processo** (REQ 210/2026).

## Como foi medido

```text
B=https://legis.senado.leg.br/dadosabertos
UA='polis-coletor (+https://github.com/masterlxz/polis)'
curl -sS -A "$UA" [-H 'Accept: application/json'] -D h -o corpo -w '%{http_code} %{content_type} %{size_download}B\n' "$B<caminho>"
```

Ids: 8986903 (PEC 1/2026, o mesmo de `senado.md`), 9053761 (REQ 210/2026 - CDIR, a "dirigida" de `senado-processo-tramitacao.md` com 0 informes), 8984112 (REQ 1/2026 - CDIR) e 999999999 (nunca existiu). Uma máquina, sem paralelismo. Os corpos e cabeçalhos ficaram no scratchpad da sessão (não versionados).

## (a) O sufixo `.json` e o `Accept`

| # | Pedido | Status | Corpo |
|---|---|---|---|
| a1 | `/processo/8986903.json`, sem `Accept` | 200 `application/json` | 55.715 bytes |
| a2 | `/processo/8986903`, **com** `Accept: application/json` | 200 `application/json` | 55.715 bytes |
| a3 | `/processo/8986903`, **sem** `Accept` | 200 `application/json` | 55.715 bytes |
| a4 | `/processo/999999999.json` | **404** `application/problem+json` | 80 bytes (o mesmo 404 sem sufixo, de `senado-processo-inexistente.md`) |

**Os três corpos de 200 têm o mesmo SHA-256** (`30fa7bf8d730cb9c…`). O detalhe devolve JSON com ou sem sufixo e com ou sem `Accept` (neste id e neste dia). A premissa do ADR 0037, decisão 4 ("o `PoliteClient` só envia `User-Agent`") **não impede** a coleta: o catálogo pode usar `/processo/{id}.json` (como `/processo.json` no ADR 0036) ou `/processo/{id}`; o `.json` é só explícito. **Limite:** 1 processo; não medi XML (pedindo outro `Accept`).

## (b) `informesLegislativos` ausente ou `[]`

| Processo | `autuacoes` | `informesLegislativos` na autuação | Itens | `movimentacoes` | `situacoes` |
|---|---|---|---|---|---|
| PEC 1/2026 (8986903) | lista, 1 | presente | 6 | 2 | 6 |
| REQ 1/2026 - CDIR (8984112) | lista, 1 | presente | 2 | 3 | 3 |
| REQ 210/2026 - CDIR (9053761) | lista, 1 | **chave AUSENTE** (não `[]`, não `null`) | n/a | 0 | 2 |

- **O caso "sem informes" existe como chave ausente**, e não como lista vazia, **neste REQ**. A regra da decisão 9 do ADR 0037 ("ausente ou `[]` vale zero linhas") cobre os dois e fica como está. Se a coleta tratasse "chave ausente" como falha, a 1ª coleta real quebraria se algum dos 71 citados for um requerimento assim.
- Os três têm **1 autuação** (já medido nos 46). Não mede `autuacoes` com 0 ou 2 ou mais itens.
- Não mede se **PET** e os outros 2 dos 3 casos "sem informes" da amostra aleatória (3 de 24) são chave ausente ou lista vazia: só o REQ 210 foi aberto.

## (c) e (d): os processos citados pelas votações (2026-11-29)

**Como foi medido.** O checkout do PC do dono está em `a109e56` (PR #292), anterior ao ADR 0036: não tem o código dos processos, e o banco de desenvolvimento da Sessão 124 não está nele. Em vez do banco, pedi `GET /votacao.json?dataInicio=2025-12-04&dataFim=2026-11-29` (a mesma janela de 360 dias do conjunto `senado/votacoes`, 1 requisição, 1.700.096 bytes, 1,1 s) e extraí os `idProcesso` distintos: **89 votações, 70 ids** (a coleta da Sessão 124, de 1 dia antes, tinha 90 votações e 71 processos: a janela andou). Depois `GET /processo/{id}.json` para cada um, em série, pausa de 3 s, `User-Agent` do projeto, **duas passadas** (a 2ª só para listar os valores fora do formato). O script imprime só agregados; os corpos não foram guardados.

| Medida | Resultado |
|---|---|
| Detalhes | 70 de 70 `200` (`application/json`); nenhum `404`; nenhum corpo que não seja JSON |
| `autuacoes` | **1** em todos os 70 |
| `informesLegislativos` | lista em todos os 70 (a chave está presente em todos); **1 a 90 itens** por autuação, **1.594** no total |
| Integridade | `id` do corpo igual ao pedido em 70 de 70; `id` de informe inteiro em todos; `data` no formato `aaaa-mm-dd hh:mm:ss` em todos; **0** `id` repetido com conteúdo diferente |
| Tipos dos 70 | MSF 30, PLP 17, OFS 8, PEC 7, PL 4, RQS 2, PDL 2 (**nenhum REQ nem PET**) |
| Latência do detalhe | mínimo 0,22 s, mediana 0,34 s, **máximo 15,25 s**, soma 44 s (+ 70 pausas de 3 s: uma carga leva cerca de 4 a 5 min) |

**Siglas (os três campos da allowlist do ADR 0037):**

| Campo | Distintas | Comprimento máx. | Valores |
|---|---|---|---|
| `colegiado.sigla` | 9 | 4 | CAE, CAS, CCJ, CDH, CI, CRE, CSP, CTFC, PLEN e **`Mesa`** (2 informes, fora de `[A-Z0-9_-]`) |
| `enteAdministrativo.sigla` | 12 | 6 | SACAE, SACAS, SACCJ, SACDH, SACIFR, SACRE, SACSP, SACTFC, SEADI, SEXPE, SLCN, SLSF |
| `siglaSituacaoIniciada` | 28 | 16 | AGAUDPUB, AGDESP, AGDREL, AGINR, AGPROV, AGREMD, AGREMESA, APROV_APRES_PLEN, APRVD, APRVPAR, APRVSUB, ARQVD, AUDPUBREALIZ, DESARQLEG, INCLOD, INPAUTA, LEITURA, MATDESP, PEDVISTA, PRONDEPLEN, PRONTPAUT, RELATOR, RJTDA, RMCD, TNJR, TNJRVETO, TRAMITA, VTDA, e **fora de `[A-Z0-9_-]`:** `AGINCL(RQ)` (16 informes), `APRCD(DT)` (2), `AUDIÊNCIA` (1) |

- **A regra `[A-Z0-9_-]` do ADR 0037 (proposta) estava errada:** recusaria 21 informes reais (`Mesa` minúsculas, acento em `AUDIÊNCIA`, parênteses em `AGINCL(RQ)`), e a falha fechada desfaria a carga inteira todo dia. A decisão 6 passou a aceitar letras (inclusive acentuadas), dígitos, `_`, `-`, `(` e `)`, de 1 a 40 caracteres (o máximo medido é 16).
- **Todos os 49 valores distintos são institucionais** (comissões, plenário, órgãos de apoio, estados do processo). Nenhum parece nome de pessoa. Isso sustenta a hipótese do ADR 0005 (siglas institucionais), mas **é hipótese sobre 70 processos**, não prova: não li o texto dos 1.594 informes.

**Limites.** Os 70 não incluem nenhum REQ ou PET, então o caso "chave ausente" de (b) não foi exercitado nesta janela (só no REQ 210/2026 de (b)). A janela é a de 2026-11-29, não a da coleta real. Nenhum processo retirado foi medido. A latência máxima de 15,25 s foi de **uma** requisição da 1ª passada; na 2ª, 6 minutos depois, o máximo foi 0,39 s (mediana 0,28 s, soma 20 s), então a cauda existe mas é rara e não explicada (com n = 2 passadas, não há latência típica estabelecida). As duas passadas deram os mesmos agregados (status, tipos, autuações, informes, integridade e contagens de siglas), conferido com `diff`.
