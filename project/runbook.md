# Runbook de produção (ADR 0011, 0024, 0025)

Estado: **a topologia e o ciclo backup → restauração só foram exercidos no CI**, nunca num servidor real nem com o tamanho real do banco. O monitoramento é só um painel: a lista de "Conjuntos de dados" do admin mostra a situação de cada fonte (em dia, atrasado, última coleta falhou, normalização falhou, sem agenda, desabilitado; atrasado = mais de 2 intervalos sem coleta com sucesso; "normalização falhou" = o bruto está fresco mas a normalização foi recusada ou falhou, e a mensagem aparece na coluna "última normalização"). O alerta ativo das fontes (seção "Alerta ativo") avisa por webhook quando uma fonte entra em atrasado, coleta falhou ou normalização falhou, mas **não cobre o backup nem o servidor inteiro cair**. Não abra ao público antes de **você mesmo restaurar um backup** (seção abaixo) e de ter um aviso para o backup e para o servidor caído.

Todos os comandos usam `docker compose -f compose.prod.yaml` (abaixo, `dc`). Atalho: `export COMPOSE_FILE=compose.prod.yaml`.

## Primeira subida
1. Copie `.env.example` para `.env` (nunca commite) e preencha `DJANGO_SECRET_KEY` (`python -c "import secrets; print(secrets.token_urlsafe(50))"`) e `POSTGRES_PASSWORD`. Preencha também as `BACKUP_*` (seção "Chaves do backup" abaixo): sem elas o Compose recusa subir.
2. `dc up -d --wait db`
3. `dc run --rm web python manage.py migrate --noinput` (passo manual: migração é irreversível; leia o que será aplicado antes com `... migrate --plan`).
4. `dc run --rm web python manage.py seed_sources` (cadastro das fontes) e `create_operator` para o admin (TOTP obrigatório, ADR 0019).
5. `dc up -d --build --wait`

## Acesso (fechado por padrão)
Nada em 80/443. No seu computador: `ssh -L 8443:127.0.0.1:8443 usuario@servidor` e abra `https://localhost:8443/` (site) e `https://localhost:8443/admin/` (admin). O navegador avisa do certificado (CA interna do Caddy): esperado.

## Atualizar
1. `git pull` na `main`.
2. `dc build`
3. Se houver migração nova: `dc run --rm web python manage.py migrate --plan` e depois sem `--plan`.
4. `dc up -d --wait`

## Conferir saúde
- `dc ps`: `db`, `web`, `front`, `agendador` e `backup` devem estar `healthy`; `static` termina (`Exited 0`). `backup` fica `unhealthy` quando passam 26 h sem um backup bem-sucedido: olhe `dc logs backup`.
- `dc logs --tail=50 agendador`: uma linha por minuto de `collect_due` ("nada vencido" ou o que coletou). Erro de normalização aparece aqui e faz o comando sair com erro; o laço continua.

## Forçar uma coleta
No admin, ponha uma data passada em `next_collection_at` do conjunto; o agendador pega no minuto seguinte.

## Habilitar a coleta de candidaturas e votos do TSE (P-25)
Estado: medido **só** num banco descartável da VM de desenvolvimento (2026-12-05), com `ingest_dataset` e `normalize_*` à mão. **Não foram exercidos:** o `agendador` real, o `compose.prod.yaml`, o webhook de alerta e a API e o front lendo esse dado. Habilitar é decisão do dono; nada abaixo habilita sozinho.

1. **Implante o código com a API antes do front.** Siga "Atualizar": `dc build`, `dc run --rm web python manage.py migrate --plan` (leia o plano) e depois sem `--plan`, e `dc up -d --wait`. O `front` espera o `web` **saudável** (`depends_on: web: condition: service_healthy`, PR #806), e o CI exerce a recriação (passo "Um único up recria o web e só inicia o front depois de o web novo ficar saudável", PR #809): o `front` só iniciou depois do 1º check saudável do `web` novo. **O que isso não prova:** o caso de falha, nem o reboot do host (`depends_on` vale só para `up`; não verificado), nem uma rota que dependa da API (a janela abaixo foi medida em `/busca/` e `/admin/login/`). O healthcheck do `web` (`/admin/login/`) prova que o contêiner novo carregou as rotas, não que a API devolve os campos novos. **Janela vista pelo Caddy** (PR de medição #811, run `47602203925`, `curl` a cada ~0,24 s, precisão de ±1 amostra, em `/busca/` e `/admin/login/`, **runner do CI, não a VPS**, healthcheck real do `web`): **`up` único: n = 1 rodada limpa** (`front` em 502 por ~6 s, 24 de 96 amostras; admin ~1 s, 6 de 96) **mais 1 contaminada pelo `backup`** (`front` ~16 s, admin ~11 s); **duas etapas: n = 2** (admin ~1 s de 502 durante o `up web`, 5 e 6 amostras; `front` ~0,8 s no segundo `up`, 4 e 5 amostras; dois pontos separados). O `front` antigo é apagado no começo do `up` e o novo só inicia depois de o `web` ficar saudável (log do Compose), então a janela do `up` único é **≈ o tempo até o 1º check saudável do `web`** (6,5 s no CI) e cresce se o `web` demorar mais para subir em produção; a da forma de duas etapas não depende disso. Uma estimativa de "~41 s" que a Sessão 165 escreveu estava contaminada pelo atraso artificial e pelo `backup`. **Se o `up` falhar** (`web` unhealthy, `up` sai com erro), o site pode ficar sem front: corrija e rode `dc up -d --wait` de novo, ou volte o commit, `dc build` e `dc up -d --wait`; olhe `dc ps` e `dc logs web`. **Alternativa:** duas etapas (`dc up -d --wait web`, depois `dc up -d --wait`). Medido: o `front` antigo seguiu servindo `/busca/` durante o `up web`, e a janela do `front` ficou menor (~0,8 s contra ~6 s); o preço é um comando a mais e dois blips em vez de uma janela. **Não medido:** uma rota do front que dependa da API durante o `up web`: o `/busca/` sem `?q=` **não chama a API** (`web/app/busca/page.js`), então o `front` antigo em 200 nesse intervalo só prova que o Node serve HTML sem dado; a única medida de API fora do ar na forma de duas etapas é o 502 do admin (~1 s). A escolha entre as duas é sua. **Atenção ao `backup`:** se o Compose o recriar no mesmo `up` (aconteceu na 1ª rodada do #811 e no 1º `up` depois de `up --build` na Sessão 165; **causa não achada**, e a hipótese de ser a mudança do conjunto de `-f` é enfraquecida pelo passo final do mesmo run), o `up` leva ~10 s a mais e a janela sobe (admin ~11 s, front ~16 s). **Medido no CI (PRs #813 e #814):** o `stop` do `backup` levava 10 s e terminava em 137 (SIGKILL) porque a imagem `postgres:18` define `STOPSIGNAL SIGINT`, que o bash do laço captura e só trata depois do `sleep`; o `compose.prod.yaml` agora tem `stop_signal: SIGTERM` e `init: true` e o `stop` leva menos de 1 s no relógio do Compose (código 143; n = 1, runner do CI, Docker 28.0.4). **Os números de janela acima, da rodada com o `backup` recriado (front ~16 s, admin ~11 s), são anteriores a essa correção, que não foi remedida.** **O primeiro `up` depois do merge ainda para o `backup` velho (SIGINT, sem init): deve levar 10 s e 137 (inferência, não medida).** **Limite:** um `stop` ou `up` que recrie o `backup` no meio de um backup (03:17 UTC) agora corta o dump na hora, sem os 10 s de graça de antes; o objeto `.parcial` fica no S3 e a poda não o remove; evite `dc up` perto desse horário. **Ainda inferido, não medido:** que o Compose só inicia o `web` depois do `backup` (pela ordem das linhas do log); e a VPS não foi medida (versão do Docker, `docker-init`). Front velho contra API nova é inofensivo; front novo contra API velha dá 500 em todo perfil com candidatura (ADR 0039).
2. `dc run --rm web python manage.py seed_sources`. Ele atualiza a allowlist dos conjuntos e **não** muda `enabled` nem o estado da fonte. Sem ele, a carga de votos fecha como `other`.
3. Admin, "Fontes", `tse`: estado **Em integração**. Sem isso o coletor recusa ("A fonte não está em integração nem ativa").
4. Admin, "Conjuntos de dados", `tse/consulta-cand-2026`: marque **habilitado** (licença `declared`, `cc-by`, já cadastrada). O agendador sorteia a 1ª data (minuto entre 1 e 59, nunca múltiplo de 5, hora UTC a partir de `earliest_hour_utc`); para não esperar, "Forçar uma coleta". Acompanhe com `dc logs -f agendador`. Medido na VM: 12 s, 42.034 linhas, 21.017 candidaturas.
5. **Só depois** de a normalização do passo 4 terminar, habilite `tse/votacao-candidato-munzona-2026`. Se for antes, a normalização dos votos fica "aguardando outra coleta" (linha no log, não é erro). Medido na VM: baixa ~436 MiB, 2 min 29 s no total, 6.726.319 linhas lidas, 18.566 gravadas, 0 sem candidatura. O arquivo muda todo dia: os números de hoje não são uma expectativa.
6. Confira sem rede: `dc run --rm web python manage.py normalize_votos_tse` (idempotente, lê a carga mais recente). A saída tem de dizer `sem candidatura 0`; um número maior que 0 quer dizer voto sem candidatura e pede parar e olhar. No admin a coluna "situação" dos dois conjuntos deve ficar "em dia".
7. Abra o perfil de um candidato com votos (aparece "Origem dos votos") e o de um vice ou suplente (nota "O TSE não publica votos separados para este cargo"). Titular sem linha de votos fica sem nota, por decisão (a causa não foi medida).

**Se algo falhar:** o alerta diz o motivo só para `schema` e `malformed_row` (conflito: `NM_TIPO_DESTINACAO_VOTOS diferente em N (candidato, turno)`; linhas rejeitadas: `N linha(s) rejeitada(s)`); a carga inteira é recusada e nada é gravado. Para as outras causas, o alerta traz só o rótulo do código; a execução está no admin. **Para parar:** desmarque "habilitado" no admin; isso não apaga dado.

**O que você precisa saber antes de habilitar:**
- A retirada pela fonte (candidatura que some da `consulta-cand`) apaga também o bruto de votos e a linha de votos, **sem volta**; o disjuntor `max(20, 1%)` segura carga com retiradas demais (seção "Retiradas seguradas pelo disjuntor").
- Quem some só do arquivo de votos **mantém a linha gravada antes**, com o total antigo (decisão de 2026-12-05: manter por ora). Em 4 dias, 21 candidaturas de deputado não eleitas saíram do arquivo.

## Chaves do backup (fazer UMA vez, antes da primeira subida)
1. Gere **dois** pares de chaves `age`, no seu computador (ou `docker run --rm --entrypoint age-keygen polis-backup` depois de `dc build backup`): `age-keygen -o privada-1.txt` e `age-keygen -o privada-2.txt`. Cada comando imprime `Public key: age1...`.
2. Coloque as duas **públicas** em `BACKUP_AGE_RECIPIENTS`, separadas por vírgula.
3. Guarde `privada-1.txt` no seu gerenciador de senhas e `privada-2.txt` **offline, em outro lugar físico**. **Nenhuma privada vai para o servidor.** Perder todas = perder todos os backups, sem recuperação.
4. Para o armazenamento, use credencial só de **escrita** e configure no provedor a regra de ciclo de vida (o provedor ainda não foi escolhido).

## Backup
Automático: o serviço `backup` roda todo dia às 03:17 UTC e guarda 14 dias (`BACKUP_RETENCAO_DIAS`). Para rodar um agora: `dc run --rm backup bash scripts/backup.sh`. Para listar: `dc run --rm backup rclone lsf destino:$BACKUP_S3_BUCKET/polis/`.

## Restaurar (teste de restauração: faça o primeiro ANTES de abrir ao público)
Num banco **novo**, sem tocar no que está em uso:
```bash
dc run --rm -v /caminho/privada-1.txt:/chaves/privada.txt:ro -e AGE_IDENTITY=/chaves/privada.txt \
  backup bash scripts/restaurar.sh 2026-11-12T031700Z.dump.age polis_teste
```
Confira as contagens (`dc exec db psql -U polis -d polis_teste -c '...'`) e depois apague o banco de teste. O script decifra antes de criar qualquer banco e recusa um banco que já existe.

Para recuperar de um desastre **no banco em uso**: pare `web`, `agendador` e `backup` (`dc stop web agendador backup`), rode o mesmo comando com o banco `polis` e o último argumento `--substituir` (apaga o atual). **Antes de subir o `web`**, reaplique as lápides da retirada pela fonte (ADR 0005, 0026): `dc run --rm web python manage.py apply_tombstones` (idempotente; o backup pode trazer de volta dado que a fonte já retirou). Só então `dc up -d --wait`.

## Retiradas seguradas pelo disjuntor (ADR 0026)
Quando uma carga do TSE faz sumir mais que `max(20, 1%)` candidaturas, a normalização é recusada (`collect_due` sai com erro; o bruto fica; nada é apagado). Antes de liberar, **confira que o arquivo da fonte não está incompleto** (compare as contagens da última carga com a anterior no admin). Se a retirada é legítima: `dc run --rm web python manage.py normalize_tse --aceitar-retiradas`. **Apaga dado pessoal sem volta.** Um `--aceitar-retiradas` que dá certo limpa a coluna "última normalização" do admin, e o aviso de normalização deixa de valer (o alerta manda "RECUPERADO" na próxima passada, se a coleta não falhou). Se o comando recusar, a coluna continua com a recusa que o agendador gravou.

## Carga do TSE recusada por linha inválida ou conflito (não é o disjuntor)
**Como reconhecer:** o alerta "Normalização falhou" de `tse/consulta-cand-2026` termina com "Enquanto isso, nenhuma retirada pedida pela fonte é efetivada." A frase sai em **três** casos, que se distinguem pela mensagem entre parênteses (a mesma da coluna "última normalização" do admin):
- "linhas inválidas" ou "dados conflitantes entre linhas do bruto": **esta seção**.
- "candidaturas sumiram do arquivo": o disjuntor (`RetirementsHeld`); siga a seção "Retiradas seguradas pelo disjuntor", acima.
- "Falha inesperada na normalização": erro que não é recusa. O log do `agendador` (`dc logs agendador`) traz a linha "normalização falhou de forma inesperada (NomeDaClasse)": o nome da classe da exceção (uma classe de banco, como `IntegrityError` ou `OperationalError`, aponta para o banco; outra, para o código), **sem a mensagem**, de propósito: a mensagem de um erro do banco cita valores de linha. O `normalize_tse` também troca a causa pela mensagem genérica. Passo a passo: confira `dc ps` e o banco (`db` saudável, disco, conexões); rode `dc run --rm web python manage.py normalize_tse` uma vez (pode ter sido transitório); se persistir, reproduza num shell na máquina do dono sabendo que a mensagem do erro pode citar valores de linha.

Nos dois primeiros casos (linha inválida/conflito e disjuntor) a mensagem gravada é cortada em 300 caracteres; a completa sai de `dc run --rm web python manage.py normalize_tse` (sem rede; ao recusar não grava nem apaga nada).

**Quando a coleta também falhou:** a situação é "Última coleta falhou" (ela vence "Normalização falhou", `freshness.py`) e o aviso mostra o rótulo do erro da coleta, **sem** a mensagem da recusa. Se a recusa anterior ainda está aberta, o aviso termina com a mesma frase ("nenhuma retirada pedida pela fonte é efetivada") e as retiradas seguem paradas. Nesse caso **não espere a coleta**: a mensagem da recusa não vem no aviso, então leia já a coluna "última normalização" do admin e siga a seção que ela indica (linha inválida ou conflito: esta; "candidaturas sumiram do arquivo": a do disjuntor, cujo `normalize_tse --aceitar-retiradas` roda sem rede e destrava na hora; falha inesperada: o passo a passo do terceiro caso, acima). Só o caso de linha inválida ou conflito depende de um arquivo novo da fonte; o erro da coleta (entre parênteses) é um problema à parte. **Quando a frase é confiável:** um `normalize_tse` à mão que dá certo (por exemplo `--aceitar-retiradas`) efetiva as retiradas **e limpa** a "última normalização" (item 3 de "O que fazer"), então a frase some do aviso na próxima passada. Se ela ainda aparece, a última tentativa (do agendador ou à mão) foi uma recusa ou uma falha, e as retiradas seguem paradas: um `normalize_tse` que recusa ou falha não mexe na coluna.

**O que significa:** a normalização lê e valida a carga inteira (`_collect`) antes de gravar qualquer coisa (`_write`, que é quem aplica as retiradas). Uma linha inválida ou um conflito recusam tudo: nem candidatura nova nem retirada é efetivada, então o dado pessoal que a fonte tenha pedido para retirar **continua publicado** até a carga passar. Enquanto o bruto do dia estiver nesse estado, o agendador retenta a cada coleta bem-sucedida do conjunto (1 vez por dia, também quando o arquivo veio igual) e o alerta repete a cada 24 h.

**`--aceitar-retiradas` não destrava isto:** ele só liberta o disjuntor (`retirement.plan`), que roda depois da validação. `normalize_tse` à mão faz a mesma validação e recusa do mesmo jeito; não há atalho manual.

**O que fazer:**
1. Leia a mensagem (só nomes, tipos e contagens, nunca valores). Em "linhas inválidas" ela lista as **colunas** com a quantidade de linhas ruins (`colunas: NR_TURNO (3)`). Em "dados conflitantes" ela lista o **tipo do conflito** com a contagem (`eleições`, `pessoas`, `candidaturas`), sem coluna. Confira o arquivo da fonte no portal do TSE: formato mudou, coluna nova ou vazia, valor fora do esperado, cópias da mesma candidatura que divergem.
2. Se o arquivo está errado, espere a fonte publicar um corrigido: a coleta que o baixa já o normaliza (`scheduling._handle` chama `_normalize` depois de coleta bem-sucedida), sem passo manual. Para não esperar o dia, force a coleta (seção "Forçar uma coleta"). `normalize_tse` não ajuda aqui: ele lê a mesma carga mais recente e recusa igual.
3. Se o arquivo está certo e o parser é que não o aceita (`apps/elections/tse.py`), a correção é um PR no parser. Depois de implantado, `normalize_tse` à mão efetiva as retiradas paradas, com dois cuidados:
   - `normalize_tse` bem-sucedido **limpa** a "última normalização" do admin e grava a hora (recusa ou falha inesperada não mexem nela; os outros comandos `normalize_*`, da Câmara e do Senado, fazem o mesmo nos conjuntos que normalizam): o aviso ("Normalização falhou", ou "Última coleta falhou" com a frase, se a coleta também falhou) deixa de valer: se a coleta não falhou, o alerta manda "RECUPERADO" na próxima passada; se falhou, o aviso segue "Última coleta falhou", agora sem a frase. Se ele recusar de novo, a coluna continua com a recusa que o agendador gravou, e a mensagem nova sai só no terminal.
   - As retiradas acumuladas podem passar do disjuntor `max(20, 1%)` e a carga ser recusada de novo, agora com "candidaturas sumiram do arquivo". Nesse caso siga a seção do disjuntor, conferindo o arquivo antes de `--aceitar-retiradas`.

## Alerta ativo (Sessão 76)
O `collect_due` (rodado a cada minuto pelo `agendador`) avisa por webhook quando uma fonte **entra** em "Atrasado", "Última coleta falhou" ou "Normalização falhou", repete **1 vez por dia** enquanto continuar ruim e avisa a **recuperação**. Uma mensagem por volta, com todos os conjuntos que precisam de aviso.
1. Escolha um webhook que aceite **POST de texto puro** (por exemplo um tópico do ntfy, que pode ser auto-hospedado) e ponha a URL **https** em `ALERT_WEBHOOK_URL` no `.env`. A URL costuma carregar o segredo: trate como senha. Vazia, o alerta fica desligado; inválida (não https), o Django recusa subir.
2. `dc up -d agendador` para o serviço pegar a variável. Só o `agendador` a recebe.
3. Para testar (ainda **não exercido** num servidor real): aponte um conjunto para uma URL inválida no admin, force a coleta (seção "Forçar uma coleta"), espere uma volta e veja o aviso chegar; depois restaure a URL e veja o "RECUPERADO".
A mensagem leva só `fonte/conjunto`, a situação e o código de erro ou a mensagem da recusa (só colunas e contagens). Se o webhook estiver fora do ar, o aviso **não se perde**: o estado só é gravado depois de o envio dar certo e a volta seguinte tenta de novo (uma requisição por minuto).
**O que este alerta não vê:** backup que falhou (só o healthcheck do contêiner), e o servidor, o Docker ou o próprio agendador parados (ninguém roda o envio). Para o servidor caído é preciso um serviço **externo** que espere um batimento e avise quando ele parar (*dead man's switch*).

## Não existe ainda
Alerta do backup e do servidor caído (o alerta ativo só cobre as fontes; o erro de normalização só é visto do agendador, não da normalização manual `normalize_*`), domínio com certificado público, HSTS (`DJANGO_HSTS_SECONDS`), provedor do VPS e do armazenamento, medição do tempo de restauração com o tamanho real do banco (RTO de 24 h), lápide para o deputado da Câmara (ADR 0026).
