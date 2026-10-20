-- Is `api_base` in the spend log the deployment's own address? Groq deployments carry no api_base in the
-- config, so every groq/ row with an llm7 address is a mis-attribution.
select coalesce(custom_llm_provider, 'none') as provider,
       split_part(coalesce(model, ''), '/', 1) as model_prefix,
       coalesce(nullif(regexp_replace(coalesce(api_base, ''), '^https?://([^/]+).*$', '\1'), ''), 'none') as base_host,
       count(*) as n,
       count(distinct model_id) as deployments
  from "LiteLLM_SpendLogs"
 where "startTime" >= (now() at time zone 'UTC') - interval '24 hours'
 group by 1, 2, 3
 order by 4 desc
 limit 20;
