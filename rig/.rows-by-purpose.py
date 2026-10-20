# -*- coding: utf-8 -*-
"""Rows by purpose, straight from the spend log - with the SQL in a file, not on a command line.

Three quoting layers (ssh → pct exec → su - postgres -c) ate two of my queries tonight: `(` became a shell
syntax error and `||` split into words. A file passed to `psql -f` has none of that, and the file is written
by python so the quoting is mine rather than the shell's.
"""
import io
import os
import subprocess

SQL = r"""
\pset border 2
SELECT CASE
         WHEN metadata::jsonb->>'user_api_key_alias' = 'litellm-internal-health-check' THEN 'liveness'
         WHEN metadata::jsonb->>'user_api_key_alias' IS NULL THEN 'unnamed'
         ELSE 'work-or-bench'
       END AS purpose,
       count(*) AS rows,
       coalesce(sum(prompt_tokens), 0) AS prompt_tokens,
       round(coalesce(sum(spend), 0)::numeric, 6) AS usd,
       min("startTime")::text AS first_row,
       max("startTime")::text AS last_row
  FROM "LiteLLM_SpendLogs"
 WHERE "startTime" > now() - interval '26 hours'
 GROUP BY 1
 ORDER BY 2 DESC;

SELECT count(*) AS credential_failures_26h
  FROM "LiteLLM_SpendLogs"
 WHERE "startTime" > now() - interval '26 hours'
   AND coalesce(metadata::jsonb->>'error_information', '') ILIKE '%credential%';

SELECT date_trunc('hour', "startTime")::text AS hour,
       count(*) AS credential_failures
  FROM "LiteLLM_SpendLogs"
 WHERE "startTime" > now() - interval '26 hours'
   AND coalesce(metadata::jsonb->>'error_information', '') ILIKE '%credential%'
 GROUP BY 1 ORDER BY 1 DESC LIMIT 6;
"""

path = "/tmp/rows-by-purpose.sql"
io.open(path, "w", encoding="utf-8", newline="\n").write(SQL)
os.chmod(path, 0o644)
out = subprocess.run(["su", "-", "postgres", "-c", "psql -d litellm -f %s" % path],
                     capture_output=True, text=True, timeout=300)
text = (out.stdout or "") + (out.stderr or "")
for line in text.split("\n"):
    if line.strip() and "community-scripts" not in line and "Provided by" not in line \
            and not line.lstrip().startswith(("🌐", "🖥", "🏠", "💡")) \
            and "Open WebUI LXC Container" not in line:
        print(line.rstrip())
os.remove(path)
