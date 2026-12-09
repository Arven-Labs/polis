#!/usr/bin/env bash
# Só para o CI (`compose.agendador-lento.yaml`): faz de conta que é o `collect_due`. Marca o início,
# dura N segundos e marca o fim. Se receber TERM, grava `recebeu` e sai: o teste usa isso para provar
# que o `agendador` NÃO repassa o sinal (o Python real morre na hora e não tem tratador).
# O `sleep` roda em segundo plano com `wait`, senão o bash só trataria o TERM depois dele.
touch /tmp/inicio
trap 'touch /tmp/recebeu; exit 143' TERM
sleep "${COMANDO_LENTO_SEGUNDOS:-4}" &
wait $!
touch /tmp/fim
