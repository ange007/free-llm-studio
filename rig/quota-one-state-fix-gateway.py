#!/usr/bin/env python3
"""quota-one-state-fix: two regressions of rig/quota-one-state-gateway.py, for the gateway (LXC 104). Incremental: the 'from' md5 is the
file that script installed.

Measured on LXC 104 on 2026-10-05 after quota-one-state was installed, `model-plan --apply` preview:

  1. `last-chance` came out EMPTY. The live providers.yaml ends with `last_chance:` followed by the panel's own switched-off entries
     (`sambanova: false`, `github_copilot: false`, `modelscope: false`: `provider-apply` keeps an entry it switched off as `false`).
     The install script's membership test was `name in block`, which a `false` entry satisfies, so it left Copilot where the panel
     had put it: OFF. The planner reads `false` as not a member, so the lane was empty and the page showed the toggle unchecked.
     This patch turns that one line into `github_copilot: 1` (or adds it when it is absent), by anchor, and checks the result
     with yaml.safe_load: `last_chance` and `lead` both list github_copilot with a truthy value, no key twice.
  2. The room lanes `reasoning`, `code` and `review` took ModelScope models whose tool calling nobody showed (Qwen3.7-Max,
     Qwen3.8-Omni-Flash, MiniMax-M3): once the spent OpenRouter free band left the pool the chains had room, and a model with no
     claim, no measurement and no confirming probe was taken as the filler behind the proven links. model-plan now keeps such a
     model out of every lane that needs tool calls when its provider's tools are settled model by model (an inherited tool call or
     a stored probe verdict under its key).

Installs model-plan (/usr/local/bin) and patches /etc/litellm/providers.yaml by anchor (the panel writes it: no whole-file md5).
A file at neither its 'from' nor its 'to' md5 stops the run with nothing written. Writes only with --apply, under the planner's
/run/model-plan.lock, first backup `<file>.bak-quota-fix`, "already installed" on a second run, --rollback restores. Nothing is
restarted here: the steps are printed.

Usage:  python3 quota-one-state-fix-gateway.py [--source-dir DIR | --source-tar PATH|-] [--root DIR] [--apply]
        python3 quota-one-state-fix-gateway.py --rollback [--root DIR] [--apply]
"""
import argparse
import hashlib
import io
import os
import re
import shutil
import sys
import tarfile
import tempfile
import time

SLUG = "quota-fix"
L = "devtools-stacks/litellm/"
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("QUOTA_FIX_LOCK_WAIT", "1700"))
POLICY = "/etc/litellm/providers.yaml"
MEMBER = "github_copilot"
MEMBER_LINE = "  github_copilot: 1   # lane membership (a scarce allowance: the last link)\n"
# (repo file, live path, accepted 'from' md5s): what quota-one-state-gateway.py installed (= repo 1b0ed9b / 6640a5f)
FILES = [(L + "last_chance.py", "/etc/litellm/last_chance.py", ("9a8455e03ec7ee06aef5a12bf4068ef4",)),    # the docstring: what a mark saves
         (L + "model-plan", "/usr/local/bin/model-plan", ("bceceac74e709fbc704301c44f92c761",))]

STEPS = """
Installed (under /run/model-plan.lock). Nothing is restarted yet. As root on the gateway:
  1. read-only:  LITELLM_POLICY=/etc/litellm/providers.yaml model-plan --check --no-verify | sed -n '/^== last-chance/,/^$/p;/^== lead/,/^$/p'
       want: github_copilot as the last link of `lead` and of `last-chance` (scarce: after the free links);
             in `reasoning`, `code`, `review`: no Qwen-Ambassador/Qwen3.7-Max, Qwen3.8-Omni-Flash or MiniMax/MiniMax-M3
  2. model-plan --apply --write        (reloads litellm)
  3. grep -n -A4 '^last_chance:' /etc/litellm/providers.yaml     (github_copilot: 1)
Rollback: python3 quota-one-state-fix-gateway.py --rollback --apply
"""


class PolicyError(Exception):
    pass


def md5_bytes(data):
    return hashlib.md5(data).hexdigest()


def md5_of(path):
    with io.open(path, "rb") as handle:
        return md5_bytes(handle.read())


def write(real, data):
    backup = real + ".bak-" + SLUG
    if os.path.exists(real) and not os.path.exists(backup):
        shutil.copy2(real, backup)
    mode = os.stat(real).st_mode & 0o7777 if os.path.exists(real) else 0o644
    tmp = real + ".tmp-" + SLUG
    with io.open(tmp, "wb") as handle:
        handle.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, real)


def hold_the_plan_lock(root):
    import fcntl
    path = root + PLAN_LOCK
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = io.open(path, "w")
    waited = 0.0
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError:
            if waited >= LOCK_WAIT:
                sys.exit("%s is held by a running model-plan: nothing was written; try again" % path)
            time.sleep(1.0)
            waited += 1.0


def _on(block):
    """True when the block lists MEMBER with a value the planner reads as ON (not false / null / 0)."""
    if isinstance(block, list):
        return MEMBER in block
    if isinstance(block, dict) and MEMBER in block:
        value = block[MEMBER]
        if isinstance(value, dict):
            return value.get("on") is not False
        return value not in (False, None, 0)
    return False


def set_member(text, key):
    """`text` with MEMBER switched on in the top-level block `key:` - its existing line replaced, else a new line added after
    the key. PolicyError when the block is not a plain indented map or the key is missing."""
    lines = text.split("\n")
    heads = [n for n, line in enumerate(lines) if re.match(r"%s:[ \t]*(#.*)?$" % re.escape(key), line)]
    if len(heads) != 1:
        raise PolicyError("%s: bare top-level key line found %d times" % (key, len(heads)))
    start = heads[0]
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end].startswith((" ", "\t", "#"))):
        end += 1
    mine = [n for n in range(start + 1, end) if re.match(r"  %s:" % MEMBER, lines[n])]
    if len(mine) > 1:
        raise PolicyError("%s: %s appears %d times in the block" % (key, MEMBER, len(mine)))
    if mine:
        lines[mine[0]] = MEMBER_LINE.rstrip("\n")
    else:
        lines.insert(start + 1, MEMBER_LINE.rstrip("\n"))
    return "\n".join(lines)


def patch_policy(text):
    import yaml
    if "\r" in text:
        raise PolicyError("providers.yaml has CRLF line ends")
    top = yaml.safe_load(text)
    if not isinstance(top, dict):
        raise PolicyError("providers.yaml is not a mapping")
    notes = []
    for key in ("last_chance", "lead"):
        if key not in top:
            text = text.rstrip("\n") + "\n%s:\n" % key
            top = yaml.safe_load(text)
        if _on(top.get(key)):
            continue
        text = set_member(text, key)
        notes.append("%s: %s switched on" % (key, MEMBER))
        top = yaml.safe_load(text)
    result = yaml.safe_load(text)
    for key in ("last_chance", "lead"):
        if not _on(result.get(key)):
            raise PolicyError("patched policy: %s is not on in %s" % (MEMBER, key))
    return text, notes


def source_tree(args):
    if args.source_tar:
        scratch = tempfile.mkdtemp(prefix="quota-fix-src-")
        raw = sys.stdin.buffer if args.source_tar == "-" else io.open(args.source_tar, "rb")
        with tarfile.open(fileobj=raw, mode="r|*") as archive:
            try:
                archive.extractall(scratch, filter="data")
            except TypeError:
                archive.extractall(scratch)
        return scratch
    return args.source_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rollback(root, apply):
    for real in [root + POLICY] + [root + live for _r, live, _a in FILES]:
        backup = real + ".bak-" + SLUG
        have = os.path.exists(backup)
        print("%s: %s" % (real, ("restore the backup" if apply else "would restore the backup") if have else "no backup: nothing to undo"))
        if apply and have:
            shutil.copy2(backup, real)
    if apply:
        print("Restored. Re-run model-plan --apply --write to reload litellm.")
    else:
        print("\n(nothing was changed: add --apply)")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--source-dir", default="")
    ap.add_argument("--source-tar", default="")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--rollback", action="store_true")
    args = ap.parse_args(argv)
    root = args.root.rstrip("/")
    lock = hold_the_plan_lock(root) if args.apply else None          # noqa: F841 - held until this process ends
    if args.rollback:
        return rollback(root, args.apply)
    try:
        import yaml                                                  # noqa: F401
    except ImportError:
        sys.exit("python3-yaml is not installed: nothing was written")
    source = source_tree(args)
    plan, refused = [], []
    for repo, live, accepted in FILES:
        real = root + live
        src_path = os.path.join(source, *repo.split("/"))
        if not os.path.exists(src_path):
            sys.exit("%s is not in the source tree %s" % (repo, source))
        data = io.open(src_path, "rb").read()
        compile(data.decode("utf-8"), repo, "exec")
        want = md5_bytes(data)
        if not os.path.exists(real):
            sys.exit("%s does not exist - this is not the gateway this change was written for" % real)
        have = md5_of(real)
        state = "done" if have == want else "todo" if have in accepted else "drifted"
        if state == "drifted":
            refused.append("%s (md5 %s: neither %s nor the one to install)" % (real, have, "/".join(a[:8] for a in accepted)))
        print("%s: md5 %s -> %s  %s" % (real, have, want, {"done": "already installed", "todo": "to install", "drifted": "DRIFTED"}[state]))
        plan.append((real, data, state))
    policy_real = root + POLICY
    if not os.path.exists(policy_real):
        sys.exit("%s does not exist - this is not the gateway this change was written for" % policy_real)
    policy_text = io.open(policy_real, "rb").read().decode("utf-8")
    try:
        policy_new, notes = patch_policy(policy_text)
        pstate = "todo" if policy_new != policy_text else "done"
    except PolicyError as error:
        pstate, policy_new, notes = "drifted", policy_text, []
        refused.append("%s: %s" % (policy_real, error))
    print("%s: policy patch  %s" % (policy_real, {"done": "already installed", "todo": "to patch: " + "; ".join(notes),
                                                  "drifted": "DRIFTED"}[pstate]))
    plan.append((policy_real, policy_new.encode("utf-8"), pstate))
    if refused:
        sys.exit("refusing to install, nothing written:\n  " + "\n  ".join(refused))
    if all(state == "done" for _r, _d, state in plan):
        print("\nalready installed")
        return 0
    if not args.apply:
        print("\n(nothing was written: add --apply)")
        return 0
    for real, data, state in plan:
        if state != "done":
            write(real, data)
            print("%s: written (first backup %s.bak-%s)" % (real, real, SLUG))
    print(STEPS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
