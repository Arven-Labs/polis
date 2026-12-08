#!/usr/bin/env bash
# MEDICAO (PR descartavel, nao mesclar): pg_dump falso que cospe N bytes e depois dorme,
# para o backup ser cortado por um stop com o dump no meio.
head -c "${PG_DUMP_LENTO_BYTES:-1048576}" /dev/urandom
sleep 600
