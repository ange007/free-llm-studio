-- rig/rig-split-report.sql - the gateway's own token count per room and caller (`room`: the room's agent, `subagent`: its sub-agents, billed to the
-- room's key by rig-tools/canvas_ui_tool.py), for `rig/rig-split-report --tokens`. Read-only; runs on LXC 104 (the gateway's database):
--     ssh root@192.168.1.152 "pct exec 104 -- su - postgres -c 'psql -d litellm -At -F , -v days=16'" < rig/rig-split-report.sql > /tmp/room-tokens.csv
-- Columns: room (the conversation id), caller, prompt tokens, completion tokens, calls. `days` should cover the report's window plus the rooms' lifetime.
select metadata->'spend_logs_metadata'->>'room',
       coalesce(metadata->'spend_logs_metadata'->>'caller', ''),
       coalesce(sum(prompt_tokens), 0),
       coalesce(sum(completion_tokens), 0),
       count(*)
from "LiteLLM_SpendLogs"
where "startTime" >= now() - (:'days' || ' days')::interval
  and metadata->'spend_logs_metadata'->>'room' is not null
group by 1, 2;
