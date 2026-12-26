# 0027: Saída do exercício do deputado: estado gravado, sem apagar

**Data:** 2026-11-12

## Contexto
`camara/deputados` é a lista de deputados **em exercício**. O ADR 0022 (decisão 3) manda nunca apagar: quem some da lista continua em `Deputy` com a execução antiga. Faltava marcar a saída: a API interna do perfil devolvia o deputado que saiu igual a quem está na lista. O ADR 0026 limitou a lápide ao TSE justamente porque sumir desta lista **não é** a Câmara retirando o registro. A lista não diz o motivo (licença, fim de mandato, renúncia, morte, suplente assumindo) nem a data real.

## Decisão
1. **Estado gravado em `Deputy`:** `in_office` (padrão `True`) e `left_list_at` (nulo). Migração só aditiva (`legislature/0002`); linhas existentes ficam em exercício até a próxima normalização.
2. **Na normalização** (mesma transação do upsert): quem estava em exercício e não veio na carga recebe `in_office=False` e `left_list_at` = **início da execução** que primeiro não o trouxe. Quem volta à lista volta a `in_office=True` e `left_list_at` é limpo; sair de novo grava um instante novo. Nada é apagado.
3. **Só a carga mais recente mexe no estado.** Normalizar à mão uma carga antiga atualiza nome, partido e UF (como antes), mas não liga nem desliga ninguém; sem essa guarda o upsert religaria quem já saiu. Falha técnica e "arquivo igual" (0 linhas) nunca chegam à normalização, então nunca marcam ninguém.
4. **API interna do perfil:** `em_exercicio` (bool) e `saiu_da_lista_em` (ISO ou `null`) dentro de `deputado`. `false` quer dizer só "não consta mais na lista de exercício da Câmara". `saiu_da_lista_em` é a data da **coleta**, não a do fim do mandato.
5. **Sem disjuntor:** diferente da lápide (ADR 0026), marcar é reversível; uma lista íntegra mas curta marca gente como fora por uma coleta e a próxima carga boa corrige.
6. **Admin:** colunas e filtro `in_office`; continua só leitura.

## Alternativas
- **Apagar ou lápide:** descartada; sumir da lista de exercício não é retirada pela fonte (ADR 0022, 0026) e apagaria dado público legítimo.
- **Estado derivado na leitura** (comparar `ingestion_run` com a carga mais recente): descartada; custo a cada leitura e o perfil tem teste de "uma consulta só".
- **Nomes literais (`na_lista_de_exercicio`, `visto_por_ultimo_em`):** descartada por ora em favor de `em_exercicio` e `saiu_da_lista_em`, com a semântica documentada.
- **Disjuntor:** descartada; nada irreversível.
- **Distinguir o motivo da saída:** impossível com esta fonte.

## Consequências
- **Troca de legislatura (a 58, em 2027):** a lista passa a ser da legislatura nova, então todos os deputados da 57 saem da lista e ficam `em_exercicio: false`. É o comportamento correto para "em exercício", mas é um efeito grande e visível.
- `em_exercicio: false` pode ser só licença: quem consome a API não deve apresentar como "perdeu o mandato". Isso vale também para qualquer página futura, que depende do P-16 (ADR 0021, decisão 4).
- `saiu_da_lista_em` tem a resolução da frequência da coleta (24 h por padrão, ADR 0023).
- Duas normalizações simultâneas continuam sem trava (aviso antigo do código).
- Não trata histórico de mandatos. De partido, o perfil mostra só as siglas vistas nas votações nominais carregadas (Atualização Sessão 298); histórico por filiação continua fora.

## Atualização (Sessão 288, PR #1593): linha nova da carga antiga e `ingestion_run`

Corrige o achado do revisor (P-30) em `apps/legislature/normalization.py` e
`senate_normalization.py`:

- **Linha ausente do banco vinda de carga antiga** (carga que não é a mais recente, com uma carga
  mais recente conhecida) é criada com `in_office=False` e `left_list_at` = início da carga mais
  recente (`latest_run`). Ela não nasce em exercício e o histórico fica na tabela. Se a carga
  antiga for normalizada antes da mais recente, quem está na mais recente fica fora até a
  normalização dela, que o marca em exercício (`in_office=True`, `left_list_at=None`). Sem carga
  mais recente conhecida (ramo que os comandos e o agendador não alcançam), a linha segue com os
  padrões do modelo.
- **Linhas existentes:** normalizar carga antiga atualiza só nome, partido e UF (decisão 3);
  `ingestion_run` (a última execução que viu a pessoa, base do `coletado_em` da atribuição) não
  regride para a carga antiga.
- **Limite:** para linha criada por carga antiga, `left_list_at` é o início da carga mais recente,
  não necessariamente "a primeira execução que não o trouxe" (decisão 2) se houver execuções
  intermediárias; nenhum consumidor compara os dois hoje. O `help_text` de `models.py` não mudou
  (evitar migração).
- Testes em `tests/test_deputy_exit.py` e `tests/test_senator_normalization.py`.

## Atualização (Sessão 298, PR #1701): siglas vistas nas votações nominais

**Decisão (dono, 2026-12-26):** os perfis de deputado e de senador mostram a seção "Partido nas
votações nominais", com uma linha por período (`PL: votações de 03/02/2026 a 12/03/2026`; num dia só,
`PP: votações em 05/04/2026`) e a nota "Sigla registrada em cada votação. Não é a data de filiação.".
A seção só aparece com 2 ou mais períodos. A API devolve `partidos_nos_votos`, lista de `{partido,
primeiro_voto, ultimo_voto}` em ordem de data, sem migração nem coleta nova (perfil: 2 → 3 consultas).

- **"Votações", não "votos":** o Senado registra uma linha por senador também para quem não votou
  (ausência, licença), com a sigla do partido; votação secreta entra. O primeiro texto dizia "votos"
  e o `adversarial-reviewer` mostrou que era falso: nos arquivos de 2026, 6 das 26 linhas do Senado
  começavam ou terminavam num dia sem voto da pessoa.
- **Períodos:** só votações vizinhas com a mesma sigla se juntam; quem volta a uma sigla anterior tem
  3 linhas. Linha sem sigla de partido é ignorada. Lacunas não são preenchidas.
- **Sem atribuição própria:** a fonte é a dos votos, citada na tabela logo abaixo.

**Medição antes do código (arquivos públicos de 2026, sem banco):** Câmara, 74.589 votos, nenhum sem
sigla, 569 deputados: 431 com uma sigla, 138 com duas ou mais, 0 voltas, 0 duas siglas no mesmo dia;
dos 513 da lista atual, 136 têm voto com sigla diferente da atual. Senado, 88 votações (40 secretas),
7.128 linhas, 93 senadores: 80 com uma, 13 com duas ou mais, 0 voltas, 0 no mesmo dia; 12 de 81
diferem da atual. A sigla da votação é a da época. Nenhuma sigla sumiu do ano (sem renomeação).

**Limites:**
- Só o que está carregado (hoje, votações de 2026). Não é histórico de filiação.
- Duas siglas no mesmo dia são ordenadas por nome e podem criar uma volta que não houve (0 casos).
- Quem tem uma sigla só nas votações pode ter outra no campo "Partido" do perfil, e a seção não
  aparece (2 deputados na medição, 0 senadores).
- Em `?pagina=` além da última a tabela de votos vem vazia e sem atribuição, e o resumo continua.
- A data é a da votação (`voted_on`); a medição da Câmara usou a data do voto. Não comparadas.
- Sessão 299 (PR #1714): a semente do ponta a ponta dá duas siglas a um deputado e a um senador, e o
  teste de 320 px exige o título e as linhas da seção (não a nota). Fotos abertas: 375 e 1440 px
  (deputado), 320 e 1440 px (senador); a seção aparece inteira. Só Chrome do CI e dado sintético; o
  banco do dono não foi visto.
