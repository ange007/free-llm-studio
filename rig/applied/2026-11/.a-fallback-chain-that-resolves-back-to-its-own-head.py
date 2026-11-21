# -*- coding: utf-8 -*-
"""`rig-model-54`: an alias that shadows the real deployment it sits beside.

Measured live on the gateway (LXC 104), `/etc/litellm/config.yaml` written 2026-09-13 20:06, litellm
1.99.0 installed at `/root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/litellm`:

`model-plan`'s `alias_stale_links()` writes `model_group_alias["<lane>-fbN"] = "<lane>"` for every
fallback slot the current plan did not fill with a real deployment, so a caller still holding that name
from before a renumbering gets something rather than a `400 Invalid model name`. It only ever adds
these - once a later plan fills that same slot with a real deployment, the old alias is left standing
beside it. Confirmed on the live file: 18 names are simultaneously a real `model_list` group and a
`model_group_alias` key - `code-fb2..5`, `plan-fb2..5`, `review-fb2..5`, `reasoning-fb1..6`, the entire
tail of four of the rig's core lanes.

Read against the installed router rather than the code's own comment (which describes the wrong
version): `router.py::_common_checks_available_deployment` calls `_get_model_from_alias` and reassigns
`model` to the alias target *before* it ever looks at real deployments -

    _model_from_alias: Final = self._get_model_from_alias(model=model)
    if _model_from_alias is not None:
        model = _model_from_alias
    _routing_group_deployments: Final = self._get_routing_group_deployments(model=model, ...)

and `router_utils/common_utils.py::resolve_model_group_alias` is a bare `dict.get`, with no check for
whether the original name is itself a real group. The method's own docstring at
`Router._get_all_deployments_for_pattern... ` (line ~1147) states the precedence plainly: "specific
deployment > model id > model_group_alias > routing group > model_name > ...". So a name that is both
real and aliased always resolves to the alias target, never to itself - every one of those 18 names,
asked for, sends the caller back to the lane head instead of to the fallback deployment sitting right
there in `model_list`. `reasoning`'s whole six-hop chain is presently inert this way; so are three of
`code`'s four hops, `plan`'s, and `review`'s.

The fix is not "stop adding new stale aliases" - it already does that (`if aliases.get(link) == lane:
continue`). It is: the moment `link` is itself a real `model_list` group this pass, delete whatever
alias entry that key carries, in the same write, rather than merely skip renewing it. Nothing else
about the function changes - the hand-written entries (`lane`, the Claude client names) never match the
`<lane>-fbN` shape this loop touches, and the "add for an empty slot" half is exactly as needed for a
client still holding a pre-renumbering fallback name.

Not changed here, on purpose: `resolvable_names()` counting a `model_group_alias` key as proof a name
resolves. The companion complaint - that this hides "dangling head" fallback rows like `code-fb1`
(alias-only, no real deployment) from `prune_chain_links()` - does not hold up against the traced
dispatch path. `Router.async_function_with_fallbacks_common_utils` reads `original_model_group =
kwargs.get("model")`, and that `kwargs` is the caller's own request dict, captured before
`_common_checks_available_deployment` ever rewrites anything for deployment selection; the alias
rewrite is local to picking a deployment for *this* call, not to what the fallback machinery keys on
when *that* call fails. So a caller who names `code-fb1` directly - the exact scenario
`alias_stale_links()`'s own docstring exists for - is served via the alias, and if that also fails, the
fallback row headed `code-fb1` is exactly what the router keys on next. Pruning it because
`resolvable_names()` "shouldn't" count the alias would delete a row that is reachable and working,
which is precisely the regression `rig-model-14` measured and is the reason that function counts
aliases at all. Left alone pending its own measurement.

Installs onto `model-plan` only. Idempotent: a file already carrying `rig-model-54` in
`alias_stale_links()` is left alone.
"""
import argparse
import ast
import os
import subprocess
import sys

GUARD = "rig-model-54"

FUNC_OLD = '''def alias_stale_links(cfg, plan):
    """Point `<lane>-fbN` at `<lane>` for every N the plan did not write. Returns what was added.

    A chain is renumbered whenever a basket is paused or a model is denied, so a client holding
    `reasoning-fb1` can find itself naming nothing: LiteLLM answers `400 Invalid model name`, and the
    caller cannot always be changed - the room that burned a day on this has
    `supports_runtime_model_switch: false`.

    `model_group_alias` is only consulted when the name is not a real group, so this cannot shadow a link
    that does exist, and the hand-written entries (`lane`, the Claude names) are kept.
    """
    names = {str(item.get("model_name")) for item in (cfg.get("model_list") or [])}
    settings = cfg.setdefault("router_settings", {})
    aliases = settings.setdefault("model_group_alias", {}) or {}
    added = []
    for lane in AGENT_LANES:
        if lane not in names:
            continue                                              # the lane itself is not there: say nothing
        for number in range(1, 9):
            link = "%s-fb%d" % (lane, number)
            if link in names:
                continue                                          # a real group; leave it alone
            if aliases.get(link) == lane:
                continue
            aliases[link] = lane
            added.append(link)
    settings["model_group_alias"] = aliases
    return added'''

FUNC_NEW = '''def alias_stale_links(cfg, plan):
    """Point `<lane>-fbN` at `<lane>` for every N the plan did not write, and remove that alias the
    moment a later plan fills the same slot with a real deployment. Returns `(added, removed)`.

    A chain is renumbered whenever a basket is paused or a model is denied, so a client holding
    `reasoning-fb1` can find itself naming nothing: LiteLLM answers `400 Invalid model name`, and the
    caller cannot always be changed - the room that burned a day on this has
    `supports_runtime_model_switch: false`.

    rig-model-54: on litellm 1.99.0 `model_group_alias` is consulted unconditionally, before this
    router ever looks for a real deployment of the same name -
    `router.py::_common_checks_available_deployment` calls `_get_model_from_alias` first and reassigns
    `model` to the target whenever the map has an entry, and
    `router_utils/common_utils.py::resolve_model_group_alias` is a bare dict lookup with no check for
    whether the original name is itself a real group. So a name cannot be both a real `model_list`
    group and an alias key without the alias winning every time - measured live, `code-fb2..5`,
    `plan-fb2..5`, `review-fb2..5` and `reasoning-fb1..6` carried both at once, and every one of those
    18 hops resolved back to the lane head instead of the fallback deployment sitting right there in
    `model_list`. The old comment above used to claim the alias was "only consulted when the name is
    not a real group" - that described a different version; this one does not do that.
    """
    names = {str(item.get("model_name")) for item in (cfg.get("model_list") or [])}
    settings = cfg.setdefault("router_settings", {})
    aliases = settings.setdefault("model_group_alias", {}) or {}
    added, removed = [], []
    for lane in AGENT_LANES:
        if lane not in names:
            continue                                              # the lane itself is not there: say nothing
        for number in range(1, 9):
            link = "%s-fb%d" % (lane, number)
            if link in names:
                if link in aliases:
                    del aliases[link]
                    removed.append(link)
                continue                                          # a real group now; no alias may shadow it
            if aliases.get(link) == lane:
                continue
            aliases[link] = lane
            added.append(link)
    settings["model_group_alias"] = aliases
    return added, removed'''


CALL_OLD = '''    stale = alias_stale_links(cfg, plan)
    if stale:
        print("   %d stale chain link(s) now resolve to their lane: %s"
              % (len(stale), ", ".join(stale[:8]) + (" …" if len(stale) > 8 else "")))'''

CALL_NEW = '''    stale, restored = alias_stale_links(cfg, plan)
    if stale:
        print("   %d stale chain link(s) now resolve to their lane: %s"
              % (len(stale), ", ".join(stale[:8]) + (" …" if len(stale) > 8 else "")))
    if restored:
        print("   rig-model-54: %d chain link(s) had a stale alias removed - a real deployment now "
              "fills that slot and no longer sits behind an alias shadowing it: %s"
              % (len(restored), ", ".join(restored[:8]) + (" …" if len(restored) > 8 else "")))'''


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def patch(path, slug):
    if not os.path.isfile(path):
        print("  [!!] %s: not here" % path)
        return 0
    text = read(path)
    if GUARD in text:
        print("  %s: already carries %s - skipped" % (os.path.basename(path), GUARD))
        return 0
    for old, new in ((FUNC_OLD, FUNC_NEW), (CALL_OLD, CALL_NEW)):
        if old not in text:
            raise SystemExit("  [!!] %s: anchor not found, refusing to guess:\n%s"
                             % (path, old.strip().splitlines()[0]))
        if text.count(old) != 1:
            raise SystemExit("  [!!] %s: anchor appears %d times, refusing to guess:\n%s"
                             % (path, text.count(old), old.strip().splitlines()[0]))
        text = text.replace(old, new, 1)
    ast.parse(text)          # refuse to install something that does not even parse
    with open(path + slug, "w", encoding="utf-8", newline="") as backup:
        backup.write(read(path))
    # The mode is read before the write and restored before the rename - a sibling tool lost its
    # executable bit to exactly this sequence once, and systemd answered 203/EXEC for it.
    mode = os.stat(path).st_mode & 0o7777
    tmp = path + ".tmp-rm54"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("  %s: a filled fallback slot no longer keeps its stale alias (mode %o kept, backup at %s)"
          % (os.path.basename(path), mode, os.path.basename(path) + slug))
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model-plan", action="append", default=[],
                        help="path(s) to model-plan to patch; may be given more than once")
    args = parser.parse_args()
    slug = ".bak-fallback-alias-shadowing"
    changed = 0
    for path in args.model_plan:
        changed += patch(path, slug)
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
