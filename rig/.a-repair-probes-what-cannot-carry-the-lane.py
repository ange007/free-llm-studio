#!/usr/bin/env python3
"""`model-repair` stops asking deployments that cannot carry a lane, and stops pinning them onto one.

Measured on the gateway 2026-09-23 (spend log 09-15..23, journals):

* **Speech sent as chat.** 76 of 76 master-key calls to `transcribe` (`groq/whisper-large-v3-turbo`,
  `model_info.mode: audio_transcription`) fell inside a `model-repair` run - 12 on 09-22 alone, every one
  refused "does not support chat completions". The substitute search probes every free alias
  (`candidates()`), and nothing asked what kind of deployment an alias is.
* **A model that no longer exists.** 58 of 61 calls to `qwen-groq` (`groq/qwen/qwen3.6-27b`, 404 "does
  not exist") were the same search, pass after pass, until the alias left the config on 09-19. A 404 was
  forgotten the moment the pass ended.
* **A 20-a-day model at the head of an agent lane.** 592 of the 623 attempts in 24 h on
  `gemini-3.6-flash` / `gemini-3.5-flash` (`model_capacity: 20` each) were rooms on `reasoning`, 04:00-09:00
  EEST 09-22: `model-repair` had pinned `reasoning -> gemini36` (and later `gemini`, and `code`/`review`
  -> `gemini36`) because they passed one tool-call probe, which says nothing about 1,300 calls a day.
  `model-daily-cap` did see it ("removed gemini/gemini-3.6-flash: 70 of 20", then 133, 235) and wrote the
  deny, but a `pin_head` entry outranks a deny in the planner, and its re-plan was refused whole anyway
  ("1 lane(s) would be left with no deployment at all: review"), so the config kept the pin for hours.

The fix, all in `model-repair` (the planner is not touched):

* `unfit_substitute()` - a candidate is not asked, and an existing pin of ours is lifted, when it is not a
  chat deployment, when the policy's `deny` names it for this lane and the deny is still in force, or when
  its `model_capacity` per day is below what the lane carries (today's calls on the lane from
  usage.json `day.rows`, and never less than `MIN_SUBSTITUTE_PER_DAY`).
* `remember_gone()` - a 404 / "does not exist" / "does not support chat completions" answer is written to
  the state file with the route it was for, and that alias is not asked again for `GONE_DAYS` while it
  still points at the same route.

Idempotent; `<file>.bak-a-repair-probes-what-cannot-carry-the-lane` first (only if absent); `ast.parse`
before install; temp file + fsync + `os.replace`, mode kept; asserted afterwards (including a dry call of
the new filter against the live config and policy).
"""
import ast
import hashlib
import os
import subprocess
import sys
import tempfile

SLUG = "a-repair-probes-what-cannot-carry-the-lane"
TARGET = "/usr/local/bin/model-repair"
MARK = "def unfit_substitute("

A_OLD = '''LAST_SCOPE = {}
'''
A_NEW = '''LAST_SCOPE = {}

# The last refusal per alias as (HTTP status, body). A 404 "does not exist" and "does not support chat
# completions" are facts about a deployment, not about this minute - see `remember_gone`.
LAST_REFUSAL = {}
# An alias that answered that way is not asked again for this long while it points at the same route.
# Measured 2026-09-23: 58 probes of `qwen-groq` (404 "does not exist") and 76 of `transcribe` (a speech
# model, "does not support chat completions") in eight days, all of them this tool's substitute search.
GONE_DAYS = 7
# What a substitute has to be able to carry, per day, before it may be pinned at the head of a lane. A
# tool-call probe proves the model answers once; `reasoning` carried 1,320 calls on 2026-09-22, and the
# 20-a-day gemini-3.6-flash pinned there took 592 attempts at a 5.5% success rate.
MIN_SUBSTITUTE_PER_DAY = 200
USAGE = "/etc/litellm/usage.json"
'''

B_OLD = '''    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=patience) as response:
            data = json.load(response)
            served = response.headers.get("x-litellm-model-name") or ""
    except urllib.error.HTTPError as e:
        detail, scope = why_refused(e.read()[:1200])
        LAST_SCOPE[alias] = scope
'''
B_NEW = '''    started = time.time()
    LAST_REFUSAL.pop(alias, None)
    try:
        with urllib.request.urlopen(request, timeout=patience) as response:
            data = json.load(response)
            served = response.headers.get("x-litellm-model-name") or ""
    except urllib.error.HTTPError as e:
        raw = e.read()[:1200]
        LAST_REFUSAL[alias] = (e.code, raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw))
        detail, scope = why_refused(raw)
        LAST_SCOPE[alias] = scope
'''

C_OLD = '''def replan(tier, verify=True, timeout=1500):
'''
C_NEW = '''def deployment_modes():
    """alias -> `model_info.mode` where the config names one (`audio_transcription`, `embedding`, ...)."""
    out, alias = {}, None
    try:
        lines = io.open(CONFIG, encoding="utf-8").readlines()
    except OSError:
        return out
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("- model_name:"):
            alias = stripped.split(":", 1)[1].strip()
        elif alias and stripped.startswith("mode:"):
            out[alias] = stripped.split(":", 1)[1].split("#", 1)[0].strip().strip("'\\"")
    return out


_POLICY_DOC = {}


def policy_doc():
    if "d" not in _POLICY_DOC:
        try:
            import yaml
            _POLICY_DOC["d"] = yaml.safe_load(io.open(POLICY, encoding="utf-8")) or {}
        except Exception:                                         # noqa: BLE001 - then no rule applies
            _POLICY_DOC["d"] = {}
    return _POLICY_DOC["d"]


def lane_calls_today(tier):
    """Calls on this lane in usage.json's `day.rows` (the lane's own alias, every model that served it)."""
    try:
        rows = ((json.load(io.open(USAGE, encoding="utf-8")) or {}).get("day") or {}).get("rows") or []
    except Exception:                                             # noqa: BLE001
        return 0
    total = 0
    for row in rows:
        if str(row.get("alias") or "") == tier:
            try:
                total += int(row.get("calls") or 0)
            except (TypeError, ValueError):
                pass
    return total


def unfit_substitute(name, route, tier, state):
    """Why `name` must not stand in for `tier` - or '' when nothing rules it out before a probe.

    Asked before a probe, so the question costs no request: the config says what kind of deployment it
    is, the policy says whether it is denied and how many requests a day it has, and the state file says
    whether it answered "does not exist" within `GONE_DAYS`.
    """
    mode = deployment_modes().get(name)
    if mode and mode != "chat":
        return "a %s deployment, not chat" % mode
    gone = ((state or {}).get("gone") or {}).get(name) or {}
    if gone and gone.get("route") == route and time.time() - float(gone.get("at") or 0) < GONE_DAYS * 86400:
        return "answered %s on %s" % (str(gone.get("detail") or "not found")[:50],
                                      time.strftime("%m-%d", time.localtime(float(gone.get("at") or 0))))
    policy = policy_doc()
    short = str(route or name).split("/")[-1].replace(":free", "")
    today = datetime.date.today().isoformat()
    for key in (short, name):
        rule = (policy.get("deny") or {}).get(key)
        if not isinstance(rule, dict):
            continue
        tiers = rule.get("tiers")
        until = str(rule.get("until") or "")
        if (not tiers or tier in tiers) and (not until or until >= today):
            return "denied: %s" % str(rule.get("reason") or "in the policy")[:60]
    capacity = policy.get("model_capacity") or {}
    per_day = capacity.get(short, capacity.get(name))
    if per_day is not None:
        try:
            per_day = int(per_day)
        except (TypeError, ValueError):
            per_day = None
    if per_day is not None:
        need = max(MIN_SUBSTITUTE_PER_DAY, lane_calls_today(tier))
        if per_day < need:
            return "%d requests a day cannot carry %s (needs %d)" % (per_day, tier, need)
    return ""


GONE_MARKS = ("does not exist", "does not support chat", "model_not_found", "not a chat model",
              "no such model", "model not found")


def remember_gone(name, route, state):
    """Record an alias whose deployment is not there, or is not a chat model, so the next pass skips it."""
    status, body = LAST_REFUSAL.get(name) or (0, "")
    text = str(body).lower()
    mark = next((m for m in GONE_MARKS if m in text), "")
    if status != 404 and not mark:
        return False
    state.setdefault("gone", {})[name] = {"route": route, "at": time.time(),
                                          "detail": "HTTP %s %s" % (status, mark or "not found")}
    say("      %s is not asked again for %d days: HTTP %s %s" % (name, GONE_DAYS, status, mark or "not found"))
    return True


def replan(tier, verify=True, timeout=1500):
'''

D_OLD = '''        routes, cat = alias_routes(), catalogue()
        alive = []
        for name in candidates():
            calls, served, took, detail = probe(name, key, 15)
            if not calls:
                continue
            score = quality_of(routes.get(name, name), cat, category)
            alive.append((0 if (score or 0) >= floor else 1, took, name, served, score))
'''
D_NEW = '''        routes, cat = alias_routes(), catalogue()
        alive, passed_over = [], []
        for name in candidates():
            # Asked of the config and the policy first, which costs nothing: a speech model, a model the
            # policy denies this lane, or a 20-a-day allowance at the head of a lane that carries hundreds.
            unfit = unfit_substitute(name, routes.get(name, name), tier, state)
            if unfit:
                passed_over.append("%s (%s)" % (name, unfit))
                continue
            calls, served, took, detail = probe(name, key, 15)
            if not calls:
                remember_gone(name, routes.get(name, name), state)
                continue
            score = quality_of(routes.get(name, name), cat, category)
            alive.append((0 if (score or 0) >= floor else 1, took, name, served, score))
        if passed_over:
            say("      not asked, %d: %s%s" % (len(passed_over), "; ".join(passed_over[:6]),
                                              " ..." if len(passed_over) > 6 else ""))
'''

E_OLD = '''    routes = alias_routes()
    for tier, info in list(pins.items()):
        was = str(info.get("was") or "")
        if not was:
            continue
'''
E_NEW = '''    routes = alias_routes()
    for tier, info in list(pins.items()):
        # A pin that should never have been written is not kept until the model it replaced comes back:
        # on 2026-09-22 `reasoning -> gemini36` (20 a day) stayed while rooms spent 592 attempts on it.
        pinned = str(info.get("model") or "")
        unfit = unfit_substitute(pinned, routes.get(pinned, pinned), tier, state) if pinned else ""
        if unfit:
            say("  the pin on %s -> %s cannot stay: %s" % (tier, pinned, unfit))
            if dry_run:
                continue
            if unpin(tier):
                replan(tier, verify=False)
                settle("the pin on %s -> %s was lifted: %s" % (tier, pinned, unfit[:60]))
            pins.pop(tier, None)
            continue
        was = str(info.get("was") or "")
        if not was:
            continue
'''

PROOF = r'''
import sys, json, importlib.util, importlib.machinery
loader = importlib.machinery.SourceFileLoader("model_repair_proof", sys.argv[1])
spec = importlib.util.spec_from_loader("model_repair_proof", loader)
m = importlib.util.module_from_spec(spec)
loader.exec_module(m)
routes = m.alias_routes()
state = m.state_read()
rows = {}
for tier in m.TIERS:
    for name in m.candidates():
        why = m.unfit_substitute(name, routes.get(name, name), tier, state)
        if why:
            rows.setdefault(name, why)
print(json.dumps({"candidates": len(m.candidates()), "ruled_out": rows}, indent=1, ensure_ascii=False))
'''


def md5(data):
    return hashlib.md5(data.encode("utf-8")).hexdigest()


def edit(text, old, new, name):
    found = text.count(old)
    if found != 1:
        sys.exit("anchor miss in %s: expected 1, found %d" % (name, found))
    return text.replace(old, new)


def main():
    text = open(TARGET, encoding="utf-8").read()
    if MARK in text:
        print("model-repair: already patched")
        new = text
    else:
        new = text
        for old, rep, name in ((A_OLD, A_NEW, "LAST_SCOPE"), (B_OLD, B_NEW, "probe HTTPError"),
                               (C_OLD, C_NEW, "def replan"), (D_OLD, D_NEW, "substitute loop"),
                               (E_OLD, E_NEW, "recover_pins loop")):
            new = edit(new, old, rep, name)
        ast.parse(new)
        mode = os.stat(TARGET).st_mode & 0o7777
        bak = TARGET + ".bak-" + SLUG
        if not os.path.exists(bak):
            with open(bak, "w", encoding="utf-8") as out:
                out.write(text)
            os.chmod(bak, mode)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(TARGET), prefix=".model-repair.")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(new)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, TARGET)
        print("installed %s md5 %s (mode %o)" % (TARGET, md5(new), mode))

    on_disk = open(TARGET, encoding="utf-8").read()
    ast.parse(on_disk)
    for needle in ("def unfit_substitute(", "def remember_gone(", "LAST_REFUSAL.pop(alias, None)",
                   "unfit = unfit_substitute(name, routes.get(name, name), tier, state)",
                   "the pin on %s -> %s cannot stay", "remember_gone(name, routes.get(name, name), state)"):
        assert on_disk.count(needle) == 1, needle
    assert os.access(TARGET, os.X_OK)
    # -B: loading the tool as a module must not leave a __pycache__ beside it in /usr/local/bin.
    done = subprocess.run([sys.executable, "-B", "-c", PROOF, TARGET], capture_output=True, text=True, timeout=60)
    print(done.stdout.strip() or done.stderr.strip()[-600:])
    assert done.returncode == 0, "the filter does not run against the live config"
    print("assertions passed; md5 model-repair %s" % md5(on_disk))


if __name__ == "__main__":
    main()
