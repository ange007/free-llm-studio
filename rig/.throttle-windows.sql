with t as (
  select case when "startTime" >= (now() at time zone 'UTC') - interval '15 minutes'
              then 'after (15 min)' else 'before (2 h prior)' end as win,
         coalesce(custom_llm_provider, 'none') as provider,
         status,
         coalesce(metadata->'error_information'->>'error_code', '') as code
    from "LiteLLM_SpendLogs"
   where "startTime" >= (now() at time zone 'UTC') - interval '135 minutes'
     and ("startTime" >= (now() at time zone 'UTC') - interval '15 minutes'
          or "startTime" <  (now() at time zone 'UTC') - interval '15 minutes')
     and coalesce(metadata->>'user_api_key_alias', '') <> 'litellm-internal-health-check'
)
select win,
       provider,
       count(*) as calls,
       count(*) filter (where status <> 'success') as failed,
       count(*) filter (where code = '429') as throttled,
       round(100.0 * count(*) filter (where code = '429') / greatest(count(*), 1), 1) as pct_429
  from t
 group by 1, 2
having count(*) > 5
 order by 1 desc, 5 desc;
