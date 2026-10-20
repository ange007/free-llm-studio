#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Take cline out of the routing and mark it so the next planning pass does not put it back.

`rig-model-14`: `CLINE_API_KEY` is named by three deployments - `plan`, `plan-fb1`, `plan-paid-fb1` - and
is in no environment, so each can only answer `500 … Missing credentials`. No account exists, so this is
the second of the task's two closures: unroute the provider.

Three steps, in this order so nothing can re-plan cline in between:

1. **The catalogue tells the truth.** Every one of the 147 `cline_pass` rows says `keyless: true`, which is
   what `provider-discover` writes for a listing it could read without a key. It is the wrong field value
   for a provider whose deployments carry `api_key: os.environ/CLINE_API_KEY`: `keyless` becomes `false`.
   This is bookkeeping, not the guard - see step 3 for what actually refuses it.
2. **The policy pauses it**, with no `retry_after`, so it stays paused until a person writes a date or a
   key arrives. `paused_now()` keeps an entry whose `retry_after` is empty, so "no date" means "not yet".
   Patched as text, by line index: `providers.yaml` carries comments that `yaml.safe_dump` would delete.
3. **The routing drops it**, through `provider-apply`'s own `unroute_provider()` - the function written for
   exactly this - after `rig/.unroute-keeps-the-aliases.py` taught it that an alias onto a live group still
   resolves. The planner's own gate (`eligible()` / `deployments_without_a_key()`, installed tonight) is
   what stops a future pass restoring it; proven separately by `rig/.plan-refuses-a-key-nobody-has-probe.py`.

`--dry-run` does step 3 against a copy with the reload stubbed out, so the diff is visible before the live
file moves. `--apply` writes, and lets `unroute_provider()` call `/usr/local/bin/litellm-reload` - the only
door to a restart. Idempotent at every step. Reads key *names* only; no value is read, printed or written.
"""
import argparse
import copy
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys

import yaml

SLUG = "a-key-nobody-has"
PROVIDER = "cline_pass"
KEY_NAME = "CLINE_API_KEY"
CATALOG = "/etc/litellm/model-catalog.json"
POLICY = "/etc/litellm/providers.yaml"
CONFIG = "/etc/litellm/config.yaml"
REGISTRY = "/etc/litellm/providers-registry.json"
APPLY_TOOL = "/usr/local/bin/provider-apply"

PAUSE_BLOCK = [
    "paused:",
    "  %s:" % PROVIDER,
    "    # No `retry_after`: this is not a spent window that a date reopens. `%s` is in no" % KEY_NAME,
    "    # environment on this gateway, so every deployment of this provider answers only",
    "    # `500 ... Missing credentials`. Measured 2026-09-10: it was named by `plan`, `plan-fb1` and",
    "    # `plan-paid-fb1` - a lane's head and two first fallbacks. Put a date here, or a key in .env,",
    "    # and it plans again.",
    "    reason: 'no key on this gateway: %s is named by the config and absent from /etc/litellm/.env" % KEY_NAME,
    "      (measured 2026-09-10, rig-model-14)'",
]


def load_provider_apply():
    """Import `provider-apply` as a module. It has no `.py` suffix, so the loader is named explicitly."""
    loader = importlib.machinery.SourceFileLoader("provider_apply", APPLY_TOOL)
    spec = importlib.util.spec_from_loader("provider_apply", loader)
    module = importlib.util.module_from_spec(spec)
    saved, sys.argv = sys.argv, ["provider-apply"]
    try:
        loader.exec_module(module)
    finally:
        sys.argv = saved
    return module


def mark_catalogue(dry_run):
    """`keyless: false` on every row of the basket. Returns a line describing what changed."""
    text = io.open(CATALOG, encoding="utf-8").read()
    data = json.loads(text)
    rows = (data.get("models") or {}).get(PROVIDER)
    if rows is None:
        return "%s: no `%s` basket in the catalogue - nothing to mark" % (SLUG, PROVIDER)
    wrong = [r for r in rows if isinstance(r, dict) and r.get("keyless") is not False]
    if not wrong:
        return "%s: all %d `%s` row(s) already say keyless: false" % (SLUG, len(rows), PROVIDER)
    if dry_run:
        return ("%s: would set keyless: false on %d of %d `%s` row(s)"
                % (SLUG, len(wrong), len(rows), PROVIDER))
    for row in wrong:
        row["keyless"] = False
    note = data.setdefault("keyless_note", {})
    note[PROVIDER] = ("%s is named by the config and is in no environment on this gateway; the rows are "
                      "not keyless (measured 2026-09-10, rig-model-14)" % KEY_NAME)
    fresh = json.dumps(data, ensure_ascii=False, indent=1)
    json.loads(fresh)
    assert len(((json.loads(fresh).get("models") or {}).get(PROVIDER)) or []) == len(rows), \
        "the row count changed - refusing"
    io.open(CATALOG + ".bak-" + SLUG, "w", encoding="utf-8", newline="\n").write(text)
    temporary = CATALOG + ".new-" + SLUG
    with io.open(temporary, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(fresh)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(temporary, 0o644)
    os.replace(temporary, CATALOG)
    return ("%s: keyless: false on %d of %d `%s` row(s) (copy: %s.bak-%s)"
            % (SLUG, len(wrong), len(rows), PROVIDER, CATALOG, SLUG))


def pause_policy(dry_run):
    """Add the basket to `paused:`, patching by line index so the file's comments survive."""
    text = io.open(POLICY, encoding="utf-8").read()
    before = yaml.safe_load(text) or {}
    if PROVIDER in (before.get("paused") or {}):
        return "%s: `%s` is already paused in %s" % (SLUG, PROVIDER, POLICY)

    lines = text.split("\n")
    heads = [i for i, line in enumerate(lines) if line.rstrip() in ("paused:", "paused: null")]
    assert len(heads) == 1, "expected one top-level `paused:` in %s, found %d" % (POLICY, len(heads))
    at = heads[0]
    # It must be empty today: merging into an existing block by hand is a different, riskier edit.
    assert not (before.get("paused") or {}), \
        "`paused:` already holds %s - refusing to rewrite it blind" % sorted((before.get("paused") or {}))
    if dry_run:
        return "%s: would pause `%s` at line %d of %s" % (SLUG, PROVIDER, at + 1, POLICY)

    fresh = "\n".join(lines[:at] + PAUSE_BLOCK + lines[at + 1:])
    after = yaml.safe_load(fresh) or {}
    assert PROVIDER in (after.get("paused") or {}), "the pause did not take"
    assert set(after) == set(before), "the policy's top-level keys changed - refusing"
    for key in sorted(set(before)):
        if key != "paused":
            assert after[key] == before[key], "`%s` changed while pausing - refusing" % key
    io.open(POLICY + ".bak-" + SLUG, "w", encoding="utf-8", newline="\n").write(text)
    temporary = POLICY + ".new-" + SLUG
    with io.open(temporary, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(fresh)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(temporary, 0o644)
    os.replace(temporary, POLICY)
    return "%s: paused `%s` at line %d (copy: %s.bak-%s)" % (SLUG, PROVIDER, at + 1, POLICY, SLUG)


def unroute(dry_run):
    """Call the real `unroute_provider()`. On a dry run: against a copy, with the reload stubbed."""
    module = load_provider_apply()
    registry = json.load(io.open(REGISTRY, encoding="utf-8"))
    item = next((p for p in registry.get("providers") or [] if p.get("id") == PROVIDER), None)
    assert item, "no provider `%s` in %s" % (PROVIDER, REGISTRY)
    assert KEY_NAME in (item.get("env") or []), \
        "the registry says %s reads %s, not %s" % (PROVIDER, item.get("env"), KEY_NAME)

    live = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}
    mine = [e for e in live.get("model_list") or []
            if str((e.get("litellm_params") or {}).get("api_key") or "") == "os.environ/" + KEY_NAME]
    if not mine:
        return ["%s: no deployment reads %s - already unrouted" % (SLUG, KEY_NAME)]

    said = ["%s: %d deployment(s) read %s: %s"
            % (SLUG, len(mine), KEY_NAME, ", ".join(sorted(str(e.get("model_name")) for e in mine)))]

    if dry_run:
        copy_path = "/tmp/config.yaml.dryrun-" + SLUG
        shutil.copyfile(CONFIG, copy_path)
        module.CONFIG = copy_path

        class NoReload(object):
            """`unroute_provider()` ends by calling litellm-reload. Not on a rehearsal."""

            @staticmethod
            def run(*args, **kwargs):
                said.append("%s: (dry run) the reload was not called: %s" % (SLUG, args[0][:2]))
                return None

        real, module.subprocess = module.subprocess, NoReload
        try:
            said.append("%s: %s" % (SLUG, module.unroute_provider(item, PROVIDER)))
        finally:
            module.subprocess = real
        after = yaml.safe_load(io.open(copy_path, encoding="utf-8").read()) or {}
    else:
        said.append("%s: %s" % (SLUG, module.unroute_provider(item, PROVIDER)))
        after = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}

    b, a = live.get("router_settings") or {}, after.get("router_settings") or {}
    said.append("%s: deployments %d -> %d" % (SLUG, len(live.get("model_list") or []),
                                              len(after.get("model_list") or [])))
    for kind in ("fallbacks", "content_policy_fallbacks", "context_window_fallbacks"):
        said.append("%s: %-26s %d -> %d row(s)" % (SLUG, kind, len(b.get(kind) or []), len(a.get(kind) or [])))
    names = {str(e.get("model_name")) for e in after.get("model_list") or []}
    alias = a.get("model_group_alias") or {}
    resolvable = names | {str(k) for k, v in alias.items() if str(v) in names}
    dead = sorted({str(link) for kind in ("fallbacks", "content_policy_fallbacks", "context_window_fallbacks")
                   for row in (a.get(kind) or []) if isinstance(row, dict)
                   for links in row.values() for link in (links or [])
                   if str(link) not in resolvable})
    said.append("%s: chain links pointing at nothing afterwards: %d %s" % (SLUG, len(dead), dead[:8]))
    return said


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--apply", action="store_true", help="write; otherwise it is a rehearsal")
    args = parser.parse_args()
    dry_run = not args.apply
    if dry_run:
        print("%s: DRY RUN - nothing is written\n" % SLUG)
    print(mark_catalogue(dry_run))
    print(pause_policy(dry_run))
    for line in unroute(dry_run):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
