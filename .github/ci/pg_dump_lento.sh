#!/usr/bin/env bash
# Só para o teste de `stop` no meio do backup (`teste-backup.sh`, seção 8): um `pg_dump` falso que
# cospe N bytes e depois dorme, para o backup ficar parado com o envio aberto. Entra no lugar do
# `pg_dump` só pelo override `compose.backup-lento.yaml`; as outras seções usam o `pg_dump` real.
# Com `PG_DUMP_LENTO_TERM=lento` (seção 9), ao receber TERM ele leva 2 s para terminar, grava
# `/tmp/limpou` e sai: é o que só uma espera do `trap` do laço (`backup-laco.sh`) deixa acontecer
# antes de o contêiner acabar. O `sleep` roda em segundo plano com `wait` para o bash tratar o TERM.
if [ "${PG_DUMP_LENTO_TERM:-}" = lento ]; then
  trap 'sleep 2; touch /tmp/limpou; exit 0' TERM
  head -c "${PG_DUMP_LENTO_BYTES:-33554432}" /dev/urandom
  sleep 600 &
  wait $!
  exit 0
fi
head -c "${PG_DUMP_LENTO_BYTES:-33554432}" /dev/urandom
sleep 600
