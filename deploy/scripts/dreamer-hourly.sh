#!/bin/bash
# Liga o Dreamer de uma tarefa do ARTEX para uma passagem e desliga em seguida.
# Rodado de hora em hora pelo timer artex-dreamer-hourly. Espelha o SQL de
# SaveDreamerSettings (enabled + revision+1 + lease limpo).
set -u
TASK="${1:-4}"
LOG=/var/log/artex-dreamer-hourly.log
q() { docker exec artex-postgres-1 psql -U artex -d artex -At -F '|' -c "$1" < /dev/null; }
log() { echo "$(date -u +%FT%TZ) tarefa=$TASK $*" | tee -a "$LOG"; }
case "$TASK" in ''|*[!0-9]*) log "id de tarefa invalido"; exit 1;; esac

st=$(q "select status || ':' || paused from tasks where id=$TASK and deleted_at is null and archived_at is null")
case "$st" in
  ''|done:*|failed:*|timeout:*) log "tarefa encerrada ou inexistente ($st); nada a fazer"; exit 0;;
  *:t) log "tarefa pausada; nada a fazer"; exit 0;;
esac
antes=$(q "select passes_today || '/' || coalesce(budget_day::text,'-') from task_dreamer_state where task_id=$TASK")
q "update task_dreamer_state set enabled=true, revision=revision+1, lease_token='', lease_until=NULL, last_error='', next_at=now() where task_id=$TASK and not enabled" > /dev/null
log "dreamer ligado (passagens antes: $antes)"

for i in $(seq 1 54); do
  sleep 10
  cur=$(q "select passes_today || '/' || coalesce(budget_day::text,'-') || '|' || coalesce(nullif(lease_token,''),'livre') from task_dreamer_state where task_id=$TASK")
  [ "${cur%%|*}" != "$antes" ] && [ "${cur#*|}" = "livre" ] && break
done

q "update task_dreamer_state set enabled=false, revision=revision+1, lease_token='', lease_until=NULL where task_id=$TASK and enabled" > /dev/null
res=$(q "select passes_today || ' passagens hoje, ultima concluida ' || coalesce(last_run_at::timestamp(0)::text,'nunca') || ', erro: ' || coalesce(nullif(last_error,''),'nenhum') from task_dreamer_state where task_id=$TASK")
lotes=$(q "select count(*) from task_dreamer_batches where task_id=$TASK")
log "dreamer desligado: $res; lotes publicados: $lotes"
