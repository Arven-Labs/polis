#!/usr/bin/env bash
# Só para o teste de `stop` no meio do backup (`teste-backup.sh`, seção 8): um `pg_dump` falso que
# cospe N bytes e depois dorme, para o backup ficar parado com o envio aberto. Entra no lugar do
# `pg_dump` só pelo override `compose.backup-lento.yaml`; as outras seções usam o `pg_dump` real.
head -c "${PG_DUMP_LENTO_BYTES:-33554432}" /dev/urandom
sleep 600
