# -*- coding: utf-8 -*-
"""`rig-model-63`: install the per-lane admission gate, and make it survive the next plan.

Measured on the live gateway (LXC 104, litellm 1.99.0, `/etc/litellm/config.yaml` written 2026-09-14
00:10), from `LiteLLM_SpendLogs`:

  * last 24 h - 3645 rows, 371 failures, 92 of them a rate-limit class = **24.8%**. Broken out:
    `RateLimitError` 66 (a provider's own 429), `RouterRateLimitError` 14 + `RouterRateLimitErrorBasic`
    12 (this router refusing before it sent anything).
  * last 7 days - 10340 failures, 7985 rate-limit = **77.2%**, the historic figure. The 24-hour number
    is lower because the fallback chains were only repaired on 2026-09-13 (`rig-model-54`).
  * the lanes that refuse are `review` (54 of 708 rows), `reasoning` (18 of 1673), `plan` (7 of 81);
    none of the three declares an `rpm`. The lanes that hit *this router's* ceiling all declare
    `rpm: 1`: `codestral`, `mistral-large`, `nemo-mistral`, `nemotron-ultra-nim`, `review-was`.
  * 26 of 78 aliases declare an `rpm` at all, 24 of those declare `rpm: 1`.

Nothing anywhere in that path waits: `router_settings` carries `cooldown_time: 60` and
`allowed_fails_policy`, so a saturated lane's only outcomes today are an instant 429 or a fallback to
another lane. `rpm_gate.py` adds the third: a bounded, FIFO wait for the agent server's own traffic, and
for nothing else. Its own docstring carries the reasoning and the bounds; this script only installs it.

Three things are changed, and each is skipped when it is already done:

  1. `/etc/litellm/rpm_gate.py` - the module itself, taken from the repo mirror rather than embedded
     here, so the file that is reviewed and the file that is installed are the same bytes. Given as
     `--module`; defaults to `rpm_gate.py` beside this script.
  2. `/etc/litellm/config.yaml` - `rpm_gate.handler` appended to `litellm_settings.callbacks`, *after*
     `strip_thinking.handler`. The order matters: `ProxyLogging.pre_call_hook` runs the callbacks in
     list order and its `try` catches only `SensitiveDataRouteException`, so a raising callback both
     kills the request and skips everyone after it. `strip_thinking` raises `max_tokens` before
     `enable_pre_call_checks` reads it, so it goes first; the gate, which is the one that can await,
     goes second. The splice is textual so the rest of the file is left byte-for-byte alone.
  3. `/usr/local/bin/model-bootstrap` - it writes a fresh `config.yaml` from scratch with
     `config["litellm_settings"] = {"callbacks": ["strip_thinking.handler"]}`, which would silently drop
     the gate on any future bootstrap. `model-plan` and `model-autoroute` do not have this problem -
     they `yaml.safe_load` the existing file and `yaml.safe_dump` it back, so `litellm_settings` passes
     through untouched - but that is verified by running a real `model-plan --apply --write`
     afterwards rather than assumed, because this rig has been bitten by exactly this before
     (`rig-model-37`).

Every file replaced is backed up as `<name>.bak-a-lane-with-no-budget-waits` with its mode read before
the write and restored before the rename - a sibling tool once lost its executable bit to that sequence
and systemd answered 203/EXEC for it.
"""
import argparse
import ast
import os
import sys

GUARD = "rpm_gate.handler"
SLUG = ".bak-a-lane-with-no-budget-waits"

CALLBACKS_OLD = """  callbacks:
  - strip_thinking.handler
"""
CALLBACKS_NEW = """  callbacks:
  - strip_thinking.handler
  - rpm_gate.handler
"""

BOOTSTRAP_OLD = '''    hook = "/etc/litellm/strip_thinking.py"
    if os.path.exists(hook):
        config["litellm_settings"] = {"callbacks": ["strip_thinking.handler"]}
        say("  strip_thinking is wired: the heads reason out loud and it takes that out of the answer")
    else:
        say("  strip_thinking.py is not in /etc/litellm - answers may contain the model's thinking")'''

BOOTSTRAP_NEW = '''    # rig-model-63: both hooks are wired here, in this order. `ProxyLogging.pre_call_hook` walks
    # `callbacks` in list order and its `try` catches only `SensitiveDataRouteException`, so a raising
    # callback kills the request *and* skips everyone after it. `strip_thinking` raises `max_tokens`
    # before `enable_pre_call_checks` reads it, so it must run first; `rpm_gate` is the one that can
    # await, so it runs second. Writing only the first of the two - which this did until 2026-09-14 -
    # silently removes the admission gate from a rebootstrapped rig.
    wired = []
    for name, module, why in (
        ("strip_thinking.handler", "/etc/litellm/strip_thinking.py",
         "the heads reason out loud and it takes that out of the answer"),
        ("rpm_gate.handler", "/etc/litellm/rpm_gate.py",
         "a lane with no rpm budget waits a bounded moment instead of refusing"),
    ):
        if os.path.exists(module):
            wired.append(name)
            say("  %s is wired: %s" % (name.split(".")[0], why))
        else:
            say("  %s is not in /etc/litellm - %s will not happen" % (os.path.basename(module), why))
    if wired:
        config["litellm_settings"] = {"callbacks": wired}'''


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def place(path, text, label):
    """Write `text` to `path`, keeping the old copy and the old mode. Returns 1 if anything changed."""
    if os.path.exists(path) and read(path) == text:
        print("  %s: already what it should be - skipped" % os.path.basename(path))
        return 0
    mode = os.stat(path).st_mode & 0o7777 if os.path.exists(path) else 0o644
    if os.path.exists(path):
        with open(path + SLUG, "w", encoding="utf-8", newline="") as backup:
            backup.write(read(path))
    tmp = path + ".tmp-rm63"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("  %s: %s (mode %o kept, backup at %s)"
          % (os.path.basename(path), label, mode, os.path.basename(path) + SLUG))
    return 1


def install_module(source, target):
    if not os.path.isfile(source):
        raise SystemExit("  [!!] %s: the module to install is not there" % source)
    text = read(source)
    ast.parse(text)                    # refuse to install something that does not even parse
    if "class RpmGate" not in text or "handler = RpmGate()" not in text:
        raise SystemExit("  [!!] %s: this is not rpm_gate.py" % source)
    return place(target, text, "the admission gate is installed")


def register(path):
    if not os.path.isfile(path):
        print("  [!!] %s: not here" % path)
        return 0
    text = read(path)
    if GUARD in text:
        print("  %s: already registers %s - skipped" % (os.path.basename(path), GUARD))
        return 0
    if text.count(CALLBACKS_OLD) != 1:
        raise SystemExit("  [!!] %s: the callbacks block is not where it was (%d matches), refusing to "
                         "guess" % (path, text.count(CALLBACKS_OLD)))
    text = text.replace(CALLBACKS_OLD, CALLBACKS_NEW, 1)
    import yaml
    parsed = yaml.safe_load(text)      # refuse to produce something the proxy cannot parse
    got = ((parsed or {}).get("litellm_settings") or {}).get("callbacks")
    if got != ["strip_thinking.handler", "rpm_gate.handler"]:
        raise SystemExit("  [!!] %s: after the splice the callbacks read %r, not the two expected"
                         % (path, got))
    return place(path, text, "rpm_gate.handler is registered after strip_thinking.handler")


def bootstrap(path):
    if not os.path.isfile(path):
        print("  [!!] %s: not here" % path)
        return 0
    text = read(path)
    if "rig-model-63" in text:
        print("  %s: already carries rig-model-63 - skipped" % os.path.basename(path))
        return 0
    if text.count(BOOTSTRAP_OLD) != 1:
        raise SystemExit("  [!!] %s: the strip_thinking wiring is not where it was (%d matches), "
                         "refusing to guess" % (path, text.count(BOOTSTRAP_OLD)))
    text = text.replace(BOOTSTRAP_OLD, BOOTSTRAP_NEW, 1)
    ast.parse(text)
    return place(path, text, "a fresh bootstrap now wires both hooks, in order")


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--module", default=os.path.join(here, "rpm_gate.py"),
                        help="the rpm_gate.py to install")
    parser.add_argument("--target", default="/etc/litellm/rpm_gate.py")
    parser.add_argument("--config", default="/etc/litellm/config.yaml")
    parser.add_argument("--model-bootstrap", default="/usr/local/bin/model-bootstrap")
    args = parser.parse_args()
    # An empty path means "not this one, here". The gateway has no `model-bootstrap` installed - it is a
    # fresh-rig tool and lives only in the repo - and the repo has no live `config.yaml` to register
    # against, so the three targets are not always all on the same machine.
    changed = install_module(args.module, args.target) if args.target else 0
    changed += register(args.config) if args.config else 0
    changed += bootstrap(args.model_bootstrap) if args.model_bootstrap else 0
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
