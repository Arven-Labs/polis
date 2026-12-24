# 0047: Ligação de deputado e senador à pessoa do TSE

**Data:** 2026-12-23

**Estado:** aceito pelo dono em 2026-12-23 (Sessão 290, escolha "ADR agora, código em fatias (Recomendada)"). Nada de código ainda; nada é público (P-16).

## Contexto
O ADR 0022 (decisão 5) deixou a ligação deputado × pessoa do TSE como fatia própria, com revisão humana ("um vínculo errado com aparência de certo é pior que nenhum"). O ADR 0005 (decisão 2) fixou como ligar pessoas entre fontes: ids de origem mais atributos públicos (nome, data de nascimento, UF de nascimento), revisão humana nos ambíguos, **sem CPF nem título de eleitor**; a ligação é uma afirmação com evidência, pode ser desfeita e nunca apaga as origens. Hoje `Deputy` (`apps/legislature/models.py:16`), `Senator` (`apps/legislature/models.py:62`) e `Person` (`apps/elections/models.py:36`) não guardam nome civil, data nem UF de nascimento, e as allowlists descartam essas colunas na leitura (`apps/sources/catalog.py:8-11,153-154,173`).

A medição da Sessão 289 (dado público de 2026, só contagens; ADR 0022, Atualização da Sessão 289) mostrou que nome civil normalizado mais data de nascimento exata casa sem ambiguidade quem disputou 2026: 491/513 deputados e 48/81 senadores casam com exatamente 1 candidato cada (0 ambíguo); 22 e 33 sem par; UF de nascimento igual em 489/490 deputados e 42/48 senadores (1 diferente; 6 sem `UfNaturalidade` no detalhe do Senado). Limite: só o ciclo 2026, o único no catálogo (`apps/sources/catalog.py:63`); 2022 e anteriores não foram medidos.

## Decisão
1. **Regra de casamento:** liga quando o nome civil normalizado (sem acento, maiúsculo, só letras/dígitos, espaços colapsados) e a data de nascimento exata casam com um `Person`. A UF de nascimento é **conferência**: divergência manda o par para revisão humana; ausência de um dos lados não impede a proposta. Sem par ou com mais de um candidato não liga; não há casamento por semelhança.
2. **Afirmação revisada por humano (ADR 0022, decisão 5; ADR 0005, decisão 2):** a ligação é proposta por comando e só vale depois de aprovada no admin (OTP, `config/admin.py:4`). Desfazê-la não apaga `Deputy`, `Senator` nem `Person`; a linha guarda a evidência (regra e atributos que casaram), o estado (proposta, confirmada, recusada, desfeita), quem decidiu e quando. Proposta recusada fica registrada e não é re-proposta pelo mesmo comando.
3. **Modelo:** tabela de ligação em `apps/legislature`, com FK para `elections.Person` e FKs anuláveis para `Deputy` e `Senator` (exatamente uma preenchida; unicidade por par parlamentar × pessoa). É 1:N: o mesmo parlamentar pode ter `Person` de ciclos diferentes. A dependência é de mão única (`legislature` → `elections`; hoje não há import entre os dois apps).
4. **Atributos internos:** `Person`, `Deputy` e `Senator` ganham nome civil, data de nascimento e UF de nascimento. São internos e nunca vão para API, interface, listas, busca ou mensagens (padrão de `Person.social_name`, `apps/elections/admin.py:32`; a data completa só para uso interno, ADR 0005, decisão 7). `internal_columns` (`apps/sources/models.py:88`) é só metadado e não filtra nada pelo código hoje, então a proteção fica em listas explícitas e testes.
5. **Ingestão:** estender as allowlists e recarregar as fontes (o bruto não guarda o que foi descartado):
   - **TSE** `consulta-cand-2026`: entram `NM_CANDIDATO`, `DT_NASCIMENTO` e `SG_UF_NASCIMENTO` (hoje descartados, `catalog.py:8-11`).
   - **Câmara:** novo conjunto do arquivo `deputados.csv` (formato `csv` já existe), com `nomeCivil`, `dataNascimento` e `ufNascimento`, e o id lido da `uri` (1,3 MB; 1 download em vez de 513 detalhes; na Sessão 289 eram 7.891 linhas, legislaturas 1 a 57; `fontes/camara.md:19,94,103`). Na medição da Sessão 289, 513/513 deputados tinham nome civil e data e 512/513 UF.
   - **Senado:** `NomeCompletoParlamentar` entra na allowlist da lista (`senadores`; já vem na resposta, `fontes/senado.md:119`) e o detalhe `GET /senador/{codigo}` (81 requisições, códigos tirados do bruto da lista) vira um formato novo no molde de `json_senado_processos`/`json_senado_informes` (`apps/sources/ingestion.py:159-176`) para `DataNascimento` e `UfNaturalidade` (`fontes/senado.md:121`). Na medição: 81/81 com nome e data, `UfNaturalidade` em 73/81 (que seja a UF de nascimento é hipótese).
6. **Cobertura:** nesta fatia só o ciclo 2026; 2022 e anteriores ficam para fatia futura (a normalização do TSE está presa ao slug `consulta-cand-2026`, `apps/elections/normalization.py:31`). Nada vai a público antes do P-16.

## Alternativas
- **FK direta (`Deputy.person`, `Senator.person`):** descartada; não guarda evidência, estado nem desfazer, e não modela 1:N (o mesmo parlamentar em vários ciclos do TSE).
- **Ligação automática quando o par é único:** descartada por ora; o ADR 0022, decisão 5, exige revisão humana na fatia inteira. A proposta pode vir pronta e em lote para a revisão.
- **Casamento por semelhança (grafia aproximada, tokens parciais):** descartada; aumenta falsos positivos, e ligação errada com aparência de certo é pior que nenhuma. Os 55 sem par de 2026 podem ser de outro ciclo ou ter outra grafia.
- **Generalizar `Person` para todas as fontes:** segue descartado (ADR 0022, Alternativas); a ligação fica numa tabela à parte.
- **Guardar os atributos só no bruto:** descartado; o bruto retém as 3 últimas cargas por arquivo (ADR 0005, decisão 11) e a ligação precisa do dado estável.
- **Medir o ciclo 2022 antes:** descartado agora; o modelo já precisa suportar 1:N e a regra não muda.
- **Não ligar (status quo):** descartado pelo dono nesta sessão; a P-30 pede a ligação.

## Consequências
- **Custo de reverter:** médio. A tabela de ligação é reversível por linha (desfazer não apaga origens); as migrations de campos internos são simples de reverter; voltar atrás na allowlist exige recarregar os arquivos, porque o bruto antigo não tem as colunas.
- **Dado pessoal:** passam a existir nome civil, data de nascimento e UF de nascimento no banco (internos, permitidos pelo ADR 0005). A allowlist é mudança de dado pessoal e a implementação passa pelo `security-auditor`.
- **Coleta:** Câmara passa a ler arquivo CSV em massa (o leitor `plain_csv` já existe) e Senado ganha um formato de detalhe por código (várias requisições por coleta, como processos e informes). As três fontes precisam de recarga.
- **Cobertura parcial:** em 2026 ficam sem ligação 22 deputados e 33 senadores; incluir 2022 pede tornar a normalização do TSE independente do slug de 2026.
- **Limites:** casamento exato não resolve grafia diferente (34 dos 55 sem par compartilham a data de nascimento com algum candidato); `UfNaturalidade` do Senado pode não ser a UF de nascimento; a revisão humana será de ~539 propostas (manual ou em lote, definido na implementação).

## Atualização (Sessão 292, PR #1619)
**Fatia 1a (Sessão 291, PR #1604):** `tse/consulta-cand-2026` lê `NM_CANDIDATO`, `DT_NASCIMENTO` e `SG_UF_NASCIMENTO` como colunas internas; `Person` ganha `civil_name`, `birth_date` e `birth_state` (migration 0005). **Fatia 1b (Sessão 292, PR #1619):** conjunto `camara/deputados-identidade` (allowlist `uri`, `nomeCivil`, `dataNascimento`, `ufNascimento`; os 3 últimos internos), parser `deputy_identity_parsing.py`, normalizador próprio `deputy_identity_normalization.py` e comando `normalize_camara_identidade`; `Deputy` ganha `civil_name`, `birth_date` e `birth_state` (migration 0011), fora do admin e das APIs; retirada pela fonte implementada (`deputy_identity_retirement.py`: limpa os 3 campos, apaga o bruto das cargas retidas e deixa `Tombstone`, disjuntor `max(20, 1%)` com `normalize_camara_identidade --aceitar-retiradas`, e `apply_tombstones` estendido). **Falta:** habilitar, coletar e normalizar `camara/deputados-identidade` no banco do dono; Senado (fatia 1c, `Senator`); tabela de ligação, comando de proposta e revisão humana (fatia 2).
