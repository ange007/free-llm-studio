# -*- coding: utf-8 -*-
"""Give every deny entry a kind and an honest duration, and give the non-temporal kinds a re-check.

The measurement that justifies this, taken live on the gateway 2026-09-16: `/etc/litellm/providers.yaml`
holds **32 deny entries and not one of them carries an `until`**. The owner read that list off the panel's
Policy card and found bans made 36 days ago sitting in it unexamined - `kimi-k2.6` ("NIM returns 404 for
this model - checked twice on 2026-08-11"), `gemini-3.1-pro-preview` (35 d), `inkling` (35 d),
`step-3.7-flash` and `muse-glimmer-30b` (34 d), `llama-3.3-70b` (31 d) - and asked for two things: that
the table say how long a model is excluded for, and that something re-check and lift a ban when its cause
is gone.

Both shapes already exist in this same file and neither was ever applied to the deny map:

  * `pin_head` entries carry `until:` and are lifted when it passes - four of them live right now
    (`reasoning -> gemini`, `plan -> cloud-fast`, `code -> vision`, `review -> ministral`, all
    `until: '2026-09-16'`). That is the shape used here for the temporal kind, rather than inventing a
    second dated-expiry convention.
  * `model-daily-cap` already removes a deny entry when the provider's day rolls over (`current_blocks` /
    `drop_block` / `expiry_day`). That is exactly the recovery asked for, already live, scoped to one kind
    of ban. It is extended here, not duplicated.

Three phases, all idempotent:

  1. Deploy the patched `model-daily-cap` (kind-aware lifting, `until` written by `add_block`, a bounded
     `--recheck` pass that never lifts) and `model-guard` (its own new denies are written `kind:
     capability` with a `recheck_after`, so the unclassified heap cannot simply regrow).
  2. Label the live deny entries. Per entry, from that entry's own recorded reason text - never in bulk.
     Two entries cannot be classified from what they say and are deliberately left unlabelled and
     reported: `minimax-m3` (opencode-go) and `nvidia_nim/moonshotai/kimi-k3`. An unlabelled entry keeps
     the behaviour it has always had and is never auto-lifted, so leaving them alone is the safe default.
  3. Install the nightly `model-deny-recheck` timer: `--recheck --recheck-max 3`, at most three probes a
     night, one request each. `capability` entries are listed as due and never probed (a liveness probe
     cannot re-decide "does not call tools"); `policy` entries are never probed and never lifted.

The safety invariant, and the reason this is not frightening: `kind` is a brake and never an accelerator.
`expiry_day` returns None for `structural`, `capability` and `policy` whatever the prose says, and nothing
anywhere lets a `kind` *create* an expiry - `kind: temporal` still has to be backed by a dated
daily-limit reason to be lifted. So labelling the policy can only ever reduce what is automatically
removed. A mislabelled entry costs a ban that outlives its cause; the other direction would cost a
re-opened dead route, a failed room and real requests, and is closed off structurally.

`providers.yaml` is rewritten by automated timers every few minutes (model-guard's `min_quality` tuning,
model-daily-cap's counters every 30 minutes, model-repair's `pin_head` substitutions), so phase 2 reads
the **live** file at install time rather than a repo snapshot, edits it line by line inside each entry's
own span, re-reads it immediately before writing and aborts if another writer moved underneath, and never
rewrites a line an automated writer owns. See rig/.two-deny-gaps-closed-2026-09-16.py for the same
discipline, and rig/.deploy-refuses-a-no-op.py for why phase 1 refuses to install a byte-identical file.
"""
import ast
import datetime
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys

SLUG = "deny-kinds-and-recovery-2026-09-16"
POLICY = "/etc/litellm/providers.yaml"
TODAY = datetime.date(2026, 9, 16)

# ── phase 1: the two gateway tools ────────────────────────────────────────────────────────────────────
# (live path, staged file, marker that proves the staged file carries the change)
TOOLS = [
    ("/usr/local/bin/model-daily-cap", "/root/model-daily-cap.%s" % SLUG, "def recheck_denies"),
    ("/usr/local/bin/model-guard", "/root/model-guard.%s" % SLUG, "kind: capability"),
]

# ── phase 2: the classification ───────────────────────────────────────────────────────────────────────
#
# Every line below is justified by the quoted words of that entry's own `reason`, read off the live file.
# Nothing is classified by its name, its provider or its age.
#
# structural - the route is gone, or our account cannot reach it. A 404, a 410, a retirement, a
#              403 tier_not_allowed, a key with no quota, a free window that ended. `recheck_after` is 30
#              days: a dead route is worth re-probing monthly, and that is a date to look again, not an
#              expiry - the ban stands past it.
STRUCTURAL = {
    "kimi-k2.6":
        'NIM returns 404 for this model - checked twice on 2026-08-11, the route genuinely does not exist',
    "dots-3-note-preview":
        'OpenRouter 404 "No endpoints found" - no such route (2026-08-17)',
    "llama-3.3-70b":
        'Groq retires it on 2026-08-16 - a retirement date that has itself passed',
    "deepseek-v4-flash-0731":
        'NIM route is dead - 30 s with no answer (2026-09-06), 410 before that',
    "mistral-large-2512":
        '403 tier_not_allowed (code 1910): the entry itself says "it will not resolve on its own without '
        'a subscription change"',
    "gemini-3.1-pro-preview":
        'our key has no quota for it - 429 from the very first request (2026-08-11): the route exists and '
        'our account cannot reach it, which is structural for us',
    "stealth/ox-alpha":
        'the free window ended 2026-08-24 - a window that ended, not one that resets',
    "google/gemma-4-26b-a4b-it:free":
        'throttled at the provider, not by our own allowance: HTTP 429 to a direct probe on 2026-09-15, '
        'seven days after the entry was written and long past any nightly reset. The entry itself says '
        '"Probe again before lifting"',
    "gemma-4-26b-a4b-it:free":
        'the same provider-side throttle as the google/-prefixed copy above, same evidence',
}

# capability - the model answers, and cannot do our work. Not a window and not a missing route: calling
#              these "structural" would tell the owner the route is gone about a route that answers in a
#              second. `recheck_after` is 21 days, `model-widen`'s own RETRY_AFTER_DAYS - this rig's
#              already-argued number for how long a negative tool-call verdict is remembered.
CAPABILITY = {
    "poolside/laguna-xs-2.1": 'prose at agent request size (2026-09-10)',
    "nvidia/nemotron-3-ultra-550b-a55b": 'refuses our requests (2026-09-08), 6/7 failed at ~58k tokens',
    "codestral-2508": 'prose at agent request size (2026-09-08)',
    "google/gemma-4-31b-it": 'refuses our requests (2026-09-07), 7/8 failed at ~32k tokens',
    "nemotron-3-nano-omni": 'answers with non-text tokens on agent work (2026-09-07)',
    "muse-glimmer-30b": 'does not call tools, 1/2 correct at 30k (2026-08-13)',
    "step-3.7-flash": 'does not call tools and is wrong at 30k (2026-08-13)',
    "inkling": 'breaks the file_editor schema - 9 invalid calls across two conversations (2026-08-12)',
    "minimaxai/minimax-m3": 'on NIM 24-54 s per step or a timeout; the OpenRouter copy answers in 1-3 s',
    "qwen2.5-coder": 'broken tool-call template (an upstream bug)',
    "glm-5.2": 'on NIM 25-130 s per answer - hanging, not thinking',
    "deepseek-v4-pro": '75-85 s per answer under load',
    "mistral-Nemo-Instruct-2407":
        "answers at 30k but refuses tools (HTTP 400 'does not support tools'), 0 of 2 exact - 2026-09-08",
}

# policy - a judgement a person made. No date of any kind: `until` would be a lie and `recheck_after`
#          would imply a measurement could overturn it. Never probed, never lifted, twice locked.
POLICY_KIND = {
    "-contributor":
        "collects our data for training - the owner's decision of 2026-09-04. This one above all must "
        "never be swept: it is the owner's own, and a tool that could lift it is a tool that will",
    "muse-spark-1.2-contributor":
        '403 DataPolicyError - the model collects data (2026-08-24): the same data decision, this time '
        'confirmed by the provider refusing us',
    "kimi-k3":
        '16 requests/day on the subscription - plan-paid only. Not a ban at all but a deliberate scoping '
        'decision: a scarce paid allowance kept for the lane that needs it. model-daily-cap.drop_block '
        'already calls this "a permanent decision" in prose; now the file says so',
    "qwen3.8-max": '27 requests/day on the subscription - plan-paid only: the same scoping decision',
    "grok-4.5": '20 requests/day on the subscription - plan-paid only: the same scoping decision',
}

# Left unlabelled on purpose, and reported. Both stay denied; an entry with no `kind` keeps exactly the
# behaviour it has always had, which for both of these is "never automatically lifted".
UNCLASSIFIED = {
    "minimax-m3":
        'the reason records "100% failure on 6 of the last 8 measured days, all throttled or failed" on '
        'the opencode-go route. The route exists and our account can call it, so it is not structural; '
        'the model answers elsewhere, so it is not the model\'s capability. Ambiguous from its own text - '
        'left denied and unlabelled rather than guessed',
    "nvidia_nim/moonshotai/kimi-k3":
        'the reason names a *daily* allowance ("16 requests a day ... it took 169 - spent") and in the '
        'same breath says "it answers 0 of them". Labelling it temporal would auto-lift nightly a route '
        'that answered none of 169 requests. Ambiguous, and dangerous in one direction - left denied and '
        'unlabelled',
}

STRUCTURAL_RECHECK = (TODAY + datetime.timedelta(days=30)).isoformat()
CAPABILITY_RECHECK = (TODAY + datetime.timedelta(days=21)).isoformat()

# The scalar-form entry has to become a mapping before a field can be added to it. `model-plan` reads a
# string rule as the reason verbatim and a mapping through `rule.get("reason")`, and `review-server`
# handles both, so the promotion changes nothing any reader sees.
SCALAR_PROMOTION = (
    "  stealth/ox-alpha: the free window ended 2026-08-24\n",
    "  stealth/ox-alpha:\n"
    "    reason: the free window ended 2026-08-24\n",
)

# ── phase 3: the nightly re-check unit ────────────────────────────────────────────────────────────────
SERVICE_UNIT = """[Unit]
Description=Нічна перевірка структурних заборон у політиці (нічого не знімає)
After=network-online.target

[Service]
Type=oneshot
EnvironmentFile=/etc/litellm/.env
ExecStart=/usr/local/bin/model-daily-cap --recheck --recheck-max 3
TimeoutStartSec=1800
"""

# 03:50 - after model-widen (03:20), before model-autoroute-check (04:43), and off the half-hour so it
# does not collide with model-daily-cap's own 30-minute cadence writing the same file.
TIMER_UNIT = """[Unit]
Description=Щоночі перевіряти заборони, чий recheck_after настав

[Timer]
OnCalendar=*-*-* 03:50:00
Persistent=true
RandomizedDelaySec=600

[Install]
WantedBy=timers.target
"""

UNITS = {
    "/etc/systemd/system/model-deny-recheck.service": SERVICE_UNIT,
    "/etc/systemd/system/model-deny-recheck.timer": TIMER_UNIT,
}


def deny_entries(policy_text):
    """`(name, key line, one past the last line)` for every mapping entry under `deny:`.

    The same reader `model-daily-cap` uses, copied rather than imported: this script has to run before the
    tool that defines it is installed.
    """
    lines = policy_text.splitlines(True)
    first = None
    for number, line in enumerate(lines):
        if line.rstrip("\n") == "deny:":
            first = number + 1
            break
    if first is None:
        return lines, []
    found, index = [], first
    while index < len(lines):
        if lines[index].strip() and not lines[index].startswith(" "):
            break
        head = re.match(r"^  (\S+):\s*$", lines[index])
        if not head:
            index += 1
            continue
        body = index + 1
        while body < len(lines) and (lines[body].startswith("    ") or lines[body].startswith("  #")):
            body += 1
        found.append((head.group(1), index, body))
        index = body
    return lines, found


def add_fields(policy_text, model, fields):
    """Append `    <key>: '<value>'` at the end of one deny entry's own span. Absent entry: no change.

    At the end of the span, not after `reason:`, on purpose: several reasons here are folded scalars whose
    continuation lines are indented further (`kimi-k2.6`, `mistral-Nemo-Instruct-2407`), and an insert
    straight after the `reason:` line would land inside the string.
    """
    lines, entries = deny_entries(policy_text)
    for name, start, end in entries:
        if name != model:
            continue
        body = "".join(lines[start + 1:end])
        fresh = ["    %s: '%s'\n" % (key, value) for key, value in fields
                 if not re.search(r"^\s{4}%s:" % re.escape(key), body, re.M)]
        if not fresh:
            return policy_text, False
        lines[end:end] = fresh
        return "".join(lines), True
    return policy_text, False


def label(policy_text):
    plan = []
    for name, why in sorted(STRUCTURAL.items()):
        plan.append((name, "structural", [("kind", "structural"),
                                          ("recheck_after", STRUCTURAL_RECHECK)], why))
    for name, why in sorted(CAPABILITY.items()):
        plan.append((name, "capability", [("kind", "capability"),
                                          ("recheck_after", CAPABILITY_RECHECK)], why))
    for name, why in sorted(POLICY_KIND.items()):
        plan.append((name, "policy", [("kind", "policy")], why))

    # The temporal ones are read out of the file rather than named here: `model-daily-cap` re-parks them
    # every thirty minutes, so which models are temporal today is a fact about the live file, not a
    # constant. `until` is the parked day plus one - a daily allowance parked on the 15th reopens on the
    # 16th - which is exactly what `add_block` now writes for itself.
    lines, entries = deny_entries(policy_text)
    for name, start, end in entries:
        body = "".join(lines[start + 1:end])
        found = re.search(r"daily limit\s*\((\d{4}-\d{2}-\d{2})\)", body)
        if not found:
            continue
        parked = datetime.date(*[int(part) for part in found.group(1).split("-")])
        plan.append((name, "temporal",
                     [("kind", "temporal"), ("until", (parked + datetime.timedelta(days=1)).isoformat())],
                     'the reason names a counter a clock resets: "daily limit (%s)"' % found.group(1)))

    present = set(name for name, _, _ in entries)
    touched, skipped = [], []
    for name, kind, fields, why in plan:
        if name not in present:
            skipped.append((name, kind, "not in the live policy right now"))
            continue
        policy_text, changed = add_fields(policy_text, name, fields)
        (touched if changed else skipped).append(
            (name, kind, why if changed else "already labelled"))
    return policy_text, touched, skipped


def deploy_tools():
    done = []
    for path, staged, marker in TOOLS:
        if not os.path.exists(staged):
            raise SystemExit("REFUSING: %s was not staged - nothing to install for %s" % (staged, path))
        text = io.open(staged, encoding="utf-8").read()
        ast.parse(text)
        if marker not in text:
            raise SystemExit("REFUSING %s: the staged file does not contain %r - wrong source"
                             % (path, marker))
        current = io.open(path, "rb").read()
        fresh = text.encode("utf-8")
        if hashlib.sha256(current).digest() == hashlib.sha256(fresh).digest():
            print("  %s is already this exact file - skipped" % path)
            continue
        mode = os.stat(path).st_mode
        bak = path + ".bak-" + SLUG
        if not os.path.exists(bak):
            shutil.copyfile(path, bak)
        tmp = path + ".tmp-" + SLUG
        with io.open(tmp, "wb") as handle:
            handle.write(fresh)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        done.append(path)
        print("  deployed %s (%d -> %d bytes), backup %s" % (path, len(current), len(fresh), bak))
    return done


def install_units():
    changed = []
    for path, text in sorted(UNITS.items()):
        fresh = text.encode("utf-8")
        if os.path.exists(path) and io.open(path, "rb").read() == fresh:
            print("  %s unchanged" % path)
            continue
        with io.open(path, "wb") as handle:
            handle.write(fresh)
        os.chmod(path, 0o644)
        changed.append(path)
        print("  wrote %s" % path)
    if changed:
        subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "enable", "--now", "model-deny-recheck.timer"],
                   check=False, capture_output=True)
    return changed


def main():
    import yaml

    print("phase 1 - the gateway tools")
    deploy_tools()

    print("\nphase 2 - labelling the live deny map")
    before_text = io.open(POLICY, encoding="utf-8").read()
    before_hash = hashlib.sha256(before_text.encode("utf-8")).hexdigest()
    text = before_text
    if SCALAR_PROMOTION[0] in text:
        text = text.replace(SCALAR_PROMOTION[0], SCALAR_PROMOTION[1], 1)
        print("  promoted the scalar entry `stealth/ox-alpha` to a mapping so a field can be added to it")

    text, touched, skipped = label(text)
    for name, kind, why in touched:
        print("  %-34s -> %-11s %s" % (name, kind, why[:96]))
    for name, kind, why in skipped:
        print("  %-34s .. %-11s %s" % (name, kind, why))
    print("  left unlabelled on purpose, still denied: %s" % ", ".join(sorted(UNCLASSIFIED)))

    if text == before_text:
        print("  the policy already carries every label - nothing to write")
    else:
        parsed = yaml.safe_load(text)
        if not parsed or "deny" not in parsed or "tiers" not in parsed or "enabled" not in parsed:
            raise SystemExit("REFUSING: the policy would lose a section it needs - not writing")
        # The functional check, not just "it parses": every entry we claimed to label must actually carry
        # that kind once the file is read back through YAML, and nothing we meant to leave alone may have
        # acquired one.
        denies = parsed["deny"]
        for name, kind, _ in touched:
            rule = denies.get(name)
            if not isinstance(rule, dict) or rule.get("kind") != kind:
                raise SystemExit("REFUSING: %s did not come back as kind=%s - not writing" % (name, kind))
        for name in UNCLASSIFIED:
            rule = denies.get(name)
            if isinstance(rule, dict) and rule.get("kind"):
                raise SystemExit("REFUSING: %s was labelled and must not be - not writing" % name)
        # Another writer may have moved this file while we were thinking. Re-read and abort rather than
        # overwrite: three timers own lines in here and the loser of a race is a lost counter.
        if hashlib.sha256(io.open(POLICY, encoding="utf-8").read().encode("utf-8")).hexdigest() \
                != before_hash:
            raise SystemExit("REFUSING: %s changed under us between read and write - re-run" % POLICY)
        bak = POLICY + ".bak-" + SLUG
        if not os.path.exists(bak):
            shutil.copyfile(POLICY, bak)
        mode = os.stat(POLICY).st_mode
        tmp = POLICY + ".tmp-" + SLUG
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, POLICY)
        print("  wrote %s (%d -> %d bytes), backup %s"
              % (POLICY, len(before_text), len(text), bak))

    print("\nphase 3 - the nightly re-check timer")
    install_units()
    return 0


if __name__ == "__main__":
    sys.exit(main())
