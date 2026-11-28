# Senado: o que `/processo?idProcesso=` devolve para um id inexistente

**Data:** 2026-11-28, 21:12 a 21:13 UTC. **Natureza:** medição (5 requisições, em série, pausa de 3 s, ADR 0008), feita para a decisão 6 do ADR 0036 ("um processo retirado trava os outros"). **Confiança:** alta para o que foi medido (respostas repetidas e idênticas), **baixa** para o caso real de um processo retirado (ver "Limite").

## Como foi medido

```text
B=https://legis.senado.leg.br/dadosabertos
UA='polis-coletor (+https://github.com/masterlxz/polis)'
REAL1=8986903     # PEC 1/2026, o mesmo de senado.md e senado-processo-ids.md
REAL2=8983497     # existe (senado-processo-tramitacao.md)
FAKE=999999999    # nunca existiu: dentro do INT32, fora de qualquer faixa vista
curl -sS -A "$UA" -H 'Accept: application/json' -D h -o corpo -w '%{http_code} %{content_type} %{size_download}B\n' "$B<caminho>"
```

Uma máquina, sem paralelismo, uma requisição a cada 3 s. Os corpos e cabeçalhos ficaram no scratchpad da sessão (não versionados).

## Resultado

| # | Pedido | Status | Corpo |
|---|---|---|---|
| 1 | `/processo.json?idProcesso=FAKE` | 200 `application/json` | `[]` (2 bytes) |
| 2 | `/processo.json?idProcesso=REAL1&idProcesso=FAKE` | 200 `application/json` | lista com **1 item** (`id` = REAL1), 2.771 bytes; **sem erro, sem aviso, sem marca do id omitido** |
| 3 | `/processo/FAKE` (detalhe) | **404** `application/problem+json` | `{"instance":"/dadosabertos/processo/999999999","status":404,"title":"Not Found"}` |
| 4 | repetição do #2 | 200 | **idêntico ao #2** (mesmo SHA-256 do corpo, `e457e116ec7f8e5e…`) |
| 5 | `/processo.json?idProcesso=REAL1&idProcesso=REAL2` (controle) | 200 | 2 itens, ids 8983497 e 8986903 |

`cache-control: max-age=1800, s-maxage=1800` nas respostas lidas (#1 e #3).

## O que isso diz sobre a coleta (lido no código)

- **O Senado omite o id inexistente em silêncio** quando ele vem num bloco com ids reais, e devolve `[]` quando vem sozinho. O pedido por lista **não distingue** "não existe" de "não pedi".
- `apps/sources/json_senado_processos.py`, `fetch_senate_processes`: depois do último bloco, `len(found) < len(wanted)` levanta `InvalidJsonError` ("N de M processos pedidos a fonte não devolveu"), e a carga inteira é recusada.
- `apps/sources/ingestion.py`, `except JsonListError`: a execução fica `failed` com `error_code = SCHEMA`.
- `apps/sources/scheduling.py`, `RETRY_HOURS = 6`: o agendador retenta a cada 6 h com os mesmos ids (saem do bruto da última carga de votações), então a carga fica parada enquanto a votação que cita o processo estiver na janela de 360 dias (valor do ADR 0036, não medido aqui).
- **Conclusão:** a premissa da decisão 6 do ADR 0036 se confirma: **um id que o Senado deixe de devolver trava a coleta de todos os outros.** A 1ª coleta real (71 de 71) não mostrou isso porque nenhum processo foi retirado.

## Limite da medição

`999999999` **nunca existiu**. Não medi um processo que existiu e foi retirado, nem um id que mudou. Se o Senado responde diferente nesses casos (por exemplo, com o processo marcado como encerrado em vez de omitido), esta medição não vê. Também não medi o que acontece com o número de ids no bloco (só 1 e 2 ids), nem a janela de 360 dias.

## Decisão do dono (2026-11-28)

Manter a falha fechada (ADR 0036, decisão 6, sem mudança de código): o custo só existe se um processo for retirado, o que não ocorreu nos 71 da 1ª coleta, e tolerar a falta mexeria em parsing de entrada externa por um caso ainda não visto. O sinal continua sendo a execução `failed` por `SCHEMA` (não li o texto exato do alerta que ela dispara). **Gatilho para rever:** uma execução de `senado/processos` que falhe por esse motivo; aí as opções são tolerar até um teto de ausentes (com alerta) ou re-pedir os ausentes em `/processo/{id}` (que devolve 404 para o inexistente, então só confirma a ausência).
