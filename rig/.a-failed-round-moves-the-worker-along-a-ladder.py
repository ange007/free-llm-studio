#!/usr/bin/env python3
"""s3 of rig-bridge-2026-09-30-a-fix-round-makes-the-branch-worse-and-nothing-notices: the `strong` room lane
on the gateway, the difficulty-based first rung on the panel, and the ladder in room-failures.

Measured 2026-09-30: room 8d7a5ef7 ran five rounds on gpt-oss-20b; the "stronger reasoning level" of
`stronger_tier()` / `escalation_lane()` served the same weak models as the lane it left.

  gateway (104)   /usr/local/bin/model-plan      + `strong` in AGENT_TIERS / AGENT_LANES / DEFAULT_CATEGORY,
                                                   tier keys `exclude_providers` and `admit`
                  /usr/local/bin/model-refusals  + `strong` in TIERS (a refusing route is denied there too)
                  /etc/litellm/providers.yaml    + `strong` in require_tool_calls / smart_first_tiers,
                                                   and the `tiers.strong` block
  devtools (109)  /usr/local/bin/review-server   + first_rung_lane(): a large task starts on `strong`
                  /usr/local/bin/room-failures   + model_ladder / model_switches (s3) and clean_rounds (s4)
                                                   in every record (record v4)
                  /etc/rig.conf                  + `strong` in CANVAS_LANES (canvas-llm-profiles then makes
                                                   the profile)

The bridge and goal-watch need no patch: `rigcore` (lanes.rotate_worker, common/ladder.py) goes through
`devtools-stacks/rig-core/install --ref <sha>`. config.yaml is never edited here: after this script,
`model-plan --verify` and `model-plan --apply --write` create the `strong` chain.

Usage:  python3 this.py --host gateway|devtools [--root DIR]     (--root prefixes every path, for a rehearsal)
Idempotent; exact anchors; ast/yaml-checked before writing; backup .bak-<slug> beside each file.
"""
import argparse
import ast
import io
import os
import shutil
import sys

SLUG = "a-failed-round-moves-the-worker-along-a-ladder"

MODEL_PLAN = [
    ('''    "reasoning": "agentic",
    "fast": "overall",
''', '''    "reasoning": "agentic",
    # rig-bridge-2026-09-30 s3: the room lane a worker is rotated onto after failed rounds - judged on
    # the same capability the loop needs, but it has to beat the lanes it rotates away from.
    "strong": "agentic",
    "fast": "overall",
'''),
    ('AGENT_TIERS = ("code", "review", "reasoning", "plan", "plan-paid")\n',
     'AGENT_TIERS = ("code", "review", "reasoning", "plan", "plan-paid", "strong")\n'),
    ('AGENT_LANES = ("code", "plan", "review", "reasoning")\n',
     'AGENT_LANES = ("code", "plan", "review", "reasoning", "strong")\n'),
    ('''    if reason:
        item["denied_reason"] = reason
        return False
    # A deployment can only be as real as its key.''', '''    if reason:
        item["denied_reason"] = reason
        return False
    # rig-bridge-2026-09-30 s3: a lane may keep whole providers out (`tiers.<lane>.exclude_providers`).
    # `strong` uses it for cloudflare (owner rule) and the opencode-go subscription (16-27 requests a day
    # belong to `plan-paid` only; the flat-rate rule does not make it free for a lane that is not paid).
    if item.get("provider") in set((tier or {}).get("exclude_providers") or ()):
        item["denied_reason"] = "this lane excludes the %s provider by policy" % item.get("provider")
        return False
    # A deployment can only be as real as its key.'''),
    ('''        item["denied_reason"] = "our benchmark %d/4 — unfit for any tier" % item["bench"]
        return False
    floor = (tier or {}).get("min_quality") or 0''', '''        item["denied_reason"] = "our benchmark %d/4 — unfit for any tier" % item["bench"]
        return False
    # rig-bridge-2026-09-30 s3: `tiers.<lane>.admit` names models a lane keeps below its quality floor
    # (everything above has already passed: deny list, key, context, request cap, benchmark). They can
    # never lead - `clears_strict_floor` still applies the floor - so they only deepen the chain.
    if any(str(pat) in str(item.get("id") or "") for pat in ((tier or {}).get("admit") or ())):
        return True
    floor = (tier or {}).get("min_quality") or 0'''),
]

MODEL_REFUSALS = [
    ('TIERS = ["code", "review", "reasoning", "plan", "plan-paid", "review-static", "arbiter"]\n',
     'TIERS = ["code", "review", "reasoning", "plan", "plan-paid", "review-static", "arbiter", "strong"]\n'),
]

PROVIDERS = [
    ("require_tool_calls:\n- code\n- review\n- reasoning\n- plan\n",
     "require_tool_calls:\n- code\n- review\n- reasoning\n- plan\n- strong\n"),
    ("smart_first_tiers:\n- code\n- plan\n- review\n",
     "smart_first_tiers:\n- code\n- plan\n- strong\n- review\n"),
    ("    min_quality: 80\n    max_step_seconds: 60\n  bulk:\n", '''    min_quality: 80
    max_step_seconds: 60
  # rig-bridge-2026-09-30-a-fix-round-makes-the-branch-worse-and-nothing-notices s3 >>
  # The lane a worker is rotated onto after failed rounds (rigcore.lanes.rotate_worker: own lane ->
  # strong -> plan-paid) and where a large task starts. Free only: it is in neither `paid_tiers` nor
  # `paid_fallback_only`, so the paid providers never enter it, and opencode-go (a flat-rate subscription
  # counted as not-paid above) and cloudflare are kept out by name. It must hold a 70000-token agent
  # request like the other room lanes, so a deployment whose request cap is lower (groq's 7000 on
  # gpt-oss-120b) is excluded by the same `over_request_cap` rule, not by hand. `min_quality` 70 is the
  # bar for LEADING (quality_relief lets a free model just under it into the tail); `admit` keeps
  # nemotron-3-ultra in the tail although the index rates it 20.7 agentic - it can deepen the chain,
  # never lead it, and model-refusals drops it again if it refuses our request size.
  strong:
    request_tokens: 70000
    want: quality
    rating_category: agentic
    min_quality: 70
    max_step_seconds: 90
    exclude_providers: [cloudflare, opencode-go]
    admit: [nemotron-3-ultra-550b-a55b]
  # << rig-bridge-2026-09-30-a-fix-round-makes-the-branch-worse-and-nothing-notices s3
  bulk:
'''),
]

REVIEW_SERVER = [
    ('from rigcore.common.text import _trim_note, latinize\n\n\ndef latest_attempt(task):\n',
     '''from rigcore.common.text import _trim_note, latinize

# rig-bridge-2026-09-30 s3: the worker ladder's first-rung rule (pure, HOST_SAFE). Optional like the
# imports above it - without it every room starts on the profile's own lane, as before.
try:
    import rigcore.common.ladder as _ladder
except Exception as _ladder_error:                                  # noqa: BLE001
    _ladder = None


def first_rung_lane(task_path):
    """(lane, why) the room for this task file should start on: "strong" for an evidently large task
    (`rigcore.common.ladder.first_rung`), "" for the profile's own lane. Never "strong" unless the
    gateway serves it right now, and never an error - a read that fails is the default rung."""
    if _ladder is None or os.environ.get("FIRST_RUNG_OFF"):
        return "", "first rung by difficulty is off"
    try:
        with io.open(task_path, encoding="utf-8", errors="replace") as fh:
            lane, why = _ladder.first_rung(fh.read())
    except Exception as error:                                     # noqa: BLE001
        return "", "task file unreadable (%s) - default rung" % str(error)[:80]
    if not lane:
        return "", why
    try:
        request = urllib.request.Request(LITELLM + "/model/info",
                                         headers={"Authorization": "Bearer " + litellm_key()})
        with urllib.request.urlopen(request, timeout=15) as answer:
            names = {str(m.get("model_name") or "") for m in (json.load(answer).get("data") or [])}
    except Exception as error:                                     # noqa: BLE001
        return "", "gateway lanes unreadable (%s) - default rung" % str(error)[:80]
    if lane not in names:
        return "", "%s is not on the gateway - default rung" % lane
    return lane, why


def latest_attempt(task):
'''),
    ('''            llm["api_key"] = value
            # A witness, and a second belt.''', '''            llm["api_key"] = value
            # s3, first rung by difficulty: an evidently large task starts on `strong` (the same
            # switch_llm that installs the key carries the lane, so no second switch is needed).
            rung, rung_why = first_rung_lane(task_path)
            if rung:
                llm["model"] = re.sub(r"[^/]+$", rung, str(llm["model"]))
            note_action("first rung", "%s/%s" % (project, task),
                        "%s - %s" % (rung or str(llm["model"]).split("/")[-1], rung_why))
            # A witness, and a second belt.'''),
]

ROOM_FAILURES = [
    ('VERSION = 2      # 2: + "deployment"/"deployments"; a v1 record has neither and reads as "<model>@?"\n',
     'VERSION = 4      # 4: + "clean_rounds" (s4 fresh room per round); 3: + "model_ladder"/"model_switches" '
     '(s3 rotation); 2: + "deployment"/"deployments"; a v1 record has neither and reads as "<model>@?"\n'),
    ('        "fix_rounds": goal.get("auto_fix_rounds"),\n',
     '        "fix_rounds": goal.get("auto_fix_rounds"),\n'
     '        "model_ladder": goal.get("model_ladder"), "model_switches": goal.get("model_switches") or [],\n'
     '        "clean_rounds": goal.get("clean_rounds") or [],\n'),
    ('"auto_fix_rounds", "validate_ok", "committed", "escalated")\n',
     '"auto_fix_rounds", "validate_ok", "committed", "escalated", "model_switches", "clean_rounds")\n'),
    ('''    return ("%s `%s` on %s/%s [%s]: %s | evidence: %s"
            % (rec["cid8"], rec.get("task"), rec.get("lane") or "?", rec.get("model") or "?",
               ", ".join(rec.get("classes") or []), trim(rec.get("last_words") or "(no closing message)", 220),
               trim(proof, 240)))
''', '''    hops = " > ".join(["%s" % (s.get("from") or "?") for s in (rec.get("model_switches") or [])[:1]]
                      + [str(s.get("to") or "?") for s in (rec.get("model_switches") or [])])
    return ("%s `%s` on %s/%s [%s]: %s | evidence: %s%s"
            % (rec["cid8"], rec.get("task"), rec.get("lane") or "?", rec.get("model") or "?",
               ", ".join(rec.get("classes") or []), trim(rec.get("last_words") or "(no closing message)", 220),
               trim(proof, 240), ((" | lanes: " + hops) if hops else "")
               + ((" | clean rounds: %d (%s)" % (len(rec["clean_rounds"]), ", ".join(
                   str(c.get("reason") or "?") for c in rec["clean_rounds"][:3]))) if rec.get("clean_rounds") else "")))
'''),
]

RIG_CONF = [
    ('CANVAS_LANES="reasoning code review plan fast bulk"\n', 'CANVAS_LANES="reasoning code review plan fast bulk strong"\n'),
]

TARGETS = {
    "gateway": [("/usr/local/bin/model-plan", MODEL_PLAN, "py"),
                ("/usr/local/bin/model-refusals", MODEL_REFUSALS, "py"),
                ("/etc/litellm/providers.yaml", PROVIDERS, "yaml")],
    "devtools": [("/usr/local/bin/review-server", REVIEW_SERVER, "py"),
                 ("/usr/local/bin/room-failures", ROOM_FAILURES, "py"),
                 ("/etc/rig.conf", RIG_CONF, "conf")],
}


def patch_text(src, edits, path):
    """(new text, state): state is "done" when every hunk is already in, else "applied". Exits on a miss."""
    have = [new in src for _old, new in edits]
    if all(have):
        return src, "done"
    if any(have):
        sys.exit("%s: some hunks are already in and some are not - a partial install, look before going on" % path)
    for old, new in edits:
        n = src.count(old)
        if n != 1:
            sys.exit("%s: anchor found %d times: %r" % (path, n, old[:90]))
        src = src.replace(old, new)
    return src, "applied"


def check(text, kind, path):
    if kind == "py":
        ast.parse(text)
    elif kind == "yaml":
        import yaml
        tier = ((yaml.safe_load(text) or {}).get("tiers") or {}).get("strong") or {}
        assert tier.get("request_tokens") == 70000 and "cloudflare" in (tier.get("exclude_providers") or []), \
            "%s: tiers.strong did not come out as written" % path
    elif kind == "conf":
        assert '"reasoning code review plan fast bulk strong"' in text, path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True, choices=sorted(TARGETS))
    ap.add_argument("--root", default="")
    args = ap.parse_args()
    plan = []
    for path, edits, kind in TARGETS[args.host]:
        real = args.root + path
        src = io.open(real, encoding="utf-8").read()
        text, state = patch_text(src, edits, real)
        check(text, kind, real)
        plan.append((real, text, state))
    for real, text, state in plan:
        if state == "done":
            print("%s: already installed" % real)
            continue
        shutil.copy2(real, real + ".bak-" + SLUG)
        tmp = real + ".tmp-" + SLUG
        io.open(tmp, "w", encoding="utf-8", newline="\n").write(text)
        shutil.copymode(real, tmp)
        os.replace(tmp, real)
        assert io.open(real, encoding="utf-8").read() == text
        print("%s: installed (backup %s.bak-%s)" % (real, real, SLUG))


if __name__ == "__main__":
    main()
