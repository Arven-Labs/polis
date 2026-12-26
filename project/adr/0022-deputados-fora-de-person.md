# 0022: Deputados da Câmara numa tabela própria, fora de `Person`

**Data:** 2026-11-11

## Contexto
O ADR 0009 previa um modelo unificado "generalizado quando Câmara e Senado entrarem". A coleta bruta da lista de deputados está feita (ADR 0021, 513 linhas). Hoje `Person` é do TSE: a identidade é o ano do ciclo mais o `SQ_CANDIDATO`, e o código declara que ligar pessoas de ciclos diferentes não foi verificado. Um deputado tem identidade própria na Câmara (`id`) e nada prova, por si, que o candidato do TSE é o mesmo deputado (homônimos).

## Decisão
1. **App novo `apps/legislature`, modelo `Deputy`**, separado de `Person`. Nenhum vínculo entre os dois por enquanto.
2. **Chave única: (legislatura, id da Câmara).** Dentro da legislatura, troca de partido sobrescreve a linha; histórico de partido é fatia futura (desde a Sessão 298 o perfil mostra as siglas vistas nas votações nominais: ADR 0027, Atualização).
3. **Nunca apaga.** Quem some da lista continua na tabela; `ingestion_run` guarda a última execução que o viu, o que permite achá-lo.
4. **Normalização como a do TSE:** comando `normalize_camara`, sem rede, falha fechada (linha inválida ou conflito não gravam nada), mensagens só com nomes de coluna e contagens.
5. **Ligar deputado a pessoa do TSE é a fatia 4**, com revisão humana, porque um vínculo errado com aparência de certo é pior que nenhum.

## Alternativas
- **Generalizar `Person` (fonte e id de origem):** descartada por ora. Mexe na constraint, na busca, na API de perfil e nos testes do TSE, antes de existir prova de identidade entre as fontes.
- **`Deputy` em `apps/elections`:** descartada; mistura legislativo com eleições.
- **Chave só no id da Câmara:** descartada; a legislatura 58 sobrescreveria a 57 e o histórico de mandato se perderia.

## Consequências
- Por um tempo há duas "pessoas" no banco (candidato do TSE e deputado). A página e a busca de deputado são fatias futuras e nada vai a público antes do P-16 (ADR 0021, decisão 4).
- O ADR 0009 ("modelo unificado generalizado") fica adiado, não descartado: reavaliar depois da fatia 4, quando houver dado real sobre quando dois registros são a mesma pessoa.
- `siglaPartido` vazia é aceita (suposição, não medida); `siglaUf` e `nome` são obrigatórios. Se a Câmara devolver outra coisa, a normalização recusa e cita a coluna.
- `latest_run` e a base da normalização foram copiados do app de eleições para não acoplar os apps; a duplicação é candidata a refatoração depois.

## Atualização (2026-11-12, Sessão 65): saída do exercício
A decisão 3 segue (nunca apaga). A "saída do exercício" que ficou como fatia futura existe agora: `in_office` e `left_list_at` em `Deputy`, expostos na API interna como `em_exercicio` e `saiu_da_lista_em` (ADR 0027). A lápide do ADR 0026, na época só para o TSE, foi estendida aos campos internos de identidade dos deputados da Câmara no ADR 0047 (Atualização da Sessão 292); o cadastro de `Deputy` segue sem apagar (ADR 0027).

## Atualização (2026-12-23, Sessão 289, PR #1602): medição em dado público de 2026
Medição feita para a decisão 5, com dado público baixado na VM, sem o banco do dono e sem código versionado (só contagens agregadas):
- **Regra:** nome civil normalizado (sem acento, maiúsculo, só letras/dígitos, espaços colapsados) + data de nascimento exata, contra os 20.989 `SQ_CANDIDATO` de `consulta_cand_2026` (nome civil em 20.989/20.989; data em 20.986/20.989; ~~UF de nascimento em 20.989/20.989~~ **errado, medido na Sessão 291: 20.986 válidas e 3 com `Não divulgável`**; 0 conflito no mesmo `SQ`).
- **Deputados em exercício** (513, legislatura 57, `deputados.csv`): 491 casam com um único candidato de 2026 (0 ambíguo); 22 sem par, 15 destes com candidato da mesma data de nascimento. UF de nascimento igual em 489/490 com o campo nos dois lados (1 diferente; 1 sem UF na Câmara).
- **Senadores em exercício** (81, `lista/atual.json` + 81 detalhes): 48 casam com um único candidato (0 ambíguo); 33 sem par, 19 com candidato da mesma data de nascimento e 1 com mesmo nome civil. UF de nascimento igual em 42/48 (6 sem `UfNaturalidade` no detalhe; 0 diferente).
- **Limites:** só o ciclo 2026 (o único no catálogo; 2022 e anteriores não medidos), então os sem par podem ser candidatos de outro ciclo; grafia diferente do nome civil não foi tratada; não se mediu se `UfNaturalidade` do Senado é a UF de nascimento; o desenho da ligação com revisão humana segue não decidido.

## Atualização (2026-12-23, Sessão 290, PR #1603): desenho da fatia 4 no ADR 0047
A decisão 5 ganhou desenho no ADR 0047 (aceito pelo dono): ligação por nome civil normalizado + data de nascimento exata, UF de nascimento como conferência, proposta por comando e revisão humana no admin, tabela própria em `apps/legislature` com FK para `elections.Person` (1:N por parlamentar, com evidência e desfazer sem apagar origens), atributos internos em `Person`/`Deputy`/`Senator` e allowlists estendidas (TSE 2026, Câmara `deputados.csv`, Senado lista + detalhe por código); cobertura inicial só 2026. Nada de código ainda.

## Atualização (2026-12-24, Sessão 294, PR #1656): fatia 2 e correção das notas
A decisão 5 tem código desde as Sessões 291–294 (ADR 0047): a fatia 1a–1c normalizou os atributos internos de `Person`/`Deputy`/`Senator` (allowlists estendidas, migrations 0005, 0011 e 0012) e a fatia 2 implementou a ligação: `ParliamentarianPersonLink` (migration 0013), comando `propose_person_links` e revisão humana no admin OTP (`ParliamentarianPersonLinkAdmin`, `person_link_review.decide`, `LogEntry`), sem exposição em API, página ou busca até a Sessão 296 (desde a Sessão 297 os perfis expõem a ligação confirmada, ADR 0047 Atualização). As notas históricas acima ("o desenho da ligação com revisão humana segue não decidido" e "Nada de código ainda") valiam na data daquela atualização (Sessão 290); o desenho foi decidido no ADR 0047 na Sessão 290 e o código entrou na fatia 2. A retirada pela Câmara apaga as ligações do `Deputy` retirado na mesma transação (`deputy_identity_retirement.erase`; `apply_tombstones` reaplica) e a retirada do TSE apaga a `Person` por `CASCADE`; `deputy`/`senator` são `PROTECT`. Limites: só 2026 no banco do dono ainda não foi rodado/revisado com dado real; dois ciclos tornam o par ambíguo pela regra atual; ~~a serialização por `select_for_update` não foi medida em duas conexões~~ (testada em duas conexões na Sessão 296, ADR 0047 Atualização).

