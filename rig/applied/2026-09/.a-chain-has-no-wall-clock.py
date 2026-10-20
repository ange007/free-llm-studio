#!/usr/bin/env python3
"""Give one request's whole walk through its fallback chain a wall clock, not only each link on its own
(rig-model-2026-09-24-a-chain-has-no-wall-clock.md).

Measured on the live gateway (LXC 104, litellm 1.99.0):

  * `stream_deadline.py` (rig-model-2026-09-23-a-120-second-link-held-a-room-for-eight-minutes) already
    bounds one chain link at its row's `timeout`. One streamed hard-reasoning request to `code-fb3`,
    2026-09-23 23:36:40-23:53:00 EEST, still took 980 s and ended with no answer: five links, each bounded
    on its own, nothing bounding the sum - glm-5.3 cut at 120 s, laguna-s-2.1 cut at 120 s, then nothing in
    the log until gpt-oss-20b was cut at 120 s roughly nine minutes later, and ling-3.0-flash-sante
    streamed reasoning to the end.
  * A lane head is deliberately not bounded by stream_deadline.py (`LINKS_ONLY`): measured 2026-09-23
    20:46:55 UTC, cutting room fcb9d475's `code` head and its twin at 120 s each cost 240 s before
    `code-fb2` answered at 261 s.
  * Nothing in LiteLLM 1.99 bounds the sum either: `router_settings.timeout` and a row's `timeout` reach
    httpx as a per-read timeout of one attempt; `max_fallbacks` counts links, not seconds; `num_retries: 2`
    and the retry policy multiply every link; `grep wait_for router.py router_utils/
    fallback_event_handlers.py` is empty.

Whose patience the bound is taken from - the room's, because a room is the caller that pays for it: the
agent server's LLM client (openhands-sdk 1.49.3 in `agent-canvas`, read from the running container) waits
300 s per attempt; `rpm_gate.py` may hold a call up to 30 s before the router starts it; so the chain gets
300 - 30 - 30 = 240 s from its first attempt (30 s margin for the answer to travel back and the proxy's own
pre-call work) - two of the agent lanes' 120 s link timeouts, so a head plus one full link still fit.

What this installs:

  1. `/etc/litellm/chain_deadline.py` (new file, verbatim below) - one `rig_chain` record per request in
     its metadata. The first attempt stamps the clock; `Router.make_call` refuses to open a further attempt
     once less than `CHAIN_MIN_LINK_SECONDS` (20 s - model-repair's own patience for a tool call) is left,
     ending the walk with the last real error a link raised (or a plain Timeout when there was none);
     `Router._get_timeout` caps every attempt's own timeout at what is left of the budget, so a 120 s row
     opened late in the chain cannot itself hold the request past 240 s; a stopped retry is not slept
     before; and `stream_deadline.py`, already installed, asks this module's `chain_deadline_of()` so a
     stream that has not started answering is cut into the same fallback path once the chain deadline
     (not only the link's own timeout) has passed. It never refuses a first attempt, never touches a
     request that finishes inside the budget, and a stream that has started answering is never cut.
  2. `model-plan` lists `chain_deadline.handler` in `litellm_settings.callbacks` whenever the module is
     installed, the same way it already does for `stream_deadline.handler` and `local_window.handler` - so
     a replan keeps it without a second manual step.

Proven synthetically (not yet against live traffic - see the task file for what that still owes): a chain
of three fake-upstream links, each declaring a 100 s row `timeout`, with `CHAIN_DEADLINE_SECONDS=6` and
`CHAIN_MIN_LINK_SECONDS=1`, an upstream that never answers within any attempt's timeout stopped the whole
request at ~6.4 s (one capped attempt, no second or third link ever opened) instead of the ~300 s three
uncapped 100 s timeouts would have cost; a fast-answering chain under the same patch answered in ~0.01 s,
untouched.

Usage: .a-chain-has-no-wall-clock.py [MODEL_PLAN] [CHAIN_DEADLINE_TARGET]
  (defaults /usr/local/bin/model-plan, /etc/litellm/chain_deadline.py)
Idempotent: exits 0 with "already installed" when the module is in place and byte-identical and
model-plan carries the hook; exits 1 on any anchor miss, a different file already at the target path, or a
partial install, writing nothing in that case.
"""
import ast
import hashlib
import os
import shutil
import sys
import tempfile

SLUG = "a-chain-has-no-wall-clock"
MP_PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/model-plan"
CD_PATH = sys.argv[2] if len(sys.argv) > 2 else "/etc/litellm/chain_deadline.py"
HERE = os.path.dirname(os.path.abspath(__file__))
# The mirror committed alongside stream_deadline.py and local_window.py (rig-repo-31: devtools-stacks/
# litellm/* tracks the live scripts on LXC 104 one-for-one) is the source of truth, not a second copy
# duplicated into rig/ - an env var lets a run from outside this checkout point at a copy placed beside
# the script instead.
CD_SOURCE = os.environ.get("CHAIN_DEADLINE_SOURCE") or os.path.join(
    HERE, "..", "devtools-stacks", "litellm", "chain_deadline.py")

MP_ANCHOR = '''    settings["callbacks"] = list(callbacks) + [STREAM_DEADLINE_CALLBACK]
    return True
# << provider-limits


def local_context_fallbacks(cfg):
'''
MP_NEW = '''    settings["callbacks"] = list(callbacks) + [STREAM_DEADLINE_CALLBACK]
    return True
# << provider-limits


# a-chain-has-no-wall-clock >>
CHAIN_DEADLINE_MODULE = "/etc/litellm/chain_deadline.py"
CHAIN_DEADLINE_CALLBACK = "chain_deadline.handler"


def chain_deadline_hooked(cfg):
    """List `chain_deadline.handler` in litellm_settings.callbacks when the module is installed. Returns
    True when it had to be added. Why: one streamed request walked five links for 980 s (2026-09-23), each
    bounded, the sum not; the module gives a request 240 s of a room's 300 s patience (its docstring).
    """
    if not os.path.exists(CHAIN_DEADLINE_MODULE):
        return False
    settings = cfg.setdefault("litellm_settings", {}) or {}
    cfg["litellm_settings"] = settings
    callbacks = settings.get("callbacks") or []
    if isinstance(callbacks, str):
        callbacks = [callbacks]
    if CHAIN_DEADLINE_CALLBACK in callbacks:
        return False
    settings["callbacks"] = list(callbacks) + [CHAIN_DEADLINE_CALLBACK]
    return True
# << a-chain-has-no-wall-clock


def local_context_fallbacks(cfg):
'''

MP_CALL_ANCHOR = '''    # provider-limits >>
    if stream_deadline_hooked(cfg):
        print("   %s added to litellm_settings.callbacks: a streamed call with no answer by its row's "
              "timeout moves to the fallbacks" % STREAM_DEADLINE_CALLBACK)
    # << provider-limits
    mirrored = local_context_fallbacks(cfg)
'''
MP_CALL = '''    # provider-limits >>
    if stream_deadline_hooked(cfg):
        print("   %s added to litellm_settings.callbacks: a streamed call with no answer by its row's "
              "timeout moves to the fallbacks" % STREAM_DEADLINE_CALLBACK)
    # << provider-limits
    if chain_deadline_hooked(cfg):                # a-chain-has-no-wall-clock
        print("   %s added to litellm_settings.callbacks: a request stops opening links once its chain "
              "budget is spent" % CHAIN_DEADLINE_CALLBACK)
    mirrored = local_context_fallbacks(cfg)
'''

MARK = "a-chain-has-no-wall-clock"
MP_EDITS = [("hook", MP_ANCHOR, MP_NEW), ("call site", MP_CALL_ANCHOR, MP_CALL)]


def install_module():
    """Install /etc/litellm/chain_deadline.py verbatim from the copy beside this script."""
    with open(CD_SOURCE, encoding="utf-8") as fh:
        new_text = fh.read()
    ast.parse(new_text)
    new_hash = hashlib.sha256(new_text.encode("utf-8")).hexdigest()
    if os.path.exists(CD_PATH):
        with open(CD_PATH, encoding="utf-8") as fh:
            current = fh.read()
        if hashlib.sha256(current.encode("utf-8")).hexdigest() == new_hash:
            print("already installed: %s" % CD_PATH)
            return True
        if "class ChainDeadline(CustomLogger):" not in current:
            print("%s exists and is not this module - not overwriting; move it aside first" % CD_PATH)
            return False
        backup = CD_PATH + ".bak-" + SLUG
        if not os.path.exists(backup):
            shutil.copy2(CD_PATH, backup)
    mode = 0o644
    if os.path.exists(CD_PATH):
        mode = os.stat(CD_PATH).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(CD_PATH)) or ".", prefix=".chain_deadline.")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new_text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, CD_PATH)
    with open(CD_PATH, encoding="utf-8") as fh:
        check = fh.read()
    ast.parse(check)
    assert hashlib.sha256(check.encode("utf-8")).hexdigest() == new_hash, "post-install: hash mismatch"
    print("installed %s" % CD_PATH)
    return True


def install_hook():
    with open(MP_PATH, encoding="utf-8") as fh:
        text = fh.read()
    if text.count(MARK) >= 3:
        print("already installed in %s" % MP_PATH)
        return True
    if MARK in text:
        print("a partial install of %s is in %s - restore %s.bak-%s first" % (SLUG, MP_PATH, MP_PATH, SLUG))
        return False
    for label, anchor, new in MP_EDITS:
        if text.count(anchor) != 1:
            print("anchor miss (%s): %d copies in %s" % (label, text.count(anchor), MP_PATH))
            return False
        text = text.replace(anchor, new, 1)
    ast.parse(text)
    backup = MP_PATH + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(MP_PATH, backup)
    mode = os.stat(MP_PATH).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(MP_PATH)), prefix=".model-plan.")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, MP_PATH)
    with open(MP_PATH, encoding="utf-8") as fh:
        check = fh.read()
    ast.parse(check)
    assert check.count(MARK) >= 3, "post-install: marker count %d" % check.count(MARK)
    assert "def chain_deadline_hooked(cfg):" in check, "post-install: hook function missing"
    assert "if chain_deadline_hooked(cfg):" in check, "post-install: call site missing"
    assert (os.stat(MP_PATH).st_mode & 0o7777) == mode, "post-install: mode changed"
    print("installed in %s (backup %s)" % (MP_PATH, backup))
    return True


def main():
    ok_module = install_module()
    ok_hook = install_hook()
    return 0 if (ok_module and ok_hook) else 1


if __name__ == "__main__":
    sys.exit(main())
