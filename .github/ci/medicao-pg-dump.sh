#!/usr/bin/env bash
# MEDIÇÃO DESCARTÁVEL (P-25, Sessão 237; PR mut/medicao-p25-pg-dump, NÃO MESCLAR).
# Mede, com o `pg_dump` real da imagem de backup (postgres:18), o que o comentário de
# `teste-backup.sh` (seção 8) e a Sessão 184 deixaram como hipótese: "um `pg_dump` real morreria
# por SIGPIPE". Também mede a saída de um `pg_dump` real que recebe TERM direto (o desenho do
# `trap` de `backup-laco.sh` desde a Sessão 185), bloqueado escrevendo num cano sem leitor.
# Só mede; nenhum `set -e` (o script precisa ver os códigos de saída das pipelines).
set -u

echo "MEDICAO_PG_DUMP versao=$(pg_dump --version | tr ' ' '_')"
psql -q -v ON_ERROR_STOP=1 -c \
  "DROP TABLE IF EXISTS medicao_pg_dump; CREATE TABLE medicao_pg_dump AS SELECT md5(g::text) AS a, md5((g || 'x')::text) AS b FROM generate_series(1, 50000) g;" \
  -c "SELECT count(*) AS linhas FROM medicao_pg_dump;"

ini=$(date +%s%3N)
tamanho=$(pg_dump --format=custom --no-owner | wc -c)
echo "MEDICAO_PG_DUMP tamanho_dump_bytes=${tamanho} ms=$(( $(date +%s%3N) - ini ))"

# 1) consumidor fecha o cano depois de 1 byte (pg_dump puro)
ini=$(date +%s%3N)
pg_dump --format=custom --no-owner | head -c 1 >/dev/null
st=("${PIPESTATUS[@]}")
echo "MEDICAO_PG_DUMP pipeline_pg_dump_head: pg_dump=${st[0]} head=${st[1]} ms=$(( $(date +%s%3N) - ini ))"

# 2) cadeia com o `age` real no meio: pg_dump | age | head (fecha o cano no fim)
age-keygen -o /tmp/medicao-age.key 2>/dev/null
pub=$(age-keygen -y /tmp/medicao-age.key)
ini=$(date +%s%3N)
pg_dump --format=custom --no-owner | age -r "$pub" | head -c 1 >/dev/null
st=("${PIPESTATUS[@]}")
echo "MEDICAO_PG_DUMP pipeline_pg_dump_age_head: pg_dump=${st[0]} age=${st[1]} head=${st[2]} ms=$(( $(date +%s%3N) - ini ))"

# 3) pg_dump bloqueado escrevendo num cano sem leitor recebe TERM direto
fifo=$(mktemp -u /tmp/medicao-fifo.XXXXXX)
mkfifo "$fifo"
( sleep 30 < "$fifo" ) &
leitor=$!
pg_dump --format=custom --no-owner > "$fifo" 2>/dev/null &
dump=$!
sleep 0.3
bloqueado=nao
kill -0 "$dump" 2>/dev/null && bloqueado=sim
ini=$(date +%s%3N)
kill -TERM "$dump" 2>/dev/null
wait "$dump" 2>/dev/null
codigo=$?
ms=$(( $(date +%s%3N) - ini ))
kill -TERM "$leitor" 2>/dev/null
wait "$leitor" 2>/dev/null || true
rm -f "$fifo"
echo "MEDICAO_PG_DUMP pg_dump_com_TERM_direto: codigo=${codigo} ms=${ms} bloqueado_antes=${bloqueado}"

psql -q -v ON_ERROR_STOP=1 -c "DROP TABLE IF EXISTS medicao_pg_dump;" >/dev/null
