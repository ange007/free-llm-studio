#!/usr/bin/env python3
"""`model-usage` stops overwriting usage.json, its first query runs, and a failed query fails the run.

Task: rig-model-2026-09-23-the-daily-evidence-run-overwrites-the-usage-file-the-planner-reads-next.
Measured on the gateway 2026-09-23:

* `model-refresh` step 1 runs `model-usage`, whose last query wrote `select json_object_agg(g, peak)` - a
  flat 99-key `{tier: peak}` map with no `version` - over /etc/litellm/usage.json. That file is
  `model-usage-json`'s v2 document (`version: 2, day{rows,totals}, allowances, limits, ...`), and
  `model-plan --verify` in step 5 reads it through `load_usage()`: with no `day.rows` every lane's demand
  is 0 and `_raw.allowances/limits` are empty, until the next `model-daily-cap` pass (up to 30 min).
  Nothing reads the flat map, so the write is dropped rather than moved.
* The first report query carried a `#` comment with backticks inside the double-quoted `psql -c "..."`:
  bash ran them as command substitutions and Postgres got `#` as SQL. `journalctl -u
  model-autoroute-check` shows `command substitution: line 17: syntax error near unexpected token` and
  `ERROR: syntax error at or near "#"` on 7 of 7 runs 2026-09-16..22, every one reported as success,
  because `model-refresh` piped `model-usage | tail -20` and the pipe returned tail's 0.
* The same shape hid the planner: on 2026-09-20 the weekly apply's `model-plan --verify --score` died
  with `KeyError: 'llm7'` (model-score) and `model-refresh` still returned 0 - the trailing heredoc was
  its exit status.

Fix: the comment moves out of the SQL into bash, every query goes through one `query` helper
(`psql -X -v ON_ERROR_STOP=1`) that records a failure, `model-usage` exits with it and writes nothing;
`model-refresh` catches step 1's and step 5's status before any pipe and exits with it, which
`model-autoroute` already turns into a failed unit and a notification.

Idempotent; `<file>.bak-the-daily-evidence-run-overwrites-the-usage-file` first (only if absent);
`bash -n` before install; temp file + fsync + `os.replace`, mode kept; asserted afterwards.
"""
import hashlib
import os
import subprocess
import sys
import tempfile

SLUG = "the-daily-evidence-run-overwrites-the-usage-file"
USAGE = "/usr/local/bin/model-usage"
REFRESH = "/usr/local/bin/model-refresh"

U_HEAD_OLD = '''# Writes /etc/litellm/usage.json for the planner and prints a report.
set -u

URL=$(grep -m1 '^DATABASE_URL=' /etc/litellm/.env | cut -d= -f2- | tr -d '"')
DAYS=${1:-7}
OUT=/etc/litellm/usage.json
'''
U_HEAD_NEW = '''# Prints a report and writes nothing. It used to end by replacing /etc/litellm/usage.json with a flat
# `{tier: peak}` map, long after that file became `model-usage-json`'s v2 document (`version`, `day.rows`,
# `allowances`, `limits`, ...). `model-refresh` runs this as step 1 and `model-plan --verify` as step 5, so
# every daily check and every weekly apply planned on zero demand and no allowances (measured 2026-09-23,
# rig-model-2026-09-23-the-daily-evidence-run-overwrites-the-usage-file-the-planner-reads-next). The peak
# per tier the planner needs is in `day.rows`, which `load_usage()` already reads.
set -u

URL=$(grep -m1 '^DATABASE_URL=' /etc/litellm/.env | cut -d= -f2- | tr -d '"')
DAYS=${1:-7}

# Every query has to run, and one that does not is this tool failing. The first report died on 7 of 7
# runs 2026-09-16..22 - a comment with backticks inside the double-quoted SQL, which bash executed - and
# the unit reported success each time. ON_ERROR_STOP makes psql's status the query's status.
rc=0
query() {
  psql "$URL" -X -v ON_ERROR_STOP=1 -P pager=off -c "$1" || {
    rc=$?
    echo "  [!!] model-usage: a query failed (psql exit $rc)" >&2
  }
}

# The spend log's `startTime` is naive UTC while this database's session is local time (+03).
# Every window over that column therefore uses `(now() at time zone 'UTC')`:
# with a bare `now()` the last 30 minutes selected 0 rows while 300 requests
# were in it, and "today" began at 21:00 the previous day.
'''
U_PSQL_OLD = 'psql "$URL" -P pager=off -c "\n'
U_PSQL_NEW = 'query "\n'
U_COMMENT_OLD = '''# The spend log's `startTime` is naive UTC while this database's session is local time (+03).
# Every window over that column therefore uses `(now() at time zone 'UTC')`:
# with a bare `now()` the last 30 minutes selected 0 rows while 300 requests
# were in it, and "today" began at 21:00 the previous day.
from \\"LiteLLM_SpendLogs\\"
'''
U_COMMENT_NEW = '''from \\"LiteLLM_SpendLogs\\"
'''
U_TAIL_OLD = '''
# the machine-readable part: peak day per tier, which is what a capacity floor should be built from
psql "$URL" -Atc "
with daily as (
  select \\"startTime\\"::date as d, coalesce(nullif(\\"model_group\\",''),'?') as g, count(*) as n
  from \\"LiteLLM_SpendLogs\\" where \\"startTime\\" > (now() at time zone 'UTC') - interval '$DAYS days' group by 1,2)
select json_object_agg(g, peak) from (select g, max(n) as peak from daily group by g) t;" > "$OUT.tmp" 2>/dev/null

if [ -s "$OUT.tmp" ] && grep -q '{' "$OUT.tmp"; then
  mv "$OUT.tmp" "$OUT"
  echo
  echo "Wrote $OUT (the daily peak per tier — the planner takes it as the minimum capacity)"
else
  rm -f "$OUT.tmp"
  echo "  [!] the peak could not be computed, $OUT unchanged"
fi
'''
U_TAIL_NEW = '''
exit "$rc"
'''

R_STEP1_OLD = '''step "1/5 what we actually called, and how much (the last $DAYS days)"
model-usage "$DAYS" | tail -20
'''
R_STEP1_NEW = '''step "1/5 what we actually called, and how much (the last $DAYS days)"
# The status is caught before the pipe, for the reason the discovery step gives below: `| tail -20` handed
# back 0 on all 7 runs 2026-09-16..22 in which model-usage's first query died with a shell and an SQL error.
usage_report=$(model-usage "$DAYS" 2>&1) && usage_rc=0 || usage_rc=$?
printf '%s\\n' "$usage_report" | tail -20
if [ "$usage_rc" != 0 ]; then
  echo "  [!!] model-usage failed (exit $usage_rc): a read of the spend log did not run. Stopping here rather"
  echo "       than proposing a routing next to a broken read of the same table."
  printf '%s\\n' "$usage_report" | grep -E "ERROR|\\[!!\\]|syntax error" | head -5
  exit "$usage_rc"
fi
'''
R_STEP5_OLD = '''if [ "$SCORE" = "1" ]; then
  echo "    (with the checkable tasks run over the short list — this is the slow part)"
  python3 -u /usr/local/bin/model-plan --verify --score
else
  python3 -u /usr/local/bin/model-plan --verify
fi
'''
R_STEP5_NEW = '''# Caught as well: on 2026-09-20 the weekly apply's planner died with `KeyError: 'llm7'` in model-score and
# this script still returned 0, because its last command is the heredoc below.
if [ "$SCORE" = "1" ]; then
  echo "    (with the checkable tasks run over the short list — this is the slow part)"
  python3 -u /usr/local/bin/model-plan --verify --score && plan_rc=0 || plan_rc=$?
else
  python3 -u /usr/local/bin/model-plan --verify && plan_rc=0 || plan_rc=$?
fi
if [ "$plan_rc" != 0 ]; then
  echo "  [!!] model-plan --verify failed (exit $plan_rc): there is no proposal to act on."
  exit "$plan_rc"
fi
'''


def md5(data):
    return hashlib.md5(data.encode("utf-8")).hexdigest()


def edit(text, old, new, count, name):
    """Replace exactly `count` occurrences of `old`, or say which anchor missed and stop."""
    found = text.count(old)
    if found != count:
        sys.exit("anchor miss in %s: expected %d, found %d" % (name, count, found))
    return text.replace(old, new)


def install(path, text, check):
    mode = os.stat(path).st_mode & 0o7777
    bak = path + ".bak-" + SLUG
    if not os.path.exists(bak):
        with open(path, encoding="utf-8") as src, open(bak, "w", encoding="utf-8") as out:
            out.write(src.read())
        os.chmod(bak, mode)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    done = subprocess.run(check + [tmp], capture_output=True, text=True)
    if done.returncode != 0:
        os.unlink(tmp)
        sys.exit("syntax check failed for %s: %s" % (path, done.stderr.strip()[:300]))
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("installed %s md5 %s (mode %o)" % (path, md5(text), mode))


def main():
    usage = open(USAGE, encoding="utf-8").read()
    if "exit \"$rc\"" in usage and "OUT=/etc/litellm/usage.json" not in usage:
        print("model-usage: already patched")
        new_usage = usage
    else:
        new_usage = edit(usage, U_COMMENT_OLD, U_COMMENT_NEW, 1, "model-usage comment-in-SQL")
        new_usage = edit(new_usage, U_HEAD_OLD, U_HEAD_NEW, 1, "model-usage head")
        new_usage = edit(new_usage, U_PSQL_OLD, U_PSQL_NEW, 3, "model-usage psql -c")
        new_usage = edit(new_usage, U_TAIL_OLD, U_TAIL_NEW, 1, "model-usage usage.json write")
        install(USAGE, new_usage, ["bash", "-n"])

    refresh = open(REFRESH, encoding="utf-8").read()
    if "usage_rc" in refresh and "plan_rc" in refresh:
        print("model-refresh: already patched")
        new_refresh = refresh
    else:
        new_refresh = edit(refresh, R_STEP1_OLD, R_STEP1_NEW, 1, "model-refresh step 1")
        new_refresh = edit(new_refresh, R_STEP5_OLD, R_STEP5_NEW, 1, "model-refresh step 5")
        install(REFRESH, new_refresh, ["bash", "-n"])

    # Post-install assertions: what is on disk is what was meant, and it says what it must.
    on_disk = open(USAGE, encoding="utf-8").read()
    assert "usage.json\"" not in on_disk and "OUT=" not in on_disk and "json_object_agg" not in on_disk
    assert on_disk.count('query "\n') == 3
    for part in on_disk.split('query "\n')[1:]:
        sql = part.split(';"\n', 1)[0]
        assert "#" not in sql and "`" not in sql, "a comment or a backtick inside the quoted SQL"
    assert on_disk.rstrip().endswith('exit "$rc"')
    on_disk_r = open(REFRESH, encoding="utf-8").read()
    assert "model-usage \"$DAYS\" | tail" not in on_disk_r and "exit \"$usage_rc\"" in on_disk_r
    assert "exit \"$plan_rc\"" in on_disk_r
    for path in (USAGE, REFRESH):
        assert subprocess.run(["bash", "-n", path]).returncode == 0, path
        assert os.access(path, os.X_OK), path
    print("assertions passed; md5 model-usage %s model-refresh %s" % (md5(on_disk), md5(on_disk_r)))


if __name__ == "__main__":
    main()
