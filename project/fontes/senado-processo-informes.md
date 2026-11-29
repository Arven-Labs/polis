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

## O que ainda falta da decisão 13

- **(c)** a lista das siglas distintas (`colegiado.sigla`, `enteAdministrativo.sigla`, `siglaSituacaoIniciada`) e o comprimento máximo: **precisa dos ids dos 71 processos citados** (estão no banco de desenvolvimento do dono).
- **(d)** `autuacoes` (0, 1 ou mais) e `404` dos 71, e a latência real de 71 detalhes: idem.
