#!/usr/bin/env bash
# MEDICAO (PR descartavel `mut/medicao-backup-trap`, NAO MESCLAR): variantes do laco do backup com
# `trap` para TERM. Copia de scripts/backup-laco.sh, com `sleep` e o comando em segundo plano e
# `wait` (so o `wait` e interrompivel por sinal). A variante vem de LACO_TRAP:
#   rclone  : repassa TERM so ao `rclone` descendente e espera o comando terminar
#   todos   : repassa TERM a todos os descendentes e espera (ate 8 s) que sumam
#   semespera: repassa TERM a todos os descendentes e sai na hora
set -u

comando=${BACKUP_COMANDO:-bash scripts/backup.sh}
voltas=${BACKUP_VOLTAS:-0}
batimento=${BACKUP_BATIMENTO:-/tmp/batimento}
variante=${LACO_TRAP:?defina LACO_TRAP}
feitas=0
filho=0

[ -f "$batimento" ] || touch "$batimento"

espera_ate_o_horario() {
  local agora alvo
  agora=$(date -u +%s)
  alvo=$(date -u -d "today 03:17" +%s)
  [ "$alvo" -gt "$agora" ] || alvo=$(date -u -d "tomorrow 03:17" +%s)
  echo $((alvo - agora))
}

filhos_de() {
  local alvo=$1 f resto pid campos
  for f in /proc/[0-9]*/stat; do
    read -r resto <"$f" 2>/dev/null || continue
    pid=${resto%% *}
    resto=${resto##*) }
    read -ra campos <<<"$resto"
    [ "${campos[1]:-}" = "$alvo" ] && echo "$pid"
  done
}

descendentes() {
  local d
  for d in $(filhos_de "$1"); do
    echo "$d"
    descendentes "$d"
  done
}

log() { echo "laco-trap $(date -u +%T.%N): $*" >&2; }

parar() {
  trap '' TERM INT
  local alvos p comm vivos fim
  alvos=$(descendentes $$)
  log "recebi o sinal; variante=$variante; descendentes: $(for p in $alvos; do printf '%s(%s) ' "$p" "$(cat /proc/$p/comm 2>/dev/null)"; done)"
  case $variante in
    rclone)
      for p in $alvos; do
        comm=$(cat "/proc/$p/comm" 2>/dev/null)
        [ "$comm" = rclone ] && { log "TERM no rclone $p"; kill -TERM "$p" 2>/dev/null; }
      done
      [ "$filho" -gt 0 ] && wait "$filho"
      ;;
    todos | semespera)
      for p in $alvos; do kill -TERM "$p" 2>/dev/null; done
      if [ "$variante" = todos ]; then
        fim=$(($(date +%s) + 8))
        while [ "$(date +%s)" -lt "$fim" ]; do
          vivos=0
          for p in $alvos; do [ -d "/proc/$p" ] && vivos=$((vivos + 1)); done
          [ "$vivos" -eq 0 ] && break
          sleep 0.2
        done
        log "espera terminou com $vivos descendente(s) vivo(s)"
      fi
      ;;
  esac
  log "saindo com 143"
  exit 143
}
trap parar TERM INT

while :; do
  sleep "${BACKUP_ESPERA:-$(espera_ate_o_horario)}" &
  filho=$!
  wait "$filho"
  # shellcheck disable=SC2086
  $comando &
  filho=$!
  if wait "$filho"; then
    touch "$batimento"
  else
    echo "backup-laco: o comando terminou com erro (codigo $?)" >&2
  fi
  filho=0
  feitas=$((feitas + 1))
  if [ "$voltas" -gt 0 ] && [ "$feitas" -ge "$voltas" ]; then
    break
  fi
done
