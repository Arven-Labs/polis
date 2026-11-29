#!/usr/bin/env bash
# Agendador da coleta (ADR 0023, 0024): chama `collect_due` a cada minuto e grava um batimento.
# O minuto sorteado do ADR 0008 só vale com disparo a cada minuto; por isso um laço, alinhado ao
# começo do minuto. Erro do comando não derruba o laço (o `collect_due` sai com erro quando uma
# normalização é recusada, e a coleta seguinte tem de continuar).
#
# Variáveis (só para teste; em produção valem os padrões):
#   AGENDADOR_COMANDO    comando chamado a cada volta (padrão: python manage.py collect_due)
#   AGENDADOR_VOLTAS     para depois de N voltas (padrão: 0 = não para nunca)
#   AGENDADOR_ESPERA     segundos entre voltas (padrão: o que falta para o próximo minuto)
#   AGENDADOR_BATIMENTO  arquivo tocado ao fim de cada volta (padrão: /tmp/batimento)
#   AGENDADOR_PULSO      segundos entre batimentos enquanto o comando roda (padrão: 30)
#   AGENDADOR_TETO       segundos de comando rodando em que o pulso para (padrão: 1800)
#
# Por que o pulso: uma coleta pode passar de 3 minutos (informes do Senado: 3 min 31 s) e o
# healthcheck exige um batimento de menos de 3. Sem o pulso o agendador, saudável, ficava
# `unhealthy` no meio da coleta. O pulso NÃO prova que o comando termina: por isso o teto. Passado
# o teto o pulso para, o batimento envelhece e o healthcheck acusa o comando pendurado (nada é
# morto; só deixa de ser mascarado). O batimento do fim da volta continua valendo.
set -u

comando=${AGENDADOR_COMANDO:-python manage.py collect_due}
voltas=${AGENDADOR_VOLTAS:-0}
batimento=${AGENDADOR_BATIMENTO:-/tmp/batimento}
pulso=${AGENDADOR_PULSO:-30}
teto=${AGENDADOR_TETO:-1800}
feitas=0

while :; do
  # shellcheck disable=SC2086  # o comando é uma linha simples, dividida de propósito
  $comando &
  filho=$!
  inicio=$SECONDS
  while kill -0 "$filho" 2>/dev/null; do
    decorrido=$((SECONDS - inicio))
    if [ "$decorrido" -lt "$teto" ] && [ $((decorrido % pulso)) -eq 0 ]; then
      touch "$batimento"
    fi
    sleep 1
  done
  # `wait` devolve o código do filho; o `$?` do braço do `||` é o dele.
  wait "$filho" >/dev/null 2>&1
  [ $? -eq 0 ] || echo "agendador: o comando terminou com erro (código $?)" >&2
  touch "$batimento"
  feitas=$((feitas + 1))
  if [ "$voltas" -gt 0 ] && [ "$feitas" -ge "$voltas" ]; then
    break
  fi
  sleep "${AGENDADOR_ESPERA:-$((60 - 10#$(date +%S)))}"
done
