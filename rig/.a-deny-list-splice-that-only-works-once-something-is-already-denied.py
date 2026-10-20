# -*- coding: utf-8 -*-
"""Land the first deny after a fresh install, instead of a false "denied" and a silently unmoved file.

Measured for rig-model-59: `model-guard`, `model-refusals` and `model-daily-cap` add a deny entry by
splicing text after the literal `\\ndeny:\\n` (block-style YAML). A fresh install's own example policy
(this repo's `providers.example.yaml`, and free-llm-core's `policy/providers.example.yaml`) ships
`deny: {}` (flow-style) - the anchor does not exist yet, `.replace()`/`.find()` match nothing, and the
write silently no-ops. `model-guard` is the worst of the three: it still prints "denied <model> ..."
and returns True, so nothing about the run says the policy was left untouched. `model-daily-cap`
returns the policy text unchanged with no message at all. `model-refusals` already had a loud "the
policy has no deny block" refusal for this exact case - but the three disagreed on what to do, and
none of them could actually record the entry. `litellm-unpin` hits the same anchor and already prints
"the policy has no deny section — leaving it alone" rather than doing nothing silently - the closest
thing this rig had to a correct answer, and the shape the other three are brought to match.

Fix, identical across all four: normalise flow-style `deny: {}` / `deny: null` / `deny: ~` to a bare
block-style `deny:` before splicing - the same idiom `model-daily-cap`'s own `provider_budgets`
already uses to normalise `paused:`, and the same empty mapping to every reader in this rig (they all
read `.get("deny") or {}`, confirmed for `model-plan`, `policy-drift`, `model-widen` and `chain-audit`).
Chosen over "fail loudly and identically" because it costs a five-line helper per tool and means the
tool actually does its job the moment the deny list is next emptied, rather than merely explaining why
it didn't - turning one empty flow mapping into the equivalent empty block mapping is a same-format,
text-level move, not a real YAML restructuring, so it fits the raw-text-splice style the whole
policy-write pipeline already uses everywhere else. Each of the four still falls back to a loud,
identical refusal if `deny:` is not found at all after normalising - a policy with no `deny:` key
whatsoever is a different and worse problem than the one this fixes.

Verified against a copy of the live policy with its `deny:` block replaced by `deny: {}`: before this
fix, `model-guard` reported "denied ..." (True) while writing nothing back; `model-daily-cap` silently
returned the text unchanged; `model-refusals` and `litellm-unpin` refused with a message but neither
recorded anything either. After this fix, all four land the entry. The live policy at
/etc/litellm/providers.yaml already has real block-style `deny:` entries, so installing this patch
changes nothing about its current content - the new code path only fires the next time the deny list
is completely empty.
"""
import ast
import io
import os
import shutil

BIN = "/usr/local/bin"

PATCHES = []

# ---------------------------------------------------------------------------------------------
# model-guard
# ---------------------------------------------------------------------------------------------
PATCHES.append((
    os.path.join(BIN, "model-guard"),
    "guard",
    '''def deny(model, verdict, detail, dry_run):
    """Take a model out of the agent tiers, with the reason and the date, so it can be lifted later."""
    text = io.open(POLICY, encoding="utf-8").read()
    # Scoped to the `deny:` block. Unscoped, this matched any two-space key in the policy - and 43 of the
    # 72 are not denies, including every key under `model_capacity:`. So the guard reported "already in
    # deny" and returned False for 13 models it had never denied, among them gemini-3.5-flash-lite, gemma,
    # kimi-k3 and minimax-m2.7. `model-repair` documents this same trap and scopes its edit.
    block = ""
    start = text.find("\\ndeny:\\n")
    if start >= 0:
        rest = text[start + 7:]
        end = re.search(r"^[a-z_]+:", rest, re.M)
        block = rest[:end.start()] if end else rest
    if re.search(r"^  %s:" % re.escape(model), block, re.M):
        say("  %s is already in deny" % model)
        return False
    # Every line of the comment carries its own `#`. The first version prefixed only the first one, and
    # the second line - prose with a colon in it - made the whole policy unparseable for every tool that
    # reads it.
    entry = ('  %s:\\n'
             '    %s on %s: a %sk-token request with tools got "%s" (%s).\\n'
             '    # The gateway counts such a call as a success, so nothing that measures failures can see\\n'
             '    # it. Left in `fast` and `bulk`.\\n'
             '    reason: "%s at agent request size (%s)"\\n'
             '    tiers: [code, review, reasoning, plan, plan-paid]\\n'
             % (model, MARK, datetime.date.today().isoformat(), PROBE_TOKENS // 1000, verdict,
                detail[:60].replace('"', "'").replace("\\n", " "), verdict,
                datetime.date.today().isoformat()))
    if dry_run:
        say("  would deny %s (%s)" % (model, verdict))
        return True
    fresh = text.replace("\\ndeny:\\n", "\\ndeny:\\n" + entry, 1)
    # Parse before writing. Twice tonight a tool of mine left this file unreadable for every other tool;
    # a failed check costs one skipped deny, an unparseable policy costs the whole rig.
    try:
        import yaml as _yaml
        _yaml.safe_load(fresh)
    except Exception as error:                                    # noqa: BLE001
        say("  [!!] the deny entry would not parse (%s) - the policy is untouched" % str(error)[:70])
        return False
    io.open(POLICY + ".bak-guard", "w", encoding="utf-8").write(text)
    io.open(POLICY, "w", encoding="utf-8", newline="\\n").write(fresh)
    say("  denied %s for the agent tiers: %s" % (model, verdict))
    return True''',
    '''def ensure_block_deny(text):
    """Turn a fresh install's flow-style `deny: {}` into the block-style `deny:` this file splices after.

    `deny: {}` (or `deny: null` / `deny: ~`, what an earlier `yaml.safe_dump` can leave behind) is the
    same empty mapping as a bare `deny:` to every reader in this rig - they all do `.get("deny") or {}`.
    But the literal `\\ndeny:\\n` this tool anchors on only exists in the block form, so a fresh install
    (free-llm-core's own example policy ships flow-style) made the very first deny silently no-op:
    `.replace()` matched nothing, and this function still reported success. Same idiom
    `provider_budgets` in model-daily-cap already uses to normalise `paused:`.
    """
    for empty in ("\\ndeny: {}\\n", "\\ndeny: null\\n", "\\ndeny: ~\\n"):
        if empty in text:
            return text.replace(empty, "\\ndeny:\\n", 1)
    return text


def deny(model, verdict, detail, dry_run):
    """Take a model out of the agent tiers, with the reason and the date, so it can be lifted later."""
    original = io.open(POLICY, encoding="utf-8").read()
    text = ensure_block_deny(original)
    # Scoped to the `deny:` block. Unscoped, this matched any two-space key in the policy - and 43 of the
    # 72 are not denies, including every key under `model_capacity:`. So the guard reported "already in
    # deny" and returned False for 13 models it had never denied, among them gemini-3.5-flash-lite, gemma,
    # kimi-k3 and minimax-m2.7. `model-repair` documents this same trap and scopes its edit.
    block = ""
    start = text.find("\\ndeny:\\n")
    if start >= 0:
        rest = text[start + 7:]
        end = re.search(r"^[a-z_]+:", rest, re.M)
        block = rest[:end.start()] if end else rest
    if re.search(r"^  %s:" % re.escape(model), block, re.M):
        say("  %s is already in deny" % model)
        return False
    # Every line of the comment carries its own `#`. The first version prefixed only the first one, and
    # the second line - prose with a colon in it - made the whole policy unparseable for every tool that
    # reads it.
    entry = ('  %s:\\n'
             '    %s on %s: a %sk-token request with tools got "%s" (%s).\\n'
             '    # The gateway counts such a call as a success, so nothing that measures failures can see\\n'
             '    # it. Left in `fast` and `bulk`.\\n'
             '    reason: "%s at agent request size (%s)"\\n'
             '    tiers: [code, review, reasoning, plan, plan-paid]\\n'
             % (model, MARK, datetime.date.today().isoformat(), PROBE_TOKENS // 1000, verdict,
                detail[:60].replace('"', "'").replace("\\n", " "), verdict,
                datetime.date.today().isoformat()))
    if dry_run:
        say("  would deny %s (%s)" % (model, verdict))
        return True
    if start < 0:
        say("  [!!] the policy has no deny section - leaving it alone")
        return False
    fresh = text.replace("\\ndeny:\\n", "\\ndeny:\\n" + entry, 1)
    # Parse before writing. Twice tonight a tool of mine left this file unreadable for every other tool;
    # a failed check costs one skipped deny, an unparseable policy costs the whole rig.
    try:
        import yaml as _yaml
        _yaml.safe_load(fresh)
    except Exception as error:                                    # noqa: BLE001
        say("  [!!] the deny entry would not parse (%s) - the policy is untouched" % str(error)[:70])
        return False
    io.open(POLICY + ".bak-guard", "w", encoding="utf-8").write(original)
    io.open(POLICY, "w", encoding="utf-8", newline="\\n").write(fresh)
    say("  denied %s for the agent tiers: %s" % (model, verdict))
    return True''',
))

# ---------------------------------------------------------------------------------------------
# model-refusals
# ---------------------------------------------------------------------------------------------
PATCHES.append((
    os.path.join(BIN, "model-refusals"),
    "refusals",
    '''def add_deny(route, calls, failed, size, dry_run):
    text = io.open(POLICY, encoding="utf-8").read()
    if already_denied(text, route):
        return False
    if "\\ndeny:\\n" not in text:
        say("  [!!] the policy has no deny block")
        return False
    if dry_run:
        say("  would deny %s (%d/%d failed, ~%dk tokens)" % (route, failed, calls, size // 1000))
        return True
    io.open(POLICY + ".bak-refusals", "w", encoding="utf-8").write(text)
    io.open(POLICY, "w", encoding="utf-8", newline="\\n").write(
        text.replace("\\ndeny:\\n", "\\ndeny:\\n" + deny_block(route, calls, failed, size), 1))''',
    '''def ensure_block_deny(text):
    """Turn a fresh install's flow-style `deny: {}` into the block-style `deny:` this file splices after.

    `deny: {}` (or `deny: null` / `deny: ~`) is the same empty mapping as a bare `deny:` to every reader
    in this rig - they all do `.get("deny") or {}`. But the literal `\\ndeny:\\n` this tool anchors on only
    exists in the block form, and a fresh install (free-llm-core's own example policy) ships flow-style -
    normalise it first so the anchor check below actually fires on real emptiness, not on formatting.
    """
    for empty in ("\\ndeny: {}\\n", "\\ndeny: null\\n", "\\ndeny: ~\\n"):
        if empty in text:
            return text.replace(empty, "\\ndeny:\\n", 1)
    return text


def add_deny(route, calls, failed, size, dry_run):
    original = io.open(POLICY, encoding="utf-8").read()
    text = ensure_block_deny(original)
    if already_denied(text, route):
        return False
    if "\\ndeny:\\n" not in text:
        say("  [!!] the policy has no deny block")
        return False
    if dry_run:
        say("  would deny %s (%d/%d failed, ~%dk tokens)" % (route, failed, calls, size // 1000))
        return True
    io.open(POLICY + ".bak-refusals", "w", encoding="utf-8").write(original)
    io.open(POLICY, "w", encoding="utf-8", newline="\\n").write(
        text.replace("\\ndeny:\\n", "\\ndeny:\\n" + deny_block(route, calls, failed, size), 1))''',
))

# ---------------------------------------------------------------------------------------------
# model-daily-cap
# ---------------------------------------------------------------------------------------------
PATCHES.append((
    os.path.join(BIN, "model-daily-cap"),
    "dailycap",
    '''def add_block(policy_text, model, used, cap, today):
    model = catalogue_id_for(model)
    entry = (
        "  %s:\\n"
        "    %s\\n"
        "    # Spent %d of %d in a day — after that the provider returns 429, and every step pays with an\\n"
        "    # error before the chain moves on. It clears itself the next day.\\n"
        # A quoted scalar, not a comment: `reason: # auto: …` parses to null, and every reader then
        # printed "forbidden by the policy" instead of the evidence.
        "    reason: \\"daily limit (%s), spent %d of %d\\"\\n"
        "    tiers: [code, review, reasoning, plan, fast, bulk, plan-paid]\\n"
        % (model, MARK, used, cap, today, used, cap))
    # Update in place, not append beside: a second `<model>:` key under `deny:` does not add a second
    # rule, it silently shadows the first - measured, this is how `gemini-3.5-flash` reached six copies
    # in one day (rig-repo-31). `drop_block` already finds and removes every existing auto-daily-limit
    # copy of this exact model; doing that first makes a repeated call idempotent instead of additive,
    # and self-heals any copies that accumulated before this fix existed.
    policy_text, _ = drop_block(policy_text, model)
    return policy_text.replace("deny:\\n", "deny:\\n" + entry, 1)''',
    '''def ensure_block_deny(policy_text):
    """Turn a fresh install's flow-style `deny: {}` into the block-style `deny:` `add_block` splices after.

    `deny: {}` (or `deny: null` / `deny: ~`) is the same empty mapping as a bare `deny:` to every reader
    in this rig - they all do `.get("deny") or {}`. But `add_block`'s own `.replace("deny:\\n", ...)` only
    matches the block form, and a fresh install (free-llm-core's own example policy) ships flow-style, so
    the first park after a reset silently no-op'd. Same idiom `provider_budgets` already uses just above,
    for `paused:`.
    """
    for empty in ("\\ndeny: {}\\n", "\\ndeny: null\\n", "\\ndeny: ~\\n"):
        if empty in policy_text:
            return policy_text.replace(empty, "\\ndeny:\\n", 1)
    return policy_text


def add_block(policy_text, model, used, cap, today):
    model = catalogue_id_for(model)
    entry = (
        "  %s:\\n"
        "    %s\\n"
        "    # Spent %d of %d in a day — after that the provider returns 429, and every step pays with an\\n"
        "    # error before the chain moves on. It clears itself the next day.\\n"
        # A quoted scalar, not a comment: `reason: # auto: …` parses to null, and every reader then
        # printed "forbidden by the policy" instead of the evidence.
        "    reason: \\"daily limit (%s), spent %d of %d\\"\\n"
        "    tiers: [code, review, reasoning, plan, fast, bulk, plan-paid]\\n"
        % (model, MARK, used, cap, today, used, cap))
    # Update in place, not append beside: a second `<model>:` key under `deny:` does not add a second
    # rule, it silently shadows the first - measured, this is how `gemini-3.5-flash` reached six copies
    # in one day (rig-repo-31). `drop_block` already finds and removes every existing auto-daily-limit
    # copy of this exact model; doing that first makes a repeated call idempotent instead of additive,
    # and self-heals any copies that accumulated before this fix existed.
    policy_text, _ = drop_block(policy_text, model)
    policy_text = ensure_block_deny(policy_text)
    if "\\ndeny:\\n" not in policy_text:
        say("  [!!] the policy has no deny section - %s was not parked" % model)
        return policy_text
    return policy_text.replace("deny:\\n", "deny:\\n" + entry, 1)''',
))

# ---------------------------------------------------------------------------------------------
# litellm-unpin
# ---------------------------------------------------------------------------------------------
PATCHES.append((
    os.path.join(BIN, "litellm-unpin"),
    "deny",
    '''def deny_in_policy(model, until, alias):
    """Append the model to the policy's `deny`, so the planner does not bring it back.

    As text, not through yaml.safe_dump: every line in that file carries a comment with its reason, and a
    dump would quietly throw them all away. The comments are what outlives us.
    """
    try:
        text = io.open(POLICY, encoding="utf-8").read()
    except OSError as e:
        print("  the policy could not be read: %s" % str(e)[:80])
        return False
    bare = str(model).split("/", 1)[-1] if "/" in str(model) else str(model)
    if bare in text:
        print("  %s is already mentioned in the policy" % bare)
        return False
    anchor = NL + "deny:" + NL
    if anchor not in text:
        print("  the policy has no deny section — leaving it alone")
        return False''',
    '''def ensure_block_deny(text):
    """Turn a fresh install's flow-style `deny: {}` into the block-style `deny:` this file splices after.

    `deny: {}` (or `deny: null` / `deny: ~`) is the same empty mapping as a bare `deny:` to every reader
    in this rig - they all do `.get("deny") or {}`. But the anchor below only exists in the block form,
    and a fresh install (free-llm-core's own example policy) ships flow-style - normalise it first so the
    check that follows is a real "no deny section" refusal, not one caused by formatting alone.
    """
    for empty in (NL + "deny: {}" + NL, NL + "deny: null" + NL, NL + "deny: ~" + NL):
        if empty in text:
            return text.replace(empty, NL + "deny:" + NL, 1)
    return text


def deny_in_policy(model, until, alias):
    """Append the model to the policy's `deny`, so the planner does not bring it back.

    As text, not through yaml.safe_dump: every line in that file carries a comment with its reason, and a
    dump would quietly throw them all away. The comments are what outlives us.
    """
    try:
        original = io.open(POLICY, encoding="utf-8").read()
    except OSError as e:
        print("  the policy could not be read: %s" % str(e)[:80])
        return False
    bare = str(model).split("/", 1)[-1] if "/" in str(model) else str(model)
    if bare in original:
        print("  %s is already mentioned in the policy" % bare)
        return False
    text = ensure_block_deny(original)
    anchor = NL + "deny:" + NL
    if anchor not in text:
        print("  the policy has no deny section — leaving it alone")
        return False''',
))


def apply(path, slug, old, new):
    text = io.open(path, encoding="utf-8").read()
    if "ensure_block_deny" in text:
        print("  %s already has ensure_block_deny - leaving it alone" % path)
        return
    assert old in text, "%s: the expected deny-write code is not there" % path
    text = text.replace(old, new, 1)
    ast.parse(text)
    mode = os.stat(path).st_mode
    shutil.copy2(path, path + ".bak-%s" % slug)
    io.open(path, "w", encoding="utf-8", newline="\n").write(text)
    os.chmod(path, mode)
    print("  %s: deny: {} now normalises to block style before the splice" % path)


for path, slug, old, new in PATCHES:
    apply(path, slug, old, new)
