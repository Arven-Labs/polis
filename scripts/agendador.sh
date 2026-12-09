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
filho=

# `docker stop` manda TERM só a este processo. O comando (`collect_due`, Python) não tem tratador de
# TERM e morreria na hora se o recebesse, então o sinal NÃO é repassado: o laço espera até 8 s (abaixo
# dos 10 s do `stop`) o comando terminar sozinho e sai com 143, o mesmo código de antes (P-25).
# Passados os 8 s o laço sai e o contêiner é desmontado, matando o comando: antes do `trap` a coleta
# em andamento morria na hora, sem graça nenhuma. Parado em ocioso (`filho` vazio) sai na hora.
# Limites: um TERM entre o `$comando &` e o `filho=$!` (microssegundos) também sai na hora; só
# `docker stop` (TERM) está provado, e o SIGINT não é capturável se o script nasce de um `&` num
# shell não interativo. A espera conta 40 passos de 0,2 s (8 s no mínimo), não `date +%s`, que
# truncaria em segundos e a deixaria entre 7 s e 8 s.
parar() {
  trap '' TERM INT
  local passo
  [ -n "$filho" ] && kill -TERM "$filho" 2>/dev/null
  for passo in $(seq 40); do
    [ -n "$filho" ] && kill -0 "$filho" 2>/dev/null || break
    sleep 0.2
  done
  exit 143
}
trap parar TERM INT

# Todo `sleep` roda em segundo plano com `wait`: o bash só trata um sinal quando o comando em
# primeiro plano termina, e o `wait` é interrompido por ele. Sem isso o `stop` ocioso esperaria até
# 60 s e acabaria em 137.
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
    sleep 1 &
    wait $!
  done
  # `wait` devolve o código do filho; o `$?` do braço do `||` é o dele.
  wait "$filho" || echo "agendador: o comando terminou com erro (código $?)" >&2
  filho=
  touch "$batimento"
  feitas=$((feitas + 1))
  if [ "$voltas" -gt 0 ] && [ "$feitas" -ge "$voltas" ]; then
    break
  fi
  sleep "${AGENDADOR_ESPERA:-$((60 - 10#$(date +%S)))}" &
  wait $!
done
