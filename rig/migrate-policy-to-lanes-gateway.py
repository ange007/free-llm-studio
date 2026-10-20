#!/usr/bin/env python3
"""Replace the `paid:`, `lead:`, `last_chance:` and `last_hope:` blocks of providers.yaml by one `lanes:` block (LXC 104, gateway).

rig-model-2026-10-05-one-lane-setting-per-price-class. Needs `/etc/litellm/lane_policy.py` (rig/one-lane-setting-and-paid-free-audit-gateway.py).
Run it when the panel (`rigcore.panel.providers`) reads `lanes:`: a panel that still reads the old blocks would show every switch off.

The text is migrated by `lane_policy.migrate_text`: the `lanes:` block stands where `paid:` stood, the other old blocks go, every other line
and comment is untouched. A class the old blocks set is recorded as the OWNER's (`owner_set`), so a recommendation never replaces it. Before
anything is written the script checks that the migrated policy answers the planner's old questions as the old one did: the same providers with
paid use on, the same lead and last-chance providers in the same places; a difference stops it.

    python3 this.py                 dry run: the lanes block, the old and the implied views, the comments that go with the old blocks
    python3 this.py --apply         write (under /run/model-plan.lock), first backup `providers.yaml.bak-lanes-migration`
    python3 this.py --rollback --apply   restore that backup (refused when the policy changed after the migration, unless --force)
  --root DIR   prefix for every path (a test's scratch tree)
"""
import argparse
import fcntl
import hashlib
import importlib.util
import io
import json
import os
import sys
import time

POLICY = "/etc/litellm/providers.yaml"
LIB = "/etc/litellm/lane_policy.py"
PLAN_LOCK = "/run/model-plan.lock"
SLUG = "lanes-migration"
LOCK_WAIT = float(os.environ.get("LANE_SETTING_LOCK_WAIT", "1700"))


def md5_text(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def load_lib(root):
    path = root + LIB
    if not os.path.exists(path):
        sys.exit("%s is not installed: run rig/one-lane-setting-and-paid-free-audit-gateway.py first" % path)
    spec = importlib.util.spec_from_file_location("lane_policy_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def hold_the_plan_lock(root):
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


def views_of_old(lp, pol):
    """The three views the planner reads from the policy as it is now, by account (either spelling of a name is one account). A
    policy can already hold a partial `lanes:` block (the owner set modelscope by hand, 2026-10-06), which the planner reads over
    the old blocks for the accounts it names - so `normalise` is applied first, the same reading the planner does."""
    pol = lp.normalise(json.loads(json.dumps(pol)))

    def keyed(block, only_on=False):
        out = {}
        for name, value in ((pol.get(block) or {}) if isinstance(pol.get(block), dict) else {}).items():
            place = value if block == "paid" else lp._legacy_order(pol.get(block), name)
            if (block == "paid" and value) or (block != "paid" and place is not None):
                out[lp.provider_map.basket_of(str(name)) or str(name)] = (True if block == "paid" else place)
        return out
    return {block: keyed(block) for block in ("paid", "lead", "last_chance")}


def views_of_new(lp, pol):
    views = lp.legacy(pol)
    return {"paid": {b: True for b, on in views["paid"].items() if on},
            "lead": dict(views["lead"]), "last_chance": dict(views["last_chance"])}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--rollback", action="store_true")
    ap.add_argument("--force", action="store_true", help="roll back even though the policy changed after the migration")
    args = ap.parse_args(argv)
    root = args.root.rstrip("/")
    policy, backup, record = root + POLICY, root + POLICY + ".bak-" + SLUG, root + POLICY + "." + SLUG + ".json"
    lock = hold_the_plan_lock(root) if args.apply else None        # noqa: F841 - held until this process ends
    if args.rollback:
        if not os.path.exists(backup):
            print("%s: no backup, nothing to undo" % policy)
            return 0
        current = io.open(policy, encoding="utf-8").read()
        done = json.load(io.open(record)) if os.path.exists(record) else {}
        if done.get("after") and done["after"] != md5_text(current) and not args.force:
            sys.exit("%s changed after the migration (md5 %s, written %s): rolling back would lose those edits - nothing written; --force to do it"
                     % (policy, md5_text(current), done["after"]))
        if not args.apply:
            print("%s: would restore %s\n\n(nothing was changed: add --apply)" % (policy, backup))
            return 0
        text = io.open(backup, encoding="utf-8").read()
        tmp = policy + ".tmp-" + SLUG
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.chmod(tmp, os.stat(policy).st_mode & 0o7777)
        os.replace(tmp, policy)
        print("%s: restored from %s\nNext: model-plan --check (the old blocks again)" % (policy, backup))
        return 0
    lp = load_lib(root)
    import yaml
    before = io.open(policy, encoding="utf-8").read()
    old = yaml.safe_load(before) or {}
    after, lanes = lp.migrate_text(before)
    if after == before:
        print("%s: already migrated (no old block left, every provider has its lanes entry)" % policy)
        return 0
    new = yaml.safe_load(after) or {}
    if any(key in new for key in lp.LEGACY_BLOCKS):
        sys.exit("an old block is still in the migrated text: nothing written")
    asked_old, asked_new = views_of_old(lp, old), views_of_new(lp, new)
    print(lp.render(lanes))
    print("old blocks:      paid on %s | lead %s | last chance %s" % (sorted(asked_old["paid"]), asked_old["lead"], asked_old["last_chance"]))
    print("implied by lanes: paid on %s | lead %s | last chance %s" % (sorted(asked_new["paid"]), asked_new["lead"], asked_new["last_chance"]))
    lost = sum(1 for line in before.splitlines() if "#" in line) - sum(1 for line in after.splitlines() if "#" in line)
    print("comment lines that went with the old blocks: %d" % lost)
    if asked_old != asked_new:
        sys.exit("the migrated policy would not answer as the old one did (see the two lines above): nothing written")
    if not args.apply:
        print("\n(nothing was written: add --apply)")
        return 0
    if not os.path.exists(backup):
        with io.open(backup, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(before)
    tmp = policy + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(after)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, os.stat(policy).st_mode & 0o7777)
    os.replace(tmp, policy)
    with io.open(record, "w") as handle:
        json.dump({"before": md5_text(before), "after": md5_text(after), "at": int(time.time())}, handle)
    print("\n%s: migrated (first backup %s)\nNext: model-plan --check (the same lanes, line for line), then model-plan --apply" % (policy, backup))
    return 0


if __name__ == "__main__":
    sys.exit(main())
