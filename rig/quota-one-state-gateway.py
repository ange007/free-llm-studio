#!/usr/bin/env python3
"""quota-one-state: one quota state, one lane-membership setting, for the gateway (LXC 104).

rig-model-2026-10-04-provider-map-s04 (one quota source): `quota-watch` reads every provider's allowance where its registry
entry says and writes ONE file, /etc/litellm/quota-state.json; `quota_gate`, `model-plan`, `model-usage-json`, `quota-replan`
and the rest ask `quota_state.py` / `quota_rows.py`, never a file named after a provider. This installs, on the gateway:

  1. the NEW modules first:  /etc/litellm/quota_state.py, quota_rows.py, /usr/local/bin/quota-watch and its two units
  2. then, last, the callers that switch to them: the registry, quota_gate, copilot_quota, cooldown_bound, last_chance (/etc/litellm)
     and ten tools in /usr/local/bin (quota-replan, model-usage-json, model-repair, model-watch, model-guard, model-plan,
     model-widen, provider-state, provider-discover, rig-health). Every one finds quota_state.py beside provider_map.py in
     /etc/litellm (their loop takes the first of: own dir, /usr/local/lib/free-llm, /etc/litellm that holds provider_map.py)
  3. the POLICY patch of /etc/litellm/providers.yaml, by anchors (the panel writes that file, so no whole-file md5): the
     `flat_rate_providers`, `opencode_purse`, `last_hope` and `copilot_owner_reserve` keys go, `paid: opencode-go` becomes the
     owner switch `true`, and GitHub Copilot becomes a member of `lead` and `last_chance` (the ONE lane-membership setting)
  4. the REMOVALS, after a `systemctl disable --now` of the three old timers: opencode-usage, openrouter-watch, cloudflare-watch
     (script, service and timer each; backed up as `.bak-quota-one-state`, restored by --rollback)

The 'from' md5 of every file is the live file's, measured on LXC 104 on 2026-10-05, and equals origin/main at BASE - except the
registry: the live one may be either of two stale copies the old carry wrote, so all three md5s are accepted. APPLY THE
HYPERVISOR SCRIPT (quota-one-state-hypervisor.py) FIRST, or the old carry reverts the registry within 2 minutes. A file that is at
neither its 'from' nor its 'to' md5 stops the install with nothing written. The policy patch needs every anchor exactly once
(an anchor already applied is skipped) or it stops with nothing written. Only the three old timers are touched by systemctl
(and only when --root is '/' or empty); nothing is restarted here: the steps are printed at the end.

Writes only with `--apply`, under the planner's /run/model-plan.lock (a model-plan run ends with a gateway reload, and a reload
between two writes would start a half-installed gateway). Idempotent: a second run prints "already installed" and writes
nothing; a run that stopped half way resumes. The FIRST backup of each file is kept as `<file>.bak-quota-one-state`; Python,
JSON, bash and the patched YAML are checked before anything is written.

Usage:  python3 quota-one-state-gateway.py [--source-dir DIR | --source-tar PATH|-] [--root DIR] [--apply]
        python3 quota-one-state-gateway.py --rollback [--root DIR] [--apply]
  --source-dir  a tree holding devtools-stacks/litellm/ and devtools-stacks/systemd/ at the commit to install (default: the
                checkout this script is in)
  --source-tar  the same as a tar, e.g. piped over ssh:
                git archive <ref> devtools-stacks/litellm devtools-stacks/systemd | ssh ... python3 - --source-tar -
  --root        prefix for every live path (a test's scratch tree); with it other than '/' systemctl is never called
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

SLUG = "quota-one-state"
BASE = "8c6e6db"
L = "devtools-stacks/litellm/"
S = "devtools-stacks/systemd/"
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("QUOTA_ONE_STATE_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s
POLICY = "/etc/litellm/providers.yaml"
REGISTRY_FROM = ("bc64109a873c3e9e04da9e53933bb08e",           # origin/main at BASE
                 "7179d9753ecf575ec14627ca1bca0fb6",           # stale copies the old carry writes
                 "1b879a027f766a73f5809451df945eb7")

# (repo file, live path, accepted 'from' md5s or None when the file is new, mode of a new file)
NEW_MODULES = [
    (L + "quota_state.py", "/etc/litellm/quota_state.py", None, 0o644),
    (L + "quota_rows.py", "/etc/litellm/quota_rows.py", None, 0o644),
    (L + "quota-watch", "/usr/local/bin/quota-watch", None, 0o755),
    (S + "quota-watch.service", "/etc/systemd/system/quota-watch.service", None, 0o644),
    (S + "quota-watch.timer", "/etc/systemd/system/quota-watch.timer", None, 0o644),
]
CALLERS = [
    (L + "providers-registry.json", "/etc/litellm/providers-registry.json", REGISTRY_FROM, 0o644),
    (L + "quota_gate.py", "/etc/litellm/quota_gate.py", ("6b5c8698e340b00f34b719b7a83e9051",), 0o644),
    (L + "copilot_quota.py", "/etc/litellm/copilot_quota.py", ("688cb7b43f6c6186846e71a6db57cd34",), 0o644),
    (L + "cooldown_bound.py", "/etc/litellm/cooldown_bound.py", ("daef132d4115df3ebf1bd6793a36a1de",), 0o644),
    (L + "last_chance.py", "/etc/litellm/last_chance.py", ("b9ad043f1e7bc9ac643cb3574dd99b2f",), 0o644),
    (L + "quota-replan", "/usr/local/bin/quota-replan", ("233c7b2c57a1ed34c2f4cc51853e3b76",), 0o755),
    (L + "model-usage-json", "/usr/local/bin/model-usage-json", ("960cc5ea33330d0dfac35cab6c35929e",), 0o755),
    (L + "model-repair", "/usr/local/bin/model-repair", ("e00f940a623cfe71bff4f23d09c31155",), 0o755),
    (L + "model-watch", "/usr/local/bin/model-watch", ("37e6f98d25d3021664c60f37d8902207",), 0o755),
    (L + "model-guard", "/usr/local/bin/model-guard", ("5936652bf006f7ad5f661a23d2ab727a",), 0o755),
    (L + "model-plan", "/usr/local/bin/model-plan", ("91335fa01a66f88de164b08939599326",), 0o755),
    (L + "model-widen", "/usr/local/bin/model-widen", ("afdedb8259afc7928db91606d9d734aa",), 0o755),
    (L + "provider-state", "/usr/local/bin/provider-state", ("b020fd723ff67a80a7272a8e18e426b9",), 0o755),
    (L + "provider-discover", "/usr/local/bin/provider-discover", ("e31d189ac7e8fa5bbc6596162827485c",), 0o755),
    (L + "rig-health", "/usr/local/bin/rig-health", ("41133dc408e1cfd7e2eed61fb93c443d",), 0o755),
]
ORDER = NEW_MODULES + CALLERS
# (live path, md5 it must have) - the old per-provider readers; their state files stay where they are.
REMOVE = [
    ("/usr/local/bin/opencode-usage", "8d0a942f2f5ca0f810868a3d428d5717"),
    ("/usr/local/bin/openrouter-watch", "cc582ef75a7c8dd37d680c87a2ebe801"),
    ("/usr/local/bin/cloudflare-watch", "85c44239c34638cc831b36156f2a1cc4"),
    ("/etc/systemd/system/opencode-usage.service", "ef8800c2802cd457f02597c7acedd13b"),
    ("/etc/systemd/system/opencode-usage.timer", "bad3c5db2c7aabc80f41b515daffa816"),
    ("/etc/systemd/system/openrouter-watch.service", "19681bc6d0f5d9a870343a5dc51d9638"),
    ("/etc/systemd/system/openrouter-watch.timer", "ceb74705a36f5133f15355cd3ab4e853"),
    ("/etc/systemd/system/cloudflare-watch.service", "d912da7acdaa3d204e9578a38f6f6327"),
    ("/etc/systemd/system/cloudflare-watch.timer", "84df58d34b0ca72e5ecaa931ff3a5ab8"),
]
OLD_TIMERS = ("opencode-usage.timer", "openrouter-watch.timer", "cloudflare-watch.timer")

STEPS = """
Installed (under /run/model-plan.lock). Nothing is restarted yet; the three old timers were disabled just before their files went
(if you ran with --root, or that failed: systemctl disable --now opencode-usage.timer openrouter-watch.timer cloudflare-watch.timer).
Was the HYPERVISOR script (quota-one-state-hypervisor.py) applied FIRST? If not, the old provider-request-carry rewrites
/etc/litellm/providers-registry.json from the checkout within 2 minutes and this registry is gone: apply it, then re-run this one.
As root on the gateway:
  1. systemctl daemon-reload
  2. systemctl enable --now quota-watch.timer
  3. quota-watch                  # once, and then
     quota-watch --print          # BEFORE the planner: every provider has a row in /etc/litellm/quota-state.json
  4. model-plan --apply --write   # the apply restarts litellm itself (nothing else to restart)
  5. journalctl -u litellm --since "-3min" --no-pager | grep -E "quota_gate|Traceback|ERROR" | tail
       want: `quota_gate: ... out of the candidate lists` lines for any used-up window, no traceback
     cat /etc/litellm/plan-membership.json     # github_copilot is a member of lead and last_chance only
  6. model-usage-json             # the panel's limits rows now come from quota_rows
  7. md5sum parity: compare each file with `git show <ref>:<repo path>`
  8. a second `python3 quota-one-state-gateway.py --apply` prints "already installed".
Old state files /etc/litellm/opencode-usage.json, opencode-usage-history.jsonl, openrouter-credits.json, cloudflare-credits.json and
copilot-quota.json are left in place (harmless; delete them later by hand).
Rollback:  python3 quota-one-state-gateway.py --rollback --apply   then daemon-reload, `systemctl enable --now opencode-usage.timer
           openrouter-watch.timer cloudflare-watch.timer`, `systemctl disable --now quota-watch.timer`, model-plan --apply --write.
"""
ROLLBACK_STEPS = """
Rolled back (the removed files restored, the policy file restored byte for byte, the callers restored, the new files removed). Next,
as root on the gateway:
  systemctl daemon-reload
  systemctl disable --now quota-watch.timer
  systemctl enable --now opencode-usage.timer openrouter-watch.timer cloudflare-watch.timer
  model-plan --apply --write
(policy edits the panel made since the install are lost with the restore.)
"""


def md5_bytes(data):
    return hashlib.md5(data).hexdigest()


def md5_of(path):
    with io.open(path, "rb") as handle:
        return md5_bytes(handle.read())


def check_source(repo, data):
    """Refuse a source that does not parse: nothing is written from a broken file."""
    first = data.split(b"\n", 1)[0]
    if repo.endswith(".json"):
        json.loads(data.decode("utf-8"))
    elif repo.endswith(".py") or (first.startswith(b"#!") and b"python" in first):
        compile(data.decode("utf-8"), repo, "exec")
    elif first.startswith(b"#!") and (b"bash" in first or first.rstrip().endswith(b"/sh")):
        scratch = tempfile.mkdtemp(prefix="quota-one-state-sh-")
        try:
            path = os.path.join(scratch, "script")
            with io.open(path, "wb") as handle:
                handle.write(data)
            done = subprocess.run(["bash", "-n", path], capture_output=True, text=True)
            if done.returncode != 0:
                raise ValueError("%s: bash -n: %s" % (repo, done.stderr.strip()))
        finally:
            shutil.rmtree(scratch, ignore_errors=True)


def write(real, data, mode):
    """Write `data` at `real` in one step, after keeping the FIRST backup of what was there."""
    os.makedirs(os.path.dirname(real), exist_ok=True)
    if os.path.exists(real):
        backup = real + ".bak-" + SLUG
        if not os.path.exists(backup):
            shutil.copy2(real, backup)
        mode = os.stat(real).st_mode & 0o7777
    tmp = real + ".tmp-" + SLUG
    with io.open(tmp, "wb") as handle:
        handle.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, real)


def hold_the_plan_lock(root):
    """The planner's own lock, held until this process ends. Exits with nothing written after LOCK_WAIT."""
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
                sys.exit("%s is held by a running model-plan (it takes up to 25 minutes): nothing was written; try again" % path)
            if not waited:
                print("waiting for %s (a model-plan run holds it) ..." % path)
            time.sleep(1.0)
            waited += 1.0


# ---- the policy patch -------------------------------------------------------------------------------------------------

DEAD_COMMENT_BLOCK = (
    "# GitHub Copilot is a few hundred requests a month shared with the owner's own editor: only ever the LAST link\n"
    "# of `lead` and a link of `last-chance` (model-plan), never a link of a room lane. Its capacity is derived from\n"
    "# its own token by copilot_quota.py - no number for it belongs in `capacity` or `provider_rpm`.\n"
    "last_hope:\n"
    "- github_copilot\n"
    "# The share of Copilot's monthly chat requests the rig leaves untouched for the owner's own editor (0 to 0.9).\n"
    "# The one setting of the quota; the rest comes from the token.\n"
    "copilot_owner_reserve: 0.3\n")
FLAT_RATE = r"(?m)^flat_rate_providers:\n- opencode-go\n"
PURSE = r"(?m)^opencode_purse:\n  free_daily: .*\n  rolling: .*\n  weekly: .*\n  monthly: .*\n"
OPENCODE_OLD = "  opencode-go: false  # paid for; managed by opencode-usage\n"
OPENCODE_NEW = "  opencode-go: true   # owner switch; a used-up window is paused by the quota gate until its reset\n"
MEMBER_LINE = "  github_copilot: 1\n"


class PolicyError(Exception):
    pass


def _member(block, name="github_copilot"):
    """True when the block lists `name` ON. A `false` entry is the panel's remembered OFF (provider-apply keeps a switched-off
    entry as false): that is not a member, and it must be replaced, not left (measured 2026-10-05: last-chance came out empty)."""
    if isinstance(block, list):
        return name in block
    if isinstance(block, dict) and name in block:
        value = block[name]
        if isinstance(value, dict):
            return value.get("on") is not False
        return value not in (False, None, 0)
    return False


def _replace_off_line(text, key):
    """`text` with the OFF `github_copilot:` line of the top-level block `key:` replaced by the member line (the line of another
    block with the same name, `paid:`'s, is not touched). The text unchanged when the block has no such line."""
    lines = text.split("\n")
    heads = [n for n, line in enumerate(lines) if re.match(r"%s:[ \t]*(#.*)?$" % re.escape(key), line)]
    if len(heads) != 1:
        raise PolicyError("%s: bare top-level key line found %d times" % (key, len(heads)))
    end = heads[0] + 1
    while end < len(lines) and (not lines[end].strip() or lines[end].startswith((" ", "\t", "#"))):
        end += 1
    mine = [n for n in range(heads[0] + 1, end) if re.match(r"  github_copilot:", lines[n])]
    if len(mine) != 1:
        return text
    lines[mine[0]] = MEMBER_LINE.rstrip("\n")
    return "\n".join(lines)


def patch_policy(text):
    """(new text, [what changed]) for the live providers.yaml; PolicyError when an anchor is not found exactly once.
    Idempotent: an anchor that is already applied (its key gone / its new line there) is skipped."""
    import yaml
    if "\r" in text:
        raise PolicyError("providers.yaml has CRLF line ends")
    top = yaml.safe_load(text)
    if not isinstance(top, dict):
        raise PolicyError("providers.yaml is not a mapping")
    notes = []

    def drop(label, key, regex_or_literal, literal):
        nonlocal text
        count = text.count(regex_or_literal) if literal else len(re.findall(regex_or_literal, text))
        if count == 1:
            text = text.replace(regex_or_literal, "", 1) if literal else re.sub(regex_or_literal, "", text, count=1)
            notes.append(label + ": removed")
        elif count == 0 and key not in top:
            pass                                                    # already applied
        else:
            raise PolicyError("%s: anchor found %d times (key %s %s)" % (label, count, key, "present" if key in top else "absent"))

    drop("flat_rate_providers", "flat_rate_providers", FLAT_RATE, False)
    old, new = text.count(OPENCODE_OLD), text.count(OPENCODE_NEW)
    if old == 1 and new == 0:
        text = text.replace(OPENCODE_OLD, OPENCODE_NEW, 1)
        notes.append("paid opencode-go: false -> true")
    elif not (old == 0 and new == 1):
        raise PolicyError("paid opencode-go line: old anchor %d times, new line %d times" % (old, new))
    drop("opencode_purse", "opencode_purse", PURSE, False)
    if text.count(DEAD_COMMENT_BLOCK) == 1:
        drop("last_hope + copilot_owner_reserve", "last_hope", DEAD_COMMENT_BLOCK, True)
    elif "last_hope" in top or "copilot_owner_reserve" in top or DEAD_COMMENT_BLOCK in text:
        raise PolicyError("the last_hope / copilot_owner_reserve block is not the text this change was written against")

    def key_line(key):
        found = list(re.finditer(r"(?m)^%s:[ \t]*\n" % key, text))
        if len(found) != 1:
            raise PolicyError("%s: bare top-level key line found %d times (a flow-style value is not patched)" % (key, len(found)))
        return found[0]

    # last_chance first (the anchor `lead` goes in front of), then lead
    for key in ("last_chance", "lead"):
        block = top.get(key)
        if _member(block):
            continue
        if key in top and block is not None and not isinstance(block, dict):
            raise PolicyError("%s is neither empty nor a mapping" % key)
        if not text.endswith("\n"):
            text += "\n"
        if key in top and isinstance(block, dict) and "github_copilot" in block:
            text = _replace_off_line(text, key)                       # the panel's remembered OFF becomes the member line
        elif key in top:
            at = key_line(key).end()
            text = text[:at] + MEMBER_LINE + text[at:]
        elif key == "last_chance" or not re.search(r"(?m)^last_chance:[ \t]*\n", text):
            text += "%s:\n%s" % (key, MEMBER_LINE)
        else:
            lines = text.split("\n")
            index = [i for i, line in enumerate(lines) if re.match(r"last_chance:[ \t]*$", line)]
            if len(index) != 1:
                raise PolicyError("last_chance: key line found %d times" % len(index))
            start = index[0]
            while start > 0 and lines[start - 1].startswith("#"):
                start -= 1
            lines[start:start] = ["lead:", MEMBER_LINE.rstrip("\n")]
            text = "\n".join(lines)
        notes.append("%s: github_copilot added" % key)

    result = yaml.safe_load(text)
    problems = [k for k in ("last_hope", "flat_rate_providers", "opencode_purse", "copilot_owner_reserve") if k in result]
    if problems:
        raise PolicyError("patched policy still has %s" % ", ".join(problems))
    if (result.get("paid") or {}).get("opencode-go") is not True:
        raise PolicyError("patched policy: paid[opencode-go] is not true")
    for key in ("lead", "last_chance"):
        if not _member(result.get(key)):
            raise PolicyError("patched policy: github_copilot is not in %s" % key)
    return text, notes


# ---- the run ----------------------------------------------------------------------------------------------------------

def source_tree(args):
    if args.source_tar:
        scratch = tempfile.mkdtemp(prefix="quota-one-state-src-")
        raw = sys.stdin.buffer if args.source_tar == "-" else io.open(args.source_tar, "rb")
        with tarfile.open(fileobj=raw, mode="r|*") as archive:
            try:
                archive.extractall(scratch, filter="data")           # Python 3.12+: no absolute paths, no links out
            except TypeError:
                archive.extractall(scratch)
        return scratch
    return args.source_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rollback(root, apply):
    steps = [(live, "restore the backup") for live, _m in reversed(REMOVE)]
    steps.append((POLICY, "restore the backup"))
    for _repo, live, accepted, _mode in reversed(ORDER):
        steps.append((live, "restore the backup" if accepted is not None else "remove the new file"))
    for live, what in steps:
        real = root + live
        backup = real + ".bak-" + SLUG
        if os.path.exists(backup):
            do = "restore the backup"
        elif what == "remove the new file":
            do = what
        else:
            do = "no backup: nothing to undo"
        print("%s: %s" % (real, do if apply else "would " + do))
        if apply:
            if os.path.exists(backup):
                shutil.copy2(backup, real)
            elif what == "remove the new file" and os.path.exists(real):
                os.remove(real)
    print(ROLLBACK_STEPS if apply else "\n(nothing was changed: add --apply)")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--source-dir", default="")
    ap.add_argument("--source-tar", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args(argv)
    root = args.root.rstrip("/")
    lock = hold_the_plan_lock(root) if args.apply else None          # noqa: F841 - held until this process ends
    if args.rollback:
        return rollback(root, args.apply)
    try:
        import yaml                                                  # noqa: F401 - the policy patch needs it
    except ImportError:
        sys.exit("python3-yaml is not installed: nothing was written")
    source = source_tree(args)
    plan, refused = [], []
    if os.path.exists(root + "/usr/local/lib/free-llm/provider_map.py"):
        sys.exit("%s/usr/local/lib/free-llm/provider_map.py exists: the tools would look for quota_state.py there, not in /etc/litellm; "
                 "nothing was written" % root)
    for repo, live, accepted, mode in ORDER:
        real = root + live
        src_path = os.path.join(source, *repo.split("/"))
        if not os.path.exists(src_path):
            sys.exit("%s is not in the source tree %s" % (repo, source))
        data = io.open(src_path, "rb").read()
        check_source(repo, data)
        want = md5_bytes(data)
        if not os.path.exists(real):
            if accepted is not None:
                sys.exit("%s does not exist - this is not the gateway this change was written for" % real)
            have = None
        else:
            have = md5_of(real)
        if have == want:
            state = "done"
        elif have is None or accepted is None or have in accepted:
            state = "todo"
        else:
            state = "drifted"
            refused.append("%s (md5 %s: neither %s nor the one to install)" % (real, have, "/".join(a[:8] for a in (accepted or ()))))
        print("%s: md5 %s -> %s  %s" % (real, have or "(new)", want, {"done": "already installed", "todo": "to install",
                                                                      "drifted": "DRIFTED"}[state]))
        plan.append(("file", real, data, state, mode))
    policy_real = root + POLICY
    if not os.path.exists(policy_real):
        sys.exit("%s does not exist - this is not the gateway this change was written for" % policy_real)
    policy_text = io.open(policy_real, "rb").read().decode("utf-8")
    try:
        policy_new, notes = patch_policy(policy_text)
        policy_state = "todo" if policy_new != policy_text else "done"
    except PolicyError as error:
        policy_state, policy_new, notes = "drifted", policy_text, []
        refused.append("%s: %s" % (policy_real, error))
    print("%s: policy patch  %s" % (policy_real, {"done": "already installed", "todo": "to patch: " + "; ".join(notes),
                                                  "drifted": "DRIFTED"}[policy_state]))
    plan.append(("policy", policy_real, policy_new.encode("utf-8"), policy_state, 0o644))
    for live, want in REMOVE:
        real = root + live
        have = md5_of(real) if os.path.exists(real) else None
        if have is None:
            state = "done"
        elif have == want:
            state = "todo"
        else:
            state = "drifted"
            refused.append("%s (md5 %s: not the old reader's %s)" % (real, have, want[:8]))
        print("%s: md5 %s -> (removed)  %s" % (real, have or "(absent)", {"done": "already removed", "todo": "to remove",
                                                                         "drifted": "DRIFTED"}[state]))
        plan.append(("remove", real, b"", state, 0))
    if refused:
        sys.exit("refusing to install, nothing written - the live file is not what this change was written against "
                 "(origin/main at %s):\n  %s" % (BASE, "\n  ".join(refused)))
    if all(item[3] == "done" for item in plan):
        print("\nalready installed")
        return 0
    if not args.apply:
        print("\n(nothing was written: add --apply)")
        return 0
    disabled = False
    for kind, real, data, state, mode in plan:
        if state == "done":
            continue
        if kind == "remove":
            if root == "" and not disabled:                  # the real gateway only: a --root run never calls systemctl
                for timer in OLD_TIMERS:
                    done = subprocess.run(["systemctl", "disable", "--now", timer], capture_output=True, text=True)
                    if done.returncode != 0:
                        sys.exit("systemctl disable --now %s failed (%s): the old files were NOT removed; fix and re-run"
                                 % (timer, done.stderr.strip()))
                disabled = True
            backup = real + ".bak-" + SLUG
            if not os.path.exists(backup):
                shutil.copy2(real, backup)
            os.remove(real)
            print("%s: removed (backup %s)" % (real, backup))
            continue
        write(real, data, mode)
        print("%s: written (first backup %s.bak-%s)" % (real, real, SLUG))
    print(STEPS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
