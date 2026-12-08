#!/usr/bin/env bash
# MEDICAO (PR descartavel `mut/medicao-backup-stop`, NAO MESCLAR): o que sobra no S3 quando o
# `backup` leva um `stop` com o dump no meio. Substitui o teste normal so neste PR.
# O S3 do CI e `rclone serve s3` em disco, nao um S3 de verdade: o resultado vale para o cliente
# rclone contra ele, nao para o multipart incompleto de um provedor real.
# Sempre sai com 0: o que importa e o que ele imprime.
set -uo pipefail

dc() { docker compose "$@"; }
no_backup() { dc run --rm -T --no-deps backup "$@"; }
PREFIX="${BACKUP_S3_BUCKET}/polis"

mkdir -p "$RUNNER_TEMP/chaves"
for _ in $(seq 1 30); do
  no_backup rclone mkdir "destino:${BACKUP_S3_BUCKET}" 2>/dev/null && break
  sleep 2
done
PUB=$(no_backup age-keygen 2>/dev/null | grep -o 'age1[a-z0-9]*' | head -1)
echo "chave publica gerada: ${PUB:0:8}..."
export BACKUP_AGE_RECIPIENTS="$PUB"

listar() {
  echo "--- [$1] rclone lsf do prefixo:"
  no_backup rclone lsf "destino:$PREFIX/" 2>&1 | sed 's/^/    /'
  echo "--- [$1] arquivos no disco do s3 (/tmp/dados):"
  dc exec -T s3 find /tmp/dados -type f -printf '    %p %s bytes\n' 2>&1
  echo "--- [$1] multipart incompleto (backend list-multipart-uploads):"
  no_backup rclone backend list-multipart-uploads "destino:${BACKUP_S3_BUCKET}" 2>&1 | head -20 | sed 's/^/    /'
}

cenario() {
  local bytes="$1"
  echo "=================== cenario: pg_dump falso cospe $bytes bytes e dorme"
  export PG_DUMP_LENTO_BYTES="$bytes"
  dc up -d --no-deps backup
  sleep 20
  echo "--- processos dentro do backup antes do stop:"
  dc exec -T backup sh -c 'for p in /proc/[0-9]*; do printf "    %s %s\n" "${p#/proc/}" "$(tr "\0" " " < $p/cmdline)"; done' 2>&1
  listar "antes do stop"
  id=$(dc ps -q backup)
  ini=$(date +%s)
  dc stop backup
  dur=$(( $(date +%s) - ini ))
  codigo=$(docker inspect -f '{{.State.ExitCode}}' "$id")
  echo "stop levou ${dur} s, codigo de saida ${codigo}"
  listar "depois do stop"
  dc rm -sf backup >/dev/null 2>&1
  no_backup rclone purge "destino:$PREFIX" >/dev/null 2>&1
}

# --- MEDICAO 2 (P-25): o rclone aborta o multipart quando RECEBE um sinal? (sem o stop do contêiner)
procs() {
  dc exec -T backup sh -c 'for p in /proc/[0-9]*; do printf "    %s %s\n" "${p#/proc/}" "$(tr "\0" " " < $p/cmdline)"; done' 2>&1
}
pid_rclone() {
  dc exec -T backup sh -c 'for p in /proc/[0-9]*; do c=$(tr "\0" " " < $p/cmdline); case "$c" in rclone\ rcat*) echo "${p#/proc/}";; esac; done' 2>&1 | head -1
}

sinal_cenario() {
  local rotulo="$1" bytes="$2" alvo="$3" sinal="$4"
  echo "=================== $rotulo: pg_dump falso cospe $bytes bytes e dorme; sinal $sinal para $alvo"
  export PG_DUMP_LENTO_BYTES="$bytes"
  dc up -d --no-deps backup
  sleep 20
  echo "--- processos antes do sinal:"; procs
  listar "$rotulo antes do sinal"
  local rc
  rc=$(pid_rclone)
  echo "pid do rclone rcat: [${rc}]"
  if [ -z "$rc" ]; then echo "ERRO DE MEDICAO: nenhum rclone rcat achado"; dc rm -sf backup >/dev/null 2>&1; return; fi
  if [ "$alvo" = rclone ]; then
    dc exec -T backup kill "-$sinal" "$rc"
  else
    dc exec -T backup sh -c "for p in /proc/[0-9]*; do n=\${p#/proc/}; [ \"\$n\" = 1 ] && continue; [ \"\$n\" = \$\$ ] && continue; c=\$(tr '\\0' ' ' < \$p/cmdline); case \"\$c\" in *backup-laco*|*backup.sh*|age\\ *|rclone\\ rcat*|*pg_dump*|sleep\\ *) kill -$sinal \$n 2>/dev/null;; esac; done" 2>&1
  fi
  sleep 5
  echo "--- estado do contêiner 5 s depois do sinal:"
  docker inspect -f '    status={{.State.Status}} exit={{.State.ExitCode}}' "$(dc ps -aq backup)" 2>&1
  echo "--- processos 5 s depois do sinal:"; procs
  echo "--- log do backup nos ultimos 40 s:"
  dc logs --no-color --since 40s backup 2>&1 | sed 's/^/    /' | head -20
  listar "$rotulo depois do sinal"
  dc rm -sf backup >/dev/null 2>&1
  no_backup rclone purge "destino:$PREFIX" >/dev/null 2>&1
}

for b in 1048576 33554432; do
  cenario "$b"
  sinal_cenario "T1 TERM no rclone" "$b" rclone TERM
  sinal_cenario "T2 INT no rclone" "$b" rclone INT
  sinal_cenario "T4 TERM no grupo" "$b" grupo TERM
done
exit 0
