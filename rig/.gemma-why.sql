-- Why did a route that refuses everything get called 478 times?
\pset pager off

\echo '=== gemma, hour by hour (last 24 h)'
SELECT date_trunc('hour', "startTime") AS hour,
       count(*) AS calls,
       count(*) FILTER (WHERE status <> 'success') AS failed,
       round((sum(prompt_tokens) / 1e6)::numeric, 2) AS mtok_in
FROM "LiteLLM_SpendLogs"
WHERE model = 'openrouter/google/gemma-4-26b-a4b-it:free'
  AND "startTime" > now() - interval '24 hours'
GROUP BY 1
ORDER BY 1;

\echo ''
\echo '=== which alias asked for it'
SELECT coalesce(nullif(model_group, ''), '?') AS alias,
       count(*) AS calls,
       count(*) FILTER (WHERE status <> 'success') AS failed,
       min("startTime") AS first_call,
       max("startTime") AS last_call
FROM "LiteLLM_SpendLogs"
WHERE model = 'openrouter/google/gemma-4-26b-a4b-it:free'
  AND "startTime" > now() - interval '24 hours'
GROUP BY 1
ORDER BY calls DESC;

\echo ''
\echo '=== the gaps between attempts, to see whether a cooldown was in effect'
WITH tries AS (
  SELECT "startTime",
         lag("startTime") OVER (ORDER BY "startTime") AS previous
  FROM "LiteLLM_SpendLogs"
  WHERE model = 'openrouter/google/gemma-4-26b-a4b-it:free'
    AND status <> 'success'
    AND "startTime" > now() - interval '6 hours'
)
SELECT width_bucket(EXTRACT(EPOCH FROM ("startTime" - previous)), 0, 300, 6) AS bucket,
       count(*) AS attempts,
       round(min(EXTRACT(EPOCH FROM ("startTime" - previous)))::numeric, 1) AS min_gap_s,
       round(max(EXTRACT(EPOCH FROM ("startTime" - previous)))::numeric, 1) AS max_gap_s
FROM tries
WHERE previous IS NOT NULL
GROUP BY 1
ORDER BY 1;

\echo ''
\echo '=== every route that failed more than it worked, last 6 h'
SELECT model,
       count(*) AS calls,
       count(*) FILTER (WHERE status <> 'success') AS failed,
       round((sum(prompt_tokens) / 1e6)::numeric, 2) AS mtok_in
FROM "LiteLLM_SpendLogs"
WHERE "startTime" > now() - interval '6 hours'
GROUP BY 1
HAVING count(*) FILTER (WHERE status <> 'success') * 2 > count(*)
ORDER BY failed DESC
LIMIT 12;
