-- Did the new per-deployment ceilings start refusing requests inside the proxy itself?
-- `RouterRateLimitError` is the router's own pre-call check, not a provider's answer.
select date_trunc('hour', "startTime") as hour_utc,
       coalesce(model_group, 'none') as grp,
       coalesce(metadata->'error_information'->>'error_class', '') as class,
       count(*) as n
  from "LiteLLM_SpendLogs"
 where "startTime" >= (now() at time zone 'UTC') - interval '6 hours'
   and coalesce(metadata->'error_information'->>'error_class', '') like 'Router%'
 group by 1, 2, 3
 order by 1 desc, 4 desc
 limit 20;
