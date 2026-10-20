-- How big is a real agent request? The probe must not ask a smaller question than the work asks.
select coalesce(regexp_replace(model_group, '-fb[0-9]+$', ''), 'none') as lane,
       count(*) as calls,
       round(percentile_cont(0.5) within group (order by prompt_tokens)) as p50,
       round(percentile_cont(0.9) within group (order by prompt_tokens)) as p90,
       max(prompt_tokens) as biggest
  from "LiteLLM_SpendLogs"
 where "startTime" >= (now() at time zone 'UTC') - interval '7 days'
   and coalesce(metadata->>'user_api_key_alias', '') <> 'litellm-internal-health-check'
   and prompt_tokens > 2000
   and regexp_replace(coalesce(model_group, ''), '-fb[0-9]+$', '') in ('code', 'plan', 'review', 'reasoning')
 group by 1
 union all
select 'ALL FOUR', count(*),
       round(percentile_cont(0.5) within group (order by prompt_tokens)),
       round(percentile_cont(0.9) within group (order by prompt_tokens)),
       max(prompt_tokens)
  from "LiteLLM_SpendLogs"
 where "startTime" >= (now() at time zone 'UTC') - interval '7 days'
   and coalesce(metadata->>'user_api_key_alias', '') <> 'litellm-internal-health-check'
   and prompt_tokens > 2000
   and regexp_replace(coalesce(model_group, ''), '-fb[0-9]+$', '') in ('code', 'plan', 'review', 'reasoning')
 order by 2 desc;
