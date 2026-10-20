#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Make `llm-stats` name a service the way the rest of the rig now does, and stop printing caps by hand.

THE MEASUREMENT (gateway 192.168.1.162, 2026-09-22, `LiteLLM_SpendLogs`, today's window):

    provider | endpoint host  | base                          | calls | failed
    openai   | opencode.ai    | https://opencode.ai/zen/go/v1 |   313 |    137
    openai   | api.llm7.io    | https://api.llm7.io/v1        |     2 |      0

Two accounts, two limit tables, one `custom_llm_provider`. `model-usage-json` was corrected for exactly
this today (commit `7de74d8`, "a service is named by its endpoint, not its protocol") and its snapshot now
reads `opencode-go 313` and `llm7 2`. `llm-stats` was not, and its "quota pressure" block still groups on
`custom_llm_provider` alone (line 24) - so the two tools now answer differently about the same call, which
is precisely the disagreement this audit was asked to find.

And its footer is worse than stale, it is wrong:

    echo "Reference daily caps: OpenRouter 1000 req | Google Gemini ~500 req, Gemma 14400 req"
    echo "                      NVIDIA 40 req/min   | Mistral generous | local unlimited"

against `/etc/litellm/providers.yaml` as it stands:

    capacity:        google 14400, nim 57600, groq 1000, openrouter-free 1000, mistral 2000,
                     llm7 1200, cerebras 14400, github_copilot 6, ollama 1000000
    model_capacity:  gemini 20, gemini-3.5-flash 20, gemini-3.6-flash 20, gemma 14400,
                     gemini-3.5-flash-lite 1000, gemini-3.1-flash-lite 1000
    provider_rpm:    nim 40, groq 30, llm7 40, cerebras 30, openrouter-free 20, google 15,
                     mistral 30, cohere 20, github_copilot 3

"Google Gemini ~500 req" is a number that appears nowhere in the policy, and the flash models this rig
actually spends on are capped at **20 a day** - the very sub-quota that spent today's incident being
invisible. "Mistral generous" is 2000. A human reading this footer while diagnosing a 429 is being told
the opposite of what the policy says.

THE FIX: group the provider block by endpoint host as well (the same normalisation `model-usage-json`
uses - host only, because a path can lie: groq's endpoint is `api.groq.com/openai/v1`), and print the
policy's own tables instead of a hand-written line. `llm-stats` is a read-only report run by hand; nothing
consumes its stdout, so the blast radius is one terminal.

NOT FIXED HERE, deliberately: `model-reliability` (lines 25, 48) groups on bare `custom_llm_provider` too,
and its output *is* consumed - `reliability.json` feeds `model-plan`. Averaging a paid subscription and a
free endpoint into one reliability figure changes routing, so it is filed rather than patched.

Idempotent: re-running detects the marker and changes nothing. Keeps `.bak-llm-stats-agrees-with-the-policy`.
"""
import hashlib
import io
import os
import shutil
import subprocess
import sys

SLUG = "llm-stats-agrees-with-the-policy"
HOST = "root@192.168.1.162"
KEYFILE = os.path.expanduser("~/.ssh/id_ed25519")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-i", KEYFILE, HOST]
REMOTE = "/usr/local/bin/llm-stats"
REPO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "devtools-stacks", "litellm", "llm-stats")
MARKER = "# the endpoint names the service, not the protocol"

OLD = '''echo
echo "-- quota pressure (calls per provider, last $H h) --"
su - postgres -c "psql -d litellm -P pager=off -c \\"
SELECT custom_llm_provider AS provider, count(*) AS calls,
       sum(prompt_tokens + completion_tokens) AS tokens
FROM \\\\\\"LiteLLM_SpendLogs\\\\\\"
WHERE \\\\\\"startTime\\\\\\" > (now() AT TIME ZONE 'UTC') - interval '$H hours'
GROUP BY 1 ORDER BY calls DESC;
\\""
echo "Reference daily caps: OpenRouter 1000 req | Google Gemini ~500 req, Gemma 14400 req"
echo "                      NVIDIA 40 req/min   | Mistral generous | local unlimited"
'''

NEW = '''echo
echo "-- quota pressure (calls per provider AND endpoint, last $H h) --"
# the endpoint names the service, not the protocol: `custom_llm_provider` said `openai` for both
# opencode.ai (313 calls, the paid subscription) and api.llm7.io (2 calls, a free 1200/day account) on
# 2026-09-22. Host only, never the path - groq's own endpoint is api.groq.com/openai/v1.
su - postgres -c "psql -d litellm -P pager=off -c \\"
SELECT COALESCE(NULLIF(custom_llm_provider,''),'(none)')  AS provider,
       COALESCE(NULLIF(split_part(regexp_replace(COALESCE(api_base,''),'^https?://',''),'/',1),''),'-')
                                                          AS endpoint,
       count(*)                                           AS calls,
       count(*) FILTER (WHERE status <> 'success')         AS failed,
       sum(prompt_tokens + completion_tokens)             AS tokens
FROM \\\\\\"LiteLLM_SpendLogs\\\\\\"
WHERE \\\\\\"startTime\\\\\\" > (now() AT TIME ZONE 'UTC') - interval '$H hours'
GROUP BY 1, 2 ORDER BY calls DESC;
\\""
echo "-- the caps these are measured against, read from /etc/litellm/providers.yaml --"
# Read rather than remembered. The line that used to sit here said "Google Gemini ~500 req" and
# "Mistral generous", against a policy that says gemini 20/day and mistral 2000 - a footer that
# contradicts the file is worse than no footer when someone is reading it next to a 429.
python3 - <<'POLICY_EOF'
import io
try:
    import yaml
    rules = yaml.safe_load(io.open("/etc/litellm/providers.yaml", encoding="utf-8").read()) or {}
except Exception as error:                                        # noqa: BLE001
    raise SystemExit("   (the policy could not be read: %s)" % str(error)[:80])


def table(name, label):
    rows = rules.get(name) or {}
    if not rows:
        print("   %-22s (none declared)" % label)
        return
    body = ", ".join("%s %s" % (k, v) for k, v in sorted(rows.items(), key=lambda kv: str(kv[0])))
    print("   %-22s %s" % (label, body))


table("capacity", "per provider, a day")
table("model_capacity", "per model, a day")
table("provider_rpm", "per provider, a minute")
table("model_rpm", "per model, a minute")
table("provider_request_cap", "per provider, requests")
paused = rules.get("paused") or {}
if paused:
    print("   %-22s %s" % ("paused", ", ".join(sorted(paused))))
POLICY_EOF
'''


def patch(text):
    if MARKER in text:
        return text, False
    if OLD not in text:
        raise SystemExit("[!!] the block this patch replaces is not in the file byte for byte; "
                         "refusing to guess. Expected to find the 'quota pressure' block and the two "
                         "hand-written 'Reference daily caps' echo lines.")
    if text.count(OLD) != 1:
        raise SystemExit("[!!] the block appears %d times; refusing" % text.count(OLD))
    return text.replace(OLD, NEW), True


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=300, **kw)


def main():
    got = run(SSH + ["cat " + REMOTE])
    if got.returncode:
        raise SystemExit("[!!] cannot read %s: %s" % (REMOTE, got.stderr[:200]))
    before = got.stdout
    host_md5 = hashlib.md5(before.encode()).hexdigest()
    repo_before = io.open(REPO, encoding="utf-8").read()
    repo_md5 = hashlib.md5(repo_before.encode()).hexdigest()
    if repo_md5 != host_md5:
        raise SystemExit("[!!] repo (%s) and host (%s) already differ; resolve that first"
                         % (repo_md5[:8], host_md5[:8]))
    print("  before: repo and host agree, md5 %s" % host_md5[:8])

    after, changed = patch(before)
    if not changed:
        print("  already patched - nothing to do")
        return 0

    local = "/tmp/.%s-llm-stats" % SLUG
    io.open(local, "w", encoding="utf-8").write(after)
    check = run(["bash", "-n", local])
    if check.returncode:
        raise SystemExit("[!!] the patched script is not valid bash:\n" + check.stderr[:600])
    print("  syntax: bash -n ok")

    shutil.copy2(REPO, REPO + ".bak-" + SLUG)
    io.open(REPO, "w", encoding="utf-8").write(after)
    print("  repo: written, backup at %s" % os.path.basename(REPO + ".bak-" + SLUG))

    keep = run(SSH + ["cp -a %s %s.bak-%s" % (REMOTE, REMOTE, SLUG)])
    if keep.returncode:
        raise SystemExit("[!!] could not take the host backup: " + keep.stderr[:200])
    push = run(["scp", "-q", "-o", "BatchMode=yes", "-i", KEYFILE, local, HOST + ":" + REMOTE])
    if push.returncode:
        raise SystemExit("[!!] could not install on the host: " + push.stderr[:200])
    run(SSH + ["chmod 755 " + REMOTE])
    print("  host: installed, backup at %s.bak-%s" % (REMOTE, SLUG))

    # --- post-install assertions, against the live host ---
    want = hashlib.md5(after.encode()).hexdigest()
    live = run(SSH + ["md5sum " + REMOTE]).stdout.split()[0]
    assert live == want, "host md5 %s != expected %s" % (live[:8], want[:8])
    now_repo = hashlib.md5(io.open(REPO, encoding="utf-8").read().encode()).hexdigest()
    assert now_repo == want, "repo md5 %s != host %s" % (now_repo[:8], want[:8])
    print("  parity: repo == host == %s" % want[:8])

    out = run(SSH + [REMOTE + " 24"])
    assert out.returncode == 0, "llm-stats exited %d:\n%s" % (out.returncode, out.stderr[:400])
    text = out.stdout
    assert "endpoint" in text, "the provider block does not carry an endpoint column"
    assert "~500" not in text, "the hand-written reference line is still being printed"
    assert "Mistral generous" not in text, "the hand-written reference line is still being printed"
    assert "per model, a day" in text, "the policy tables were not printed"
    assert "gemini-3.6-flash 20" in text, "the real per-model ceiling is not in the output"
    assert "opencode.ai" in text, "the endpoint column produced no opencode.ai row"
    print("  assert: endpoint column present, policy tables printed, hand-written caps gone")
    tail = [line for line in text.splitlines() if line.strip()][-8:]
    print("  --- new footer ---")
    for line in tail:
        print("  " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
