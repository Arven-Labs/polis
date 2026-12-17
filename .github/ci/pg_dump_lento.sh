#!/usr/bin/env bash
# Só para os testes de `stop` no meio do backup (`teste-backup.sh`, seções 8, 9 e 10): um `pg_dump` falso que
# cospe N bytes e depois dorme, para o backup ficar parado com o envio aberto. Entra no lugar do
# `pg_dump` só pelo override `compose.backup-lento.yaml`; as outras seções usam o `pg_dump` real.
# Com `PG_DUMP_LENTO_TERM=lento` (seção 9), ao receber TERM ele leva 2 s para terminar, grava
# `/tmp/limpou` e sai: é o que só uma espera do `trap` do laço (`backup-laco.sh`) deixa acontecer
# antes de o contêiner acabar. O `sleep` roda em segundo plano com `wait` para o bash tratar o TERM.
# O `parar` do laço manda TERM ao `sleep 600` (filho daqui) um instante ANTES de mandá-lo a este
# script; se o `wait` voltasse quando o `sleep` morre, o script sairia sem a marca. Por isso o laço:
# só o `trap` encerra (sondado na revisão, 10 de 40 sem marca com 96 µs entre os dois `kill`).
if [ "${PG_DUMP_LENTO_TERM:-}" = lento ]; then
  trap 'sleep 2; touch /tmp/limpou; exit 0' TERM
  head -c "${PG_DUMP_LENTO_BYTES:-33554432}" /dev/urandom
  sleep 600 &
  while :; do
    wait $!
    sleep 600 &
  done
fi
# Com `PG_DUMP_LENTO_TERM=surdo` (seção 10), o falso IGNORA TERM (`trap ''`) e nunca sai sozinho: é
# o descendente que leva o `trap` do laço (`backup-laco.sh`) ao TETO de 8 s. O `SIG_IGN` é herdado
# pelo `sleep`; o laço recria o `sleep` se ele morrer por outro motivo, e o falso continua vivo.
if [ "${PG_DUMP_LENTO_TERM:-}" = surdo ]; then
  trap '' TERM
  head -c "${PG_DUMP_LENTO_BYTES:-33554432}" /dev/urandom
  sleep 600 &
  while :; do
    wait $!
    sleep 600 &
  done
fi
head -c "${PG_DUMP_LENTO_BYTES:-33554432}" /dev/urandom
sleep 600
