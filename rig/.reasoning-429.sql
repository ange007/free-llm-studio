-- What happened to `reasoning` in the last ten minutes: which groups were tried, and how they ended.
select coalesce(model_group, 'none') as grp,
       coalesce(model, '') as model,
       status,
       coalesce(metadata->'error_information'->>'error_class', '') as class,
       coalesce(metadata->'error_information'->>'error_code', '') as code,
       count(*) as n,
       max(to_char("startTime", 'HH24:MI:SS')) as newest_utc
  from "LiteLLM_SpendLogs"
 where "startTime" >= (now() at time zone 'UTC') - interval '10 minutes'
 group by 1, 2, 3, 4, 5
 order by 7 desc
 limit 25;
