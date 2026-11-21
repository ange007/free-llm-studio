# -*- coding: utf-8 -*-
"""How many keys does the fleet route through, and can a spend row be traced back to a room?

Prints aliases, budgets and per-alias row counts. Key values never appear: `api_key` in the spend log is
already a hash, and only its first ten characters are printed so two keys can be told apart.

Two things to know about the SQL: `su - postgres` prints the container's MOTD, so the output is filtered
to the query's own lines; and `GROUP BY 1` cannot point at a select expression that itself contains an
aggregate, so the grouping is done in a subquery and formatted outside it.
"""
import subprocess

QUERIES = [
    ("virtual keys: alias, budget, rpm, spend",
     "SELECT coalesce(key_alias,'(no alias)') || ' | budget ' || coalesce(max_budget::text,'-')"
     " || ' | rpm ' || coalesce(rpm_limit::text,'-') || ' | spend ' || round(spend::numeric,4)"
     ' FROM "LiteLLM_VerificationToken" ORDER BY spend DESC NULLS LAST LIMIT 12'),
    ("requests per key alias, last 24 h",
     "SELECT who || ' | rows ' || n::text || ' | usd ' || round(usd::numeric,6)::text FROM ("
     " SELECT coalesce(metadata::jsonb->>'user_api_key_alias','(no alias)') AS who,"
     " count(*) AS n, sum(spend) AS usd"
     ' FROM "LiteLLM_SpendLogs" WHERE "startTime" > now() - interval \'24 hours\''
     " GROUP BY 1) t ORDER BY n DESC LIMIT 8"),
    ("does any spend row name a room?",
     "SELECT count(*)::text || ' of ' ||"
     ' (SELECT count(*)::text FROM "LiteLLM_SpendLogs")'
     " || ' rows carry a non-empty spend_logs_metadata'"
     ' FROM "LiteLLM_SpendLogs"'
     " WHERE coalesce(metadata::jsonb->>'spend_logs_metadata','null') NOT IN ('null','{}','')"),
]


def ask(sql):
    out = subprocess.run(["su", "-", "postgres", "-c", 'psql -d litellm -tAc "%s"' % sql.replace('"', '\\"')],
                         capture_output=True, text=True, timeout=120)
    text = (out.stdout or "") + (out.stderr or "")
    keep = [line.rstrip() for line in text.split("\n")
            if line.strip() and "community-scripts" not in line and "Provided by" not in line
            and not line.lstrip().startswith(("🌐", "🖥", "🏠", "💡"))
            and "Open WebUI LXC Container" not in line]
    return "\n".join(keep).strip()


for title, sql in QUERIES:
    print("=== " + title)
    print(ask(sql) or "(no rows)")
