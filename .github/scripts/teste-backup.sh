#!/usr/bin/env bash
# MEDICAO 3 (PR descartavel `mut/medicao-backup-trap`, NAO MESCLAR; P-25): um `trap` no laco do
# backup que repassa TERM e ESPERA tira o multipart aberto do `stop`? Substitui o teste normal so
# neste PR. O S3 do CI e `rclone serve s3` em disco, nao um S3 de verdade: vale para o cliente
# rclone contra ele. Cada cenario recria o `s3` (o disco e do conteiner), porque o `rclone purge`
# nao aborta multipart e o residuo acumulava entre cenarios na medicao anterior.
# Sempre sai com 0: o que importa e o que ele imprime. Nenhuma lista e cortada por `head`.
set -uo pipefail

dc() { docker compose "$@"; }
no_backup() { dc run --rm -T --no-deps backup "$@"; }
PREFIX="${BACKUP_S3_BUCKET}/polis"

mkdir -p "$RUNNER_TEMP/chaves"
s3_limpo() {
  dc rm -sf s3 >/dev/null 2>&1
  dc up -d --no-deps s3 >/dev/null 2>&1
  for _ in $(seq 1 30); do
    no_backup rclone lsd "destino:${BACKUP_S3_BUCKET}" >/dev/null 2>&1 && return 0
    no_backup rclone mkdir "destino:${BACKUP_S3_BUCKET}" 2>/dev/null
    sleep 2
  done
  echo "ERRO DE MEDICAO: s3 nao respondeu"
}
s3_limpo
PUB=$(no_backup age-keygen 2>/dev/null | grep -o 'age1[a-z0-9]*' | head -1)
echo "chave publica gerada: ${PUB:0:8}..."
export BACKUP_AGE_RECIPIENTS="$PUB"

contar() {
  local temp mp
  temp=$(dc exec -T s3 find /tmp/dados -name '.rclone_temp_multipart_*' | wc -l)
  mp=$(no_backup rclone backend list-multipart-uploads "destino:${BACKUP_S3_BUCKET}" 2>/dev/null | grep -c '"Key"')
  echo "CONTAGEM [$1] temporarios_em_disco=${temp} multipart_listados=${mp}"
}

listar() {
  echo "--- [$1] rclone lsf do prefixo:"
  no_backup rclone lsf "destino:$PREFIX/" 2>&1 | sed 's/^/    /'
  echo "--- [$1] arquivos no disco do s3 (/tmp/dados):"
  dc exec -T s3 find /tmp/dados -type f -printf '    %p %s bytes\n' 2>&1
  echo "--- [$1] multipart incompleto (backend list-multipart-uploads, lista inteira):"
  no_backup rclone backend list-multipart-uploads "destino:${BACKUP_S3_BUCKET}" 2>&1 | sed 's/^/    /'
  contar "$1"
}

procs() {
  dc exec -T backup sh -c 'for p in /proc/[0-9]*; do printf "    %s %s\n" "${p#/proc/}" "$(tr "\0" " " < $p/cmdline)"; done' 2>&1
}

# cenario <rotulo> <bytes> <arquivo do laco> <variante do trap, ou vazio>
cenario() {
  local rotulo="$1" bytes="$2" arq="$3" var="$4" id ini dur codigo
  echo "=================== $rotulo: pg_dump falso cospe $bytes bytes e dorme; laco $arq variante [${var}]"
  s3_limpo
  export PG_DUMP_LENTO_BYTES="$bytes" LACO_ARQ="$arq" LACO_TRAP="$var"
  dc up -d --no-deps backup
  sleep 20
  echo "--- processos antes do stop:"; procs
  listar "$rotulo antes do stop"
  id=$(dc ps -q backup)
  ini=$(date +%s.%N)
  dc stop backup
  dur=$(echo "$(date +%s.%N) - $ini" | awk '{printf "%.1f", $1 - $3}')
  codigo=$(docker inspect -f '{{.State.ExitCode}}' "$id")
  echo "RESULTADO [$rotulo] stop levou ${dur} s, codigo de saida ${codigo}"
  echo "--- log do backup:"
  dc logs --no-color backup 2>&1 | sed 's/^/    /'
  listar "$rotulo depois do stop"
  dc rm -sf backup >/dev/null 2>&1
}

for b in 1048576 33554432; do
  cenario "V0 sem trap (controle)" "$b" ./scripts/backup-laco.sh ""
  cenario "V1 trap so no rclone, espera" "$b" ./.github/ci/laco-trap.sh rclone
  cenario "V2 trap em todos, espera" "$b" ./.github/ci/laco-trap.sh todos
  cenario "V3 trap em todos, sem espera" "$b" ./.github/ci/laco-trap.sh semespera
done
exit 0
