#!/usr/bin/env python3
"""The gateway review of 2026-10-06: a lane head clears the quality floor, a step is the size the spend log measured, the lanes of one
completion per call head on quality within latency, every window with days in it is paced, a per-use account is explained (LXC 104).

  1. `min_quality` is a floor for an agent lane's HEAD: a model rated under it (the volume reserve was one: `nemotron-3-super` led `code`,
     `reasoning` and `review` at 11.2 against a floor of 55) heads a lane only when nothing that clears the floor is left, and the plan says so.
  2. A room step is what `quota-watch` measured (p90 of the room lanes' prompt tokens, 48 h, `step-size.json`; 55000 until it has), never
     above the policy's `step_context_tokens`: the tokens-a-minute rule stopped demoting a 250000 tokens/minute provider for steps of 100000.
  3. `lead`, `review-static` and `arbiter` put a route whose measured p95 is over the head bound behind the ones inside it, and keep a
     provider `midchain_unsafe` for conversations (one completion per call has none to lose).
  4. `quota-watch` paces EVERY window longer than a day (a day's budget from what was left over the days to the reset, held until midnight
     when ahead of it), counts a free allowance with no meter from the spend log (the registry's `mistral` entry), and the planner lets a
     room lane plan on `window_room_share` (0.5) of a paced premium window.
  5. SambaNova is read by its own listing (`adapter.catalog`), which prints a price on every model: its models wait behind the paid switch, and
     `--check` says so instead of "re-run model-catalog". 6. `--check` names a deny rule with no `providers:` that holds several providers' copies.

Installs five files (a file at neither its 'from' md5 (live = origin/main at BASE) nor its 'to' md5 stops the install, nothing written):

  /etc/litellm/quota_state.py            step_tokens / measured_step / calendar_start
  /etc/litellm/providers-registry.json   `mistral`: a counted monthly window; `sambanova`: its own listing
  /usr/local/bin/quota-watch             the pacing of every window, the counted window, the published step size
  /usr/local/bin/model-catalog           a listing's printed price is the provider's own figure
  /usr/local/bin/model-plan              the floor for a head, the measured step, single-shot order, the room share, the notes

providers.yaml is the owner's and is NOT written here (see STEPS). Dry run by default (prints the plan, writes nothing). `--apply` writes
under /run/model-plan.lock, every Python source is compiled first, the FIRST backup of each file is kept as `<file>.bak-gateway-review-2026-10-06`,
a second run says "already installed". `--rollback --apply` restores. Nothing is restarted.

Usage:  python3 this.py [--source-dir DIR] [--root DIR]            dry run
        python3 this.py [--source-dir DIR] [--root DIR] --apply
        python3 this.py --rollback [--root DIR] [--apply]
"""
import argparse
import ast
import fcntl
import hashlib
import os
import shutil
import sys
import time

SLUG = "gateway-review-2026-10-06"
BASE = "0d1f267"
L = "devtools-stacks/litellm/"
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("GATEWAY_REVIEW_LOCK_WAIT", "1700"))      # a model-plan run takes up to 1500 s
# (repo file, live path, 'from' md5 = the live file on 104 on 2026-10-06 (= origin/main at BASE), 'to' md5 = the repo's file, mode)
ORDER = [
    (L + "quota_state.py", "/etc/litellm/quota_state.py", "5457cd6ac1ca34ed6bd7e266f99b234a", "9eea3cc0472661c0f97242cf00f7e6a3", 0o644),
    (L + "providers-registry.json", "/etc/litellm/providers-registry.json", "625ef0c227e939dc503ac7c8f1229b7f", "4e2ab2b892b77475379a82295ff4e98d", 0o644),
    (L + "quota-watch", "/usr/local/bin/quota-watch", "168fed403b571ba8cd2b848816e2e8db", "f70e56a2c1fdc467c11438a320c14026", 0o755),
    (L + "model-catalog", "/usr/local/bin/model-catalog", "666ca33d17415d86bee82055f757dd3c", "c343b3983555aae34f64bc5dc17513d7", 0o755),
    (L + "model-plan", "/usr/local/bin/model-plan", "ab03d860dd4345fce93710acd329b9c1", "24e6590361e0faa296281be150901a3a", 0o755),
]
STEPS = """
Installed. As root on the gateway:
  1. quota-watch && quota-watch --print && cat /etc/litellm/step-size.json     want: a `p90` near 53000, a `month` window for mistral, a `day_budget` on the weekly/monthly windows
  2. EDIT /etc/litellm/providers.yaml (yours; keep a copy):
       - under `deny:` replace the line  `glm-5.3-flash: the free window closed on 2026-08-24`  with
           glm-5.3-flash:
             reason: "the free window closed on 2026-08-24"
             providers: [opencode-zen]
       - delete `- sambanova` from `free_providers:` (the registry says it bills per use, so the entry was ignored; `paid: {sambanova: true}`
         is the one switch that enrols its six priced models - leave it false unless you want to pay)
       - optional: `step_context_tokens` stays an upper bound (100000); `window_room_share: 0.5` is the default of the share of a paced premium
         window the room lanes plan on
  3. model-catalog && provider-discover --all --merge      (sambanova's rows enter the catalogue, priced, behind the paid switch)
  4. model-plan --check                                    want: no `NO model that clears the quality floor` line for code / reasoning / review
  5. model-plan --apply --write                            (or wait for the timer)
Rollback:  python3 this.py --rollback --apply   then  model-plan --apply --write.
"""


def md5(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def say(text):
    print(text)


def source_path(source, repo):
    return os.path.join(source, repo)


def plan(source, root):
    """`[(repo, src, live, state, mode, to)]` with state `new` | `current` | `stale`; raises SystemExit on a file nobody planned for."""
    rows, bad = [], []
    for repo, live, old, new, mode in ORDER:
        src, target = source_path(source, repo), root + live
        if not os.path.isfile(src):
            bad.append("%s: the source file is missing" % repo)
            continue
        if new.startswith("TO_"):
            bad.append("%s: the script still holds the placeholder 'to' md5" % repo)
            continue
        if md5(src) != new:
            bad.append("%s: the source is not the 'to' md5 %s" % (repo, new))
            continue
        have = md5(target) if os.path.isfile(target) else None
        if have == new:
            state = "current"
        elif have == old:
            state = "new"
        else:
            bad.append("%s: the live file is at neither 'from' %s nor 'to' %s (it is %s)" % (live, old, new, have))
            continue
        rows.append((repo, src, target, state, mode, new))
    if bad:
        for line in bad:
            say("  STOP " + line)
        raise SystemExit(2)
    for repo, src, _t, _s, _m, _n in rows:
        if not repo.endswith(".json"):
            with open(src, encoding="utf-8") as handle:
                ast.parse(handle.read(), repo)                  # compile everything before anything is written
    return rows


def lock(root, wait):
    path = root + PLAN_LOCK
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = open(path, "w")
    end = time.time() + wait
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError:
            if time.time() > end:
                raise SystemExit("the planner holds %s; nothing written" % PLAN_LOCK)
            time.sleep(5)


def write(src, target, mode):
    backup = target + ".bak-" + SLUG
    if os.path.isfile(target) and not os.path.exists(backup):
        shutil.copy2(target, backup)                              # the FIRST backup is kept
    temporary = target + ".tmp-" + SLUG
    shutil.copyfile(src, temporary)
    os.chmod(temporary, mode)
    os.replace(temporary, target)


def install(source, root, apply):
    rows = plan(source, root)
    todo = [row for row in rows if row[3] == "new"]
    for repo, _s, target, state, _m, to in rows:
        say("  %-8s %s (to %s)" % (state, target, to[:8]))
    if not todo:
        say("already installed")
        return 0
    if not apply:
        say("dry run: %d file(s) would be written; --apply writes them" % len(todo))
        return 0
    handle = lock(root, LOCK_WAIT)
    try:
        for _repo, src, target, _state, mode, _to in todo:
            write(src, target, mode)
            say("  written %s" % target)
    finally:
        handle.close()
    say(STEPS)
    return 0


def rollback(root, apply):
    done = 0
    for _repo, live, _old, _new, _mode in ORDER:
        backup = root + live + ".bak-" + SLUG
        if not os.path.isfile(backup):
            say("  no backup for %s" % live)
            continue
        say("  %s %s from %s" % ("restore" if apply else "would restore", live, os.path.basename(backup)))
        if apply:
            shutil.copy2(backup, root + live + ".tmp-" + SLUG)
            os.replace(root + live + ".tmp-" + SLUG, root + live)
        done += 1
    if not apply:
        say("dry run: --apply restores %d file(s)" % done)
    else:
        say("Rolled back. Put the providers.yaml edits back by hand if you made them, then:  model-plan --apply --write")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--root", default="")
    parser.add_argument("--source-dir", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    args = parser.parse_args(argv)
    if args.rollback:
        return rollback(args.root, args.apply)
    return install(args.source_dir, args.root, args.apply)


if __name__ == "__main__":
    sys.exit(main())
