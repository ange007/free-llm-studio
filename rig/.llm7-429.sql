select coalesce(api_base, 'none') as base,
       model,
       count(*) as calls,
       count(*) filter (where coalesce(metadata->'error_information'->>'error_code', '') = '429') as throttled,
       min(left(coalesce(metadata->'error_information'->>'error_message', ''), 160)) as sample
  from "LiteLLM_SpendLogs"
 where "startTime" >= (now() at time zone 'UTC') - interval '6 hours'
   and coalesce(metadata->>'user_api_key_alias', '') <> 'litellm-internal-health-check'
   and coalesce(custom_llm_provider, '') = 'openai'
 group by 1, 2
 order by 3 desc
 limit 10;
