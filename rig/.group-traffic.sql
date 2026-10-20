select coalesce(model_group, 'none') as grp,
       count(*) as calls,
       round(count(*) / 1440.0, 2) as per_min
  from "LiteLLM_SpendLogs"
 where "startTime" >= (now() at time zone 'UTC') - interval '1 day'
   and coalesce(metadata->>'user_api_key_alias', '') <> 'litellm-internal-health-check'
 group by 1
 order by 2 desc
 limit 30;
