#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rig-model-48: give `prune_dead` the three removal guards `model-prune` already has, by sharing them.

`model-watch` was reconciled from two drifted copies into one tool on 2026-09-13 (`rig-repo-05`). The
merged result carries a second remover - `prune_dead`, which strips twice-dead links out of the fallback
chains - and that remover had none of `model-prune`'s protections: it would happily take the local floor
(`code-local`, `fast-local`, and on this rig also `agent`, `bulk-fb5`, `fast-fb4`, `plan-paid-fb3`), an
alias named in the quarantine `keep:` list, or the last surviving link of a chain, leaving `alias: []`
behind - something `model-prune` explicitly refuses to write.

Nothing is removable today (the three names in `__failing__` sit outside all 49 chains), so this changes
no live behaviour. It changes what happens the first day one of them lands in a chain.

The guards are *not* copied. They move into `/usr/local/lib/free-llm/prune_guard.py` - the same
shared-module shelf `tool_probe.py` already lives on, and for the same reason: `tool_probe` exists because
two tools published opposite verdicts about one model, and this exists because two removers held opposite
opinions about what may be removed. `model-prune` is rewritten to call the shared function too, so there
is one copy rather than two that can drift apart again.

Idempotent: re-running installs nothing it has already installed. Every file is parsed with `ast.parse`
before it goes anywhere, written to a temporary beside the target, `os.chmod`-ed to the *original* file's
mode (review-server lost its executable bit exactly this way earlier tonight), fsync-ed, and moved into
place with `os.replace`. A `.bak-prune-dead-has-none-of-model-prunes-guards` is left beside each file.
"""
import ast
import io
import os
import sys

SLUG = "prune-dead-has-none-of-model-prunes-guards"
LIB = "/usr/local/lib/free-llm"
GUARD = LIB + "/prune_guard.py"
PRUNE = "/usr/local/bin/model-prune"
WATCH = "/usr/local/bin/model-watch"

PRUNE_GUARD_SOURCE = '''# -*- coding: utf-8 -*-
"""Whether a route is safe to remove. One answer, for every tool on this rig that removes one.

Why a module and not a check inside each tool: on 2026-09-13 `model-watch` was found to be two drifted
copies of a single tool (`rig-repo-05`), and the merged result was then found to contain a second remover -
`prune_dead` - carrying none of `model-prune`'s protections (`rig-model-48`). It could have stripped the
local floor, a keep-listed alias, or a chain's last surviving link, and it could do so precisely because
the judgment lived *inside* `model-prune` rather than beside it. Written once, here, a disagreement between
the two removers stops being possible rather than merely unlikely.

Three things are never removed, whatever a probe reports:

  * **the local floor** - what this machine serves itself, the last resort at the end of every chain. It
    fails while ollama loads weights and answers again a minute later; a remover that believes the probe
    deletes the one route that does not depend on somebody else's uptime.
  * **anything named in `keep:`** in the quarantine file - the override for what these rules do not cover.
  * **the last surviving route** - removing it turns "slow" into "no such model", which is the single
    failure the fallback chain existed to prevent.

The first two are the same question wherever they are asked, and are answered here in full. The third is
one principle asked at two levels: `model-prune` removes an alias from `model_list`, `prune_dead` removes
a link from one fallback chain. So the caller passes `survivors` - whatever would still answer once the
thing is gone - and `refusal()` decides. One function, three checks, both removers.

Nothing here writes anything. `model-prune` owns the quarantine file; this module only reads its keep-list.
"""
import io

QUARANTINE = "/etc/litellm/quarantine.yaml"

# What "served by this machine" looks like in `litellm_params.model`. A tuple rather than a regex because
# it is matched with str.startswith in one place and nowhere else.
LOCAL_PREFIXES = ("ollama", "openai/local", "hosted_vllm")


def local_aliases(config):
    """Every alias the machine itself serves - the floor every fallback chain ends on."""
    names = set()
    for entry in (config or {}).get("model_list") or []:
        model = str((entry.get("litellm_params") or {}).get("model") or "")
        if model.startswith(LOCAL_PREFIXES):
            names.add(entry.get("model_name"))
    names.discard(None)
    return names


def keep_aliases(quarantine=None, path=None):
    """The `keep:` list - aliases never to touch. Pass a loaded quarantine, or let this read the file.

    A quarantine that is missing or unreadable yields an empty keep-list, which is how `model-prune` has
    always treated it. That is a real weakening of one protection, so it is said out loud rather than
    hidden: the other two guards do not read this file at all and are unaffected by losing it.

    `path` is resolved at call time, not bound as a default, so a test can point the whole rig's keep-list
    at a fixture by setting `prune_guard.QUARANTINE` - and so exercise this function rather than a stub
    standing in for it.
    """
    if quarantine is None:
        try:
            import yaml
            quarantine = yaml.safe_load(io.open(path or QUARANTINE, encoding="utf-8").read()) or {}
        except Exception:                                    # noqa: BLE001 - no keep-list is not an error
            quarantine = {}
    return set(quarantine.get("keep") or [])


def protected_by(alias, keep=(), local=()):
    """Why `alias` may never be removed at all, or None. The two exemptions no counter can overrule."""
    if alias in set(keep or ()):
        return "on the keep-list"
    if alias in set(local or ()):
        return "the local floor"
    return None


def refusal(alias, survivors, keep=(), local=()):
    """Why `alias` must not be removed here, or None when it may be.

    `survivors` is whatever would still answer once it is gone - the config's other aliases for
    `model-prune`, the chain's other links for `prune_dead`. Empty means this is the last route there is.
    """
    why = protected_by(alias, keep, local)
    if why:
        return why
    if not survivors:
        return "the last surviving route"
    return None
'''

# --- model-prune: stop owning the judgment, start calling it -------------------------------------------

PRUNE_EDITS = [
    (
        'CONFIG = "/etc/litellm/config.yaml"\n'
        'QUARANTINE = "/etc/litellm/quarantine.yaml"\n',

        'sys.path.insert(0, "/usr/local/lib/free-llm")\n'
        'import prune_guard                                           # noqa: E402\n'
        '\n'
        'CONFIG = "/etc/litellm/config.yaml"\n'
        '# One literal, in the module that reads it and in the tool that writes it.\n'
        'QUARANTINE = prune_guard.QUARANTINE\n',
    ),
    (
        # The local floor moves to prune_guard; `model-watch` needs the same answer and had none.
        'def local_aliases(config):\n'
        '    """Anything served by the machine itself — the floor every fallback chain ends on."""\n'
        '    names = set()\n'
        '    for entry in config.get("model_list") or []:\n'
        '        model = str((entry.get("litellm_params") or {}).get("model") or "")\n'
        '        if model.startswith(("ollama", "openai/local", "hosted_vllm")):\n'
        '            names.add(entry.get("model_name"))\n'
        '    return names\n'
        '\n'
        '\n',

        '',
    ),
    (
        '    quarantine = load_quarantine()\n'
        '    protected = set(quarantine.get("keep") or []) | local_aliases(config)\n',

        '    quarantine = load_quarantine()\n'
        '    keep = prune_guard.keep_aliases(quarantine)\n'
        '    local = prune_guard.local_aliases(config)\n',
    ),
    (
        '            if alias in protected:\n'
        '                log("%s is protected — not touched even on demand" % alias)\n'
        '                continue\n',

        '            why = prune_guard.protected_by(alias, keep, local)\n'
        '            if why:\n'
        '                log("%s is %s — not touched even on demand" % (alias, why))\n'
        '                continue\n',
    ),
    (
        '        if record["strikes"] >= STRIKES:\n'
        '            if alias in protected:\n'
        '                log("  but %s is protected — left alone" % alias)\n'
        '            elif counts[alias] <= 1 and len(counts) <= 1:\n'
        '                log("  but %s is the only alias — left alone" % alias)\n'
        '            else:\n'
        '                doomed.append((alias, record))\n',

        '        if record["strikes"] >= STRIKES:\n'
        '            # The last-route guard is now asked of the aliases that would remain, which is what\n'
        '            # this tool\'s own docstring always claimed it asked. The old test additionally\n'
        '            # required the alias to have a single deployment, so a lone alias with two of them\n'
        '            # slipped past it. Neither test can fire against a config with dozens of aliases, so\n'
        '            # this changes nothing here - and where they differ, refusing is the safe side.\n'
        '            why = prune_guard.refusal(alias, [name for name in counts if name != alias],\n'
        '                                      keep, local)\n'
        '            if why:\n'
        '                log("  but %s is %s — left alone" % (alias, why))\n'
        '            else:\n'
        '                doomed.append((alias, record))\n',
    ),
]

# --- model-watch: prune_dead asks the same question ----------------------------------------------------

WATCH_IMPORT = (
    'import urllib.request\n'
    '\n'
    '# 2 rather than 1 because',

    'import urllib.request\n'
    '\n'
    'sys.path.insert(0, "/usr/local/lib/free-llm")\n'
    'import prune_guard                                       # noqa: E402\n'
    '\n'
    '# 2 rather than 1 because',
)

PRUNE_DEAD_OLD = '''def prune_dead(verdicts, state):
    """Drop links that failed this sweep and the previous one from every chain. Returns what went.

    Twice, not once: a single failure is as likely to be a rate limit as a dead model, and removing a link
    on one bad minute is how a chain loses a route that was fine an hour later.
    """
    failing = {alias for alias, verdict in verdicts.items()
               if not verdict.get("ok") and not verdict.get("slow")}
    previous = set(state.get("__failing__") or [])
    twice = sorted(failing & previous)
    state["__failing__"] = sorted(failing)
    if not twice or not os.path.exists(CONFIG_PATH):
        return []
    try:
        import yaml
        config = yaml.safe_load(io.open(CONFIG_PATH, encoding="utf-8").read()) or {}
    except Exception as error:                                    # noqa: BLE001
        print("  [!] the config could not be read: %s" % str(error)[:80])
        return []
    removed = []
    for item in (config.get("router_settings") or {}).get("fallbacks") or []:
        if not isinstance(item, dict):
            continue
        for alias, chain in list(item.items()):
            if not isinstance(chain, list):
                continue
            keep = [name for name in chain if name not in twice]
            if len(keep) != len(chain):
                removed.append((alias, [name for name in chain if name in twice]))
                item[alias] = keep
    if not removed:
        return []
'''

PRUNE_DEAD_NEW = '''def prune_dead(verdicts, state):
    """Drop links that failed this sweep and the previous one from every chain. Returns what went.

    Twice, not once: a single failure is as likely to be a rate limit as a dead model, and removing a link
    on one bad minute is how a chain loses a route that was fine an hour later.

    What may not be dropped at all is `prune_guard`'s judgment - the same call `model-prune` makes before
    it removes an alias, rather than a second copy of it that would drift from it the way this tool itself
    was found drifted into two copies (`rig-model-48`). The local floor and the keep-list are settled once
    for the whole sweep, because they are properties of a name. The last-surviving-link question is asked
    per chain, because a chain is the level this tool removes at: a chain that would be emptied is left
    exactly as it was. An empty chain is not safer than a chain with a dead link in it - `model-prune`
    does not leave `alias: []` behind either, and something has to answer.
    """
    failing = {alias for alias, verdict in verdicts.items()
               if not verdict.get("ok") and not verdict.get("slow")}
    previous = set(state.get("__failing__") or [])
    twice = sorted(failing & previous)
    state["__failing__"] = sorted(failing)
    if not twice or not os.path.exists(CONFIG_PATH):
        return []
    try:
        import yaml
        config = yaml.safe_load(io.open(CONFIG_PATH, encoding="utf-8").read()) or {}
    except Exception as error:                                    # noqa: BLE001
        print("  [!] the config could not be read: %s" % str(error)[:80])
        return []

    keep_list = prune_guard.keep_aliases()
    local = prune_guard.local_aliases(config)
    doomed = set()
    for name in twice:
        why = prune_guard.protected_by(name, keep_list, local)
        if why:
            print("  %s has failed twice, but it is %s - left in every chain" % (name, why))
        else:
            doomed.add(name)
    if not doomed:
        return []

    removed = []
    for item in (config.get("router_settings") or {}).get("fallbacks") or []:
        if not isinstance(item, dict):
            continue
        for alias, chain in list(item.items()):
            if not isinstance(chain, list):
                continue
            survivors = [name for name in chain if name not in doomed]
            gone = []
            for name in chain:
                if name not in doomed:
                    continue
                why = prune_guard.refusal(name, survivors, keep_list, local)
                if why:
                    print("  `%s`: %s has failed twice, but it is %s - the chain is left as it was"
                          % (alias, name, why))
                else:
                    gone.append(name)
            if gone:
                removed.append((alias, gone))
                item[alias] = [name for name in chain if name not in gone]
    if not removed:
        return []
'''


def install(path, text, mode=None):
    """Parse, back up, write beside, chmod to the original's mode, fsync, os.replace."""
    ast.parse(text)                                          # never install what python cannot read
    exists = os.path.exists(path)
    if mode is None:
        mode = os.stat(path).st_mode & 0o7777 if exists else 0o644
    if exists:
        backup = path + ".bak-" + SLUG
        if not os.path.exists(backup):
            with io.open(path, encoding="utf-8") as fh:
                original = fh.read()
            with io.open(backup, "w", encoding="utf-8") as fh:
                fh.write(original)
    tmp = path + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)                                      # the mode of the file being replaced, not 644
    os.replace(tmp, path)
    print("  installed %s (mode %o)" % (path, mode))


def read(path):
    with io.open(path, encoding="utf-8") as fh:
        return fh.read()


def main():
    changed = []

    # 1. the shared judgment
    if os.path.isdir(LIB) and os.path.exists(GUARD) and read(GUARD) == PRUNE_GUARD_SOURCE:
        print("  prune_guard.py is already the one we install - nothing to do")
    else:
        os.makedirs(LIB, exist_ok=True)
        install(GUARD, PRUNE_GUARD_SOURCE, mode=0o644)
        changed.append(GUARD)

    # 2. model-prune calls it instead of owning it
    text = read(PRUNE)
    if "prune_guard" in text:
        print("  model-prune already calls prune_guard - nothing to do")
    else:
        for old, new in PRUNE_EDITS:
            if old not in text:
                sys.exit("model-prune: anchor not found, refusing to guess:\n%s" % old[:120])
            if text.count(old) != 1:
                sys.exit("model-prune: anchor is not unique, refusing to guess:\n%s" % old[:120])
            text = text.replace(old, new)
        install(PRUNE, text)
        changed.append(PRUNE)

    # 3. prune_dead asks the same question
    text = read(WATCH)
    if "prune_guard" in text:
        print("  model-watch already calls prune_guard - nothing to do")
    else:
        for old, new in (WATCH_IMPORT, (PRUNE_DEAD_OLD, PRUNE_DEAD_NEW)):
            if old not in text:
                sys.exit("model-watch: anchor not found, refusing to guess:\n%s" % old[:160])
            if text.count(old) != 1:
                sys.exit("model-watch: anchor is not unique, refusing to guess:\n%s" % old[:160])
            text = text.replace(old, new)
        install(WATCH, text)
        changed.append(WATCH)

    print("\n  %d file(s) changed" % len(changed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
