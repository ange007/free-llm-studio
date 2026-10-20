# -*- coding: utf-8 -*-
"""Check the audit's two headline claims before acting on anything else.

F1: every failure matches the `rate.?limit` pattern, because LiteLLM writes the *keys*
    `error_rate_limit_type` / `error_rate_limit_category` into `metadata.error_information` on every
    failure - so `classify()` returns `throttled` unconditionally and `broken` is unreachable.
F2: `startTime` is a naive UTC timestamp while `now()` is Europe/Kyiv (+03), so
    `where "startTime" >= now() - interval '30 minutes'` selects nothing, ever.

Both are one query each. If they hold, the health half of `model-health` has never been able to fire, and
every threshold discussion is premature.
"""
import io
import re
import subprocess

ENV = "/etc/litellm/.env"


def dsn():
    url = ""
    for line in io.open(ENV, encoding="utf-8"):
        if line.startswith("DATABASE_URL="):
            url = line.split("=", 1)[1].strip().strip('"')
    match = re.match(r".*://([^:]+):([^@]+)@([^:/]+):?(\d*)/(\S+)", url)
    return match.groups()


def query(sql):
    user, password, host, port, database = dsn()
    result = subprocess.run(["psql", "-h", host, "-p", port or "5432", "-U", user, "-d", database,
                             "-tAc", sql], capture_output=True, text=True,
                            env={"PGPASSWORD": password, "PATH": "/usr/bin:/bin"}, timeout=300)
    if result.returncode:
        return "ERROR " + (result.stderr or "").strip()[:200]
    return (result.stdout or "").strip()


print("== F2: the clock")
print("  db now, tz, newest row, gap:")
print("   ", query("select now()::text, current_setting('TIMEZONE'), max(\"startTime\")::text, "
                   "(now() - max(\"startTime\"))::text from \"LiteLLM_SpendLogs\";"))
print("  rows in the last 30 minutes, by now() and by UTC:")
print("   ", query("select (select count(*) from \"LiteLLM_SpendLogs\" "
                   "where \"startTime\" >= now() - interval '30 minutes'), "
                   "(select count(*) from \"LiteLLM_SpendLogs\" "
                   "where \"startTime\" >= (now() at time zone 'UTC') - interval '30 minutes');"))
print("  rows in 24h, by now() and by UTC:")
print("   ", query("select (select count(*) from \"LiteLLM_SpendLogs\" "
                   "where \"startTime\" >= now() - interval '24 hours'), "
                   "(select count(*) from \"LiteLLM_SpendLogs\" "
                   "where \"startTime\" >= (now() at time zone 'UTC') - interval '24 hours');"))

print()
print("== F1: the classifier")
print("  failures in 24h | blob matches rate.?limit | has the rate-limit KEY | message really says it:")
print("   ", query(
    "select count(*), "
    "count(*) filter (where cast(metadata as text) ~* 'rate.?limit'), "
    "count(*) filter (where cast(metadata as text) ~ 'error_rate_limit_type'), "
    "count(*) filter (where cast(metadata as text) ~* '\"error_message\"[^}]*rate limit') "
    "from \"LiteLLM_SpendLogs\" where status <> 'success' "
    "and \"startTime\" >= (now() at time zone 'UTC') - interval '24 hours';"))

print("  the truth, from error_class and error_code, per row:")
print(query(
    "select coalesce(metadata->'error_information'->>'error_class', '(none)') as class, "
    "coalesce(metadata->'error_information'->>'error_code', '') as code, count(*) "
    "from \"LiteLLM_SpendLogs\" where status <> 'success' "
    "and \"startTime\" >= (now() at time zone 'UTC') - interval '24 hours' "
    "group by 1, 2 order by 3 desc limit 12;"))

print()
print("== how much of the day never left the proxy (our own fault, charged to models):")
print("   ", query(
    "select count(*) filter (where coalesce(metadata->'error_information'->>'llm_provider','') = '' "
    "or coalesce(cast(metadata->'error_information'->>'error_class' as text),'') = 'Exception'), count(*) "
    "from \"LiteLLM_SpendLogs\" where status <> 'success' "
    "and \"startTime\" >= (now() at time zone 'UTC') - interval '24 hours';"))
