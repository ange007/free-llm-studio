U=$(grep -oE 'DATABASE_URL=.*' /etc/litellm/.env | cut -d= -f2-)

psql "$U" -tAc "
    SELECT column_name
      FROM information_schema.columns
     WHERE table_name = 'LiteLLM_SpendLogs'
       AND column_name IN ('created_at', 'updated_at')
     ORDER BY column_name;
"

psql "$U" -tAc "
    SELECT pg_size_pretty(pg_total_relation_size('\"LiteLLM_SpendLogs\"')) AS size,
           count(*) AS rows
      FROM \"LiteLLM_SpendLogs\";
"
