#!/usr/bin/env bash
# Testes do backup cifrado e da restauração (ADR 0011, 0025). Roda SÓ no CI (ADR 0009 do
# workspace), com a pilha de produção no ar e um S3 descartável (`rclone serve s3`).
# Pré-requisitos: COMPOSE_FILE="compose.prod.yaml:.github/ci/compose.backup.yaml", POSTGRES_PASSWORD,
# DJANGO_SECRET_KEY e BACKUP_* no ambiente, `db` e `s3` de pé.
set -euo pipefail

dc() { docker compose "$@"; }
# Roda um comando dentro da imagem de backup, ligada à rede do Compose e sem TTY.
no_backup() { dc run --rm -T --no-deps backup "$@"; }
rclone_s3() { no_backup rclone "$@"; }
# restaurar <a|b> <objeto> <banco> [--substituir]: a chave privada de teste entra por arquivo
# montado em /chaves (`docker compose run` não repassa variáveis do shell sozinho).
restaurar() { local chave="$1"; shift; no_backup env AGE_IDENTITY="/chaves/$chave.txt" bash scripts/restaurar.sh "$@"; }
psql_db() { dc exec -T db psql -U "$POSTGRES_USER" -d "${2:-$POSTGRES_DB}" -tAc "$1"; }
ok() { echo "ok: $*"; }
falha() { echo "::error::$*"; exit 1; }

MARCA="TOTP-CHAVE-DE-TESTE-9f3a1c7e5b2d"
PREFIX="${BACKUP_S3_BUCKET}/polis"

# O diretório das chaves precisa existir ANTES de qualquer contêiner: se não existir, o Docker o
# cria como root ao montar o volume e o runner não consegue gravar nele.
mkdir -p "$RUNNER_TEMP/chaves"

# --- espera o S3 descartável responder e cria o bucket
for _ in $(seq 1 30); do
  rclone_s3 mkdir "destino:${BACKUP_S3_BUCKET}" 2>/dev/null && break
  sleep 2
done
rclone_s3 lsd "destino:" | grep -q "${BACKUP_S3_BUCKET}" || falha "o S3 descartável não respondeu"

# --- chaves age: A (certa) e B (errada), geradas dentro da imagem, sem instalar nada no runner
gerar_chave() { no_backup age-keygen 2>/dev/null; }
CHAVE_A=$(gerar_chave); CHAVE_B=$(gerar_chave)
PUB_A=$(grep -o 'age1[a-z0-9]*' <<<"$CHAVE_A" | head -1)
grep '^AGE-SECRET-KEY' <<<"$CHAVE_A" > "$RUNNER_TEMP/chaves/a.txt"
grep '^AGE-SECRET-KEY' <<<"$CHAVE_B" > "$RUNNER_TEMP/chaves/b.txt"
export BACKUP_AGE_RECIPIENTS="$PUB_A"

# --- dado de origem com marca reconhecível
psql_db "CREATE TABLE IF NOT EXISTS marca_ci (valor text); TRUNCATE marca_ci; INSERT INTO marca_ci VALUES ('$MARCA');"
ORIGEM_MIGRACOES=$(psql_db "SELECT count(*) FROM django_migrations")
test "$ORIGEM_MIGRACOES" -gt 0 || falha "o banco de origem não tem migrações"

# --- 1. backup gera exatamente um objeto .dump.age
no_backup bash scripts/backup.sh
OBJETOS=$(rclone_s3 lsf "destino:$PREFIX/")
echo "$OBJETOS"
test "$(grep -c '\.dump\.age$' <<<"$OBJETOS")" -eq 1 || falha "esperava 1 objeto .dump.age"
OBJETO=$(grep '\.dump\.age$' <<<"$OBJETOS" | tr -d '\r')
ok "backup gerou $OBJETO"

# --- 2. o objeto não é texto claro
mkdir -p "$RUNNER_TEMP/baixado"
rclone_s3 cat "destino:$PREFIX/$OBJETO" > "$RUNNER_TEMP/baixado/objeto.age"
test -s "$RUNNER_TEMP/baixado/objeto.age" || falha "objeto vazio"
if grep -aq 'PGDMP' "$RUNNER_TEMP/baixado/objeto.age"; then falha "o objeto contém a assinatura PGDMP (sem cifra)"; fi
if grep -aq "$MARCA" "$RUNNER_TEMP/baixado/objeto.age"; then falha "o objeto contém a marca em texto claro"; fi
head -c 22 "$RUNNER_TEMP/baixado/objeto.age" | grep -aq 'age-encryption.org' || falha "o objeto não tem o cabeçalho do age"
ok "objeto cifrado (sem PGDMP, sem a marca)"

# --- 3. chave errada não restaura e não cria banco
if restaurar b "$OBJETO" polis_errado; then
  falha "restaurou com a chave errada"
fi
test "$(psql_db "SELECT count(*) FROM pg_database WHERE datname='polis_errado'")" -eq 0 \
  || falha "a restauração com chave errada deixou um banco"
ok "chave errada recusada"

# --- 4. restaura de verdade num banco novo; origem intacta
restaurar a "$OBJETO" polis_restaurado
test "$(psql_db "SELECT valor FROM marca_ci" polis_restaurado)" = "$MARCA" || falha "marca ausente na restauração"
test "$(psql_db "SELECT count(*) FROM django_migrations" polis_restaurado)" -eq "$ORIGEM_MIGRACOES" \
  || falha "contagem de migrações diferente na restauração"
test "$(psql_db "SELECT count(*) FROM marca_ci")" -eq 1 || falha "o banco em uso foi alterado"
ok "restauração fiel; banco em uso intacto"

# --- 5. não sobrescreve banco existente sem --substituir
if restaurar a "$OBJETO" polis_restaurado; then
  falha "restaurou sobre um banco existente sem --substituir"
fi
if restaurar a "$OBJETO" "$POSTGRES_DB"; then
  falha "restaurou sobre o banco em uso sem --substituir"
fi
ok "banco existente protegido sem --substituir"

# --- 6. poda: só o prefixo polis/, só o mais velho que a retenção
rclone_s3 copyto "destino:$PREFIX/$OBJETO" "destino:$PREFIX/2020-01-01T000000Z.dump.age"
rclone_s3 copyto "destino:$PREFIX/$OBJETO" "destino:${BACKUP_S3_BUCKET}/outro/2020-01-01T000000Z.dump.age"
no_backup bash scripts/backup.sh
DEPOIS=$(rclone_s3 lsf "destino:$PREFIX/")
if grep -q '^2020-01-01' <<<"$DEPOIS"; then falha "a poda não removeu o backup antigo"; fi
grep -q "$OBJETO" <<<"$DEPOIS" || falha "a poda removeu o backup do dia"
rclone_s3 lsf "destino:${BACKUP_S3_BUCKET}/outro/" | grep -q '^2020-01-01' || falha "a poda apagou fora do prefixo polis/"
ok "poda respeita retenção e prefixo"

# --- 7. o laço sobrevive à falha do comando; só o sucesso renova o batimento (é o que faz o
#        healthcheck acusar um backup que parou de funcionar)
no_backup bash -c '
  touch -d "2 days ago" /tmp/b
  BACKUP_COMANDO=false BACKUP_VOLTAS=2 BACKUP_ESPERA=1 BACKUP_BATIMENTO=/tmp/b bash scripts/backup-laco.sh
  test -n "$(find /tmp/b -mmin +1440)"
  BACKUP_COMANDO=true BACKUP_VOLTAS=1 BACKUP_ESPERA=1 BACKUP_BATIMENTO=/tmp/b bash scripts/backup-laco.sh
  test -n "$(find /tmp/b -mmin -1)"'
ok "laço sobrevive a falha, e só o sucesso renova o batimento"

# --- 8. um `stop` no meio do envio não deixa upload multipart aberto (P-25, Sessões 178 a 184)
# O `pg_dump` falso (override `compose.backup-lento.yaml`) cospe 32 MiB e dorme: o `rclone` fica com
# o multipart aberto e um arquivo temporário no disco do S3. Sem o `trap` do laço, o `stop` leva o
# contêiner embora com o upload aberto. O S3 do CI é `rclone serve s3` (não um provedor real) e o
# falso dorme, enquanto um `pg_dump` real morre por SIGPIPE: o teste prova o aborto, não a duração
# do `stop` em produção. Nenhuma contagem passa por `head`.
lento() { COMPOSE_FILE="$COMPOSE_FILE:.github/ci/compose.backup-lento.yaml" docker compose "$@"; }
temporarios_s3() { dc exec -T s3 find /tmp/dados -name '.rclone_temp_multipart_*' | wc -l; }
multiparts_s3() { rclone_s3 backend list-multipart-uploads "destino:${BACKUP_S3_BUCKET}" 2>/dev/null | grep -c '"Key"' || true; }

dc rm -sf s3 >/dev/null 2>&1
dc up -d --wait s3 >/dev/null
for _ in $(seq 1 30); do
  rclone_s3 mkdir "destino:${BACKUP_S3_BUCKET}" 2>/dev/null && break
  sleep 2
done
test "$(multiparts_s3)" -eq 0 || falha "o S3 novo já começa com multipart aberto"

export PG_DUMP_LENTO_BYTES=33554432
lento up -d --no-deps backup
for _ in $(seq 1 60); do
  [ "$(temporarios_s3)" -ge 1 ] && break
  sleep 1
done
ANTES_TEMP=$(temporarios_s3); ANTES_MP=$(multiparts_s3)
echo "antes do stop: temporarios=${ANTES_TEMP} multiparts=${ANTES_MP}"
test "$ANTES_TEMP" -ge 1 || falha "o envio não abriu multipart antes do stop (o teste não exerce o caso)"
test "$ANTES_MP" -ge 1 || falha "o S3 não lista o multipart aberto antes do stop"

ID_BACKUP=$(lento ps -q backup)
INI=$(date +%s)
lento stop backup
DUR=$(( $(date +%s) - INI ))
CODIGO=$(docker inspect -f '{{.State.ExitCode}}' "$ID_BACKUP")
DEPOIS_TEMP=$(temporarios_s3); DEPOIS_MP=$(multiparts_s3)
PARCIAIS=$(rclone_s3 lsf "destino:$PREFIX/" | grep -c 'parcial' || true)
echo "depois do stop: ${DUR} s, codigo ${CODIGO}, temporarios=${DEPOIS_TEMP} multiparts=${DEPOIS_MP} parciais=${PARCIAIS}"
lento rm -sf backup >/dev/null 2>&1
test "$CODIGO" -eq 143 || falha "o stop no meio do envio terminou com código $CODIGO (esperava 143)"
test "$DUR" -lt 8 || falha "o stop no meio do envio levou ${DUR} s (esperava menos de 8)"
test "$DEPOIS_TEMP" -eq 0 || falha "sobrou arquivo temporário de multipart no S3 depois do stop"
test "$DEPOIS_MP" -eq 0 || falha "sobrou upload multipart aberto no S3 depois do stop"
test "$PARCIAIS" -eq 0 || falha "sobrou objeto .parcial depois do stop"
ok "stop no meio do envio: 143 em ${DUR} s, sem multipart aberto"

# --- 9. o `trap` ESPERA um descendente lento terminar (espera de `backup-laco.sh:61`)
# Na seção 8 o `pg_dump` falso morre na hora ao TERM, então "esperar" e "sair logo" dão o mesmo S3
# limpo e a mutação "sem a espera" sobrevivia (Sessão 185, M6). Aqui o falso (`PG_DUMP_LENTO_TERM=
# lento`) leva 2 s para terminar e só então grava `/tmp/limpou`. Com a espera a marca existe depois
# do `stop`; sem ela o laço sai antes, o `docker-init` também, e o kernel derruba o falso sem a
# marca. O QUE PROVA: o laço espera um descendente de ~2 s e sai quando ele termina. O QUE NÃO
# PROVA: o teto de 8 s (nenhum descendente aqui vive mais que isso); o teto é a seção 10. O
# `DUR < 8` aqui e o passo ocioso do `compose.yml` só dizem que um descendente que obedece ao TERM
# não atrasa o `stop`.
# Caracterização: passa sobre o código atual; a prova são as mutações.
export PG_DUMP_LENTO_TERM=lento
lento up -d --no-deps backup
for _ in $(seq 1 60); do
  [ "$(temporarios_s3)" -ge 1 ] && break
  sleep 1
done
ANTES_TEMP=$(temporarios_s3)
echo "seção 9, antes do stop: temporarios=${ANTES_TEMP}"
test "$ANTES_TEMP" -ge 1 || falha "seção 9: o envio não abriu multipart antes do stop (o teste não exerce o caso)"
lento exec -T backup test ! -e /tmp/limpou || falha "seção 9: a marca /tmp/limpou já existia antes do stop"
ID_BACKUP=$(lento ps -q backup)
INI=$(date +%s)
lento stop backup
DUR=$(( $(date +%s) - INI ))
CODIGO=$(docker inspect -f '{{.State.ExitCode}}' "$ID_BACKUP")
MARCA_OK=nao
docker cp "$ID_BACKUP:/tmp/limpou" - >/dev/null 2>&1 && MARCA_OK=sim
# Controle positivo do `docker cp` em contêiner parado: um arquivo da imagem (camada do próprio
# contêiner, como `/tmp/limpou`) sempre existe; sem isto, um `cp` que falha por outro motivo
# acusaria "sem espera do trap". O batimento não serve: mora no volume `batimento`, que já
# existia antes do contêiner desta seção e não está na camada que o `cp` lê.
CONTROLE_CP=nao
docker cp "$ID_BACKUP:/app/scripts/backup-laco.sh" - >/dev/null 2>&1 && CONTROLE_CP=sim
DEPOIS_TEMP=$(temporarios_s3); DEPOIS_MP=$(multiparts_s3)
PARCIAIS=$(rclone_s3 lsf "destino:$PREFIX/" | grep -c 'parcial' || true)
echo "seção 9, depois do stop: ${DUR} s, codigo ${CODIGO}, marca=${MARCA_OK} temporarios=${DEPOIS_TEMP} multiparts=${DEPOIS_MP} parciais=${PARCIAIS}"
lento rm -sf backup >/dev/null 2>&1
unset PG_DUMP_LENTO_TERM
test "$CODIGO" -eq 143 || falha "seção 9: o stop terminou com código $CODIGO (esperava 143)"
test "$DUR" -lt 8 || falha "seção 9: o stop levou ${DUR} s (esperava menos de 8)"
test "$CONTROLE_CP" = sim || falha "seção 9: o docker cp não leu um arquivo da imagem do contêiner parado (o controle do docker cp não vale)"
test "$MARCA_OK" = sim || falha "seção 9: o descendente lento não terminou antes de o contêiner acabar (sem espera do trap)"
# S3 limpo antes da seção 10: um temporário/multipart que sobrasse daqui satisfaria a premissa
# `temporarios_s3 >= 1` da seção 10 antes de o envio dela abrir.
test "$DEPOIS_TEMP" -eq 0 || falha "seção 9: sobrou arquivo temporário de multipart no S3 depois do stop"
test "$DEPOIS_MP" -eq 0 || falha "seção 9: sobrou upload multipart aberto no S3 depois do stop"
test "$PARCIAIS" -eq 0 || falha "seção 9: sobrou objeto .parcial depois do stop"
ok "seção 9: o trap esperou o descendente lento (marca gravada, 143 em ${DUR} s)"

# --- 10. o `trap` para no TETO de 8 s quando um descendente ignora TERM (P-25, Sessão 219)
# A seção 9 prova a espera; aqui o falso (`PG_DUMP_LENTO_TERM=surdo`) ignora TERM e nunca sai, então
# a única saída do `trap` é o teto de `backup-laco.sh` (`date +%s`, que trunca, mais a checagem a
# cada 0,2 s: a espera real fica entre 7 e 8,2 s). O `stop` tem de sair com 143 (o `docker-init` sai
# quando o laço sai) antes dos 10 s do `stop_grace_period`, senão o Docker mata com 137. O piso de
# 7000 ms pega um teto curto (`+ 3` na Sessão 218) e uma saída sem espera; o teto de 9500 ms e o
# código 143 pegam um teto acima dos 10 s (`+ 11` e `+ 28` sobem a 137 em ~10 s). LIMITE: prova a
# janela [7000, 9500] ms, não o valor exato — um teto de 7, 9 ou 10 s, dependendo da fração do
# segundo, também cabe. A limpeza do S3 não é conferida aqui (é a seção 8, e a 9 confere antes
# desta). Caracterização: passa sobre o código atual; a prova são as mutações.
export PG_DUMP_LENTO_TERM=surdo
lento up -d --no-deps backup
for _ in $(seq 1 60); do
  [ "$(temporarios_s3)" -ge 1 ] && break
  sleep 1
done
ANTES_TEMP=$(temporarios_s3)
echo "seção 10, antes do stop: temporarios=${ANTES_TEMP}"
test "$ANTES_TEMP" -ge 1 || falha "seção 10: o envio não abriu multipart antes do stop (o teste não exerce o caso)"
ID_BACKUP=$(lento ps -q backup)
INI=$(date +%s%3N)
lento stop backup
DUR=$(( $(date +%s%3N) - INI ))
CODIGO=$(docker inspect -f '{{.State.ExitCode}}' "$ID_BACKUP")
echo "seção 10, depois do stop: ${DUR} ms, codigo ${CODIGO}"
lento rm -sf backup >/dev/null 2>&1
unset PG_DUMP_LENTO_TERM
test "$CODIGO" -eq 143 || falha "seção 10: o stop terminou com código $CODIGO (esperava 143; 137 é o Docker matando depois dos 10 s)"
test "$DUR" -ge 7000 || falha "seção 10: o stop levou ${DUR} ms (esperava esperar o teto de ~8 s, não sair antes de 7000 ms)"
test "$DUR" -le 9500 || falha "seção 10: o stop levou ${DUR} ms (esperava sair antes dos 9500 ms, abaixo dos 10 s do Docker)"
ok "seção 10: o trap parou no teto com descendente surdo (143 em ${DUR} ms)"
