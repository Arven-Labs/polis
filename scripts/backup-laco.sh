#!/usr/bin/env bash
# Laço diário do backup (ADR 0025), no molde do agendador da coleta: dorme até 03:17 UTC, roda
# o backup, repete. Erro do comando não derruba o laço. O batimento só é renovado quando o
# backup TERMINA COM SUCESSO: se ele parar de funcionar, o healthcheck do serviço acusa.
#
# Variáveis (só para teste; em produção valem os padrões):
#   BACKUP_COMANDO     comando de cada volta (padrão: bash scripts/backup.sh)
#   BACKUP_VOLTAS      para depois de N voltas (padrão: 0 = não para nunca)
#   BACKUP_ESPERA      segundos antes de cada volta (padrão: até o próximo 03:17 UTC)
#   BACKUP_BATIMENTO   arquivo tocado após cada sucesso (padrão: /tmp/batimento)
set -u

comando=${BACKUP_COMANDO:-bash scripts/backup.sh}
voltas=${BACKUP_VOLTAS:-0}
batimento=${BACKUP_BATIMENTO:-/tmp/batimento}
feitas=0

# Sem isto o healthcheck acusaria falha logo na subida, antes da primeira volta.
[ -f "$batimento" ] || touch "$batimento"

espera_ate_o_horario() {
  local agora alvo
  agora=$(date -u +%s)
  alvo=$(date -u -d "today 03:17" +%s)
  [ "$alvo" -gt "$agora" ] || alvo=$(date -u -d "tomorrow 03:17" +%s)
  echo $((alvo - agora))
}

# PIDs dos filhos diretos de $1, lidos de /proc (campo 4 do `stat`, depois do último ")" do nome).
filhos_de() {
  local alvo=$1 arq resto pid campos
  for arq in /proc/[0-9]*/stat; do
    read -r resto <"$arq" 2>/dev/null || continue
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

# `docker stop` manda TERM só a este processo. Sem repassá-lo, o `rclone` do backup não ouve o
# sinal, o contêiner acaba e o upload multipart fica aberto no S3 (P-25). Repassa TERM a todos os
# descendentes (`pg_dump`, `age`, `rclone`) e espera até 8 s, abaixo dos 10 s do `stop`, que
# sumam: o `rclone` aborta o multipart ao receber TERM. Sai com 143, como antes de haver `trap`.
parar() {
  trap '' TERM INT
  local alvos p vivos fim
  alvos=$(descendentes $$)
  # Do último PID para o primeiro: o `rclone` (fim do pipeline) ouve antes de o `pg_dump` fechar o
  # pipe e deixar um `.parcial` truncado completo. Limite: a varredura não é atômica, e um filho
  # criado depois dela (um `stop` no 1º milissegundo do backup) não leva o sinal.
  for p in $(printf '%s\n' $alvos | tac); do kill -TERM "$p" 2>/dev/null; done
  fim=$(($(date +%s) + 8))
  while [ "$(date +%s)" -lt "$fim" ]; do
    vivos=0
    for p in $alvos; do [ -d "/proc/$p" ] && vivos=$((vivos + 1)); done
    [ "$vivos" -eq 0 ] && vivos=0
    sleep 0.2
  done
  exit 143
}
trap parar TERM INT

# `sleep` e o comando rodam em segundo plano com `wait`: o bash só trata um sinal quando o comando
# em primeiro plano termina, e o `wait` é interrompido por ele.
while :; do
  sleep "${BACKUP_ESPERA:-$(espera_ate_o_horario)}" &
  wait $!
  # shellcheck disable=SC2086  # o comando é uma linha simples, dividida de propósito
  $comando &
  if wait $!; then
    touch "$batimento"
  else
    echo "backup-laco: o comando terminou com erro (código $?)" >&2
  fi
  feitas=$((feitas + 1))
  if [ "$voltas" -gt 0 ] && [ "$feitas" -ge "$voltas" ]; then
    break
  fi
done
