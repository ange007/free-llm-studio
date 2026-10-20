# -*- coding: utf-8 -*-
"""rig-model-2026-09-15: agent_unfit's ling-3.0-flash-sante entry is widened to the family it rotates in.

Measured within the same hour, twice, in two separate task investigations
(rig-model-2026-09-15-the-only-lane-standing-was-never-in-agent-unfit and this task's own filing,
rig-model-2026-09-15-the-fleet-is-not-spent-while-one-weak-lane-still-answers): `config.yaml` still names
`openrouter/inclusionai/ling-3.0-flash-sante:free` as `plan`'s head, but OpenRouter's own response reports a
different id actually served - `ling-3.0-flash-vl:free` in the second investigation's verification run,
`ling-3.0-flash-fin:free` seen serving `code` in rig-model-02's 2026-09-13 close notes. The provider is
substituting a sibling from the same free-tier family for a retired id, not routing by load, and it did it
again inside the hour after `ling-3.0-flash-sante` was first denied - which is exactly how the safety net
(`recommended_unfit`, `model-guard`'s `lane_is_unfit()`) went dark again minutes after it fired correctly.

The fix is not a new matching rule: `agent_unfit` is already matched by substring everywhere it is read
(`rig/.agent-unfit.py`'s own docstring - "substrings of model ids"; `model-guard.unfit()`/`lane_is_unfit()`;
`rig/.plan-respects-unfit.py`'s `unfit_note()`). `ling-3.0-flash-sante` is a substring of only one served id;
`ling-3.0-flash` (the shared root, dropping the variant suffix OpenRouter appends) is a substring of all
three measured siblings - `-sante`, `-vl`, `-fin` - and of any future rotation in the same family, without
touching any other entry in the list (`ministral-8b`, `codestral`, `nemotron-3-nano-omni` keep their own
exact-id keys; this is a targeted, evidenced widening of one entry, not a blanket heuristic).

Renames the key in place (keeps the room's original evidence, adds the rotation evidence and the reasoning
for matching by family). Idempotent: does nothing once the `ling-3.0-flash` key is present. Validates the
merged YAML before writing anything, same discipline as `.deny-agent-unfit-ling-sante.py` (that script's
first hand-run validated only after the write and briefly broke the live file on a stray colon).
"""
import io
import shutil

POLICY = "/etc/litellm/providers.yaml"
OLD_KEY = "ling-3.0-flash-sante"
NEW_KEY = "ling-3.0-flash"
REASON = (
    "answers a probe fine and cannot carry an agent loop - room a82e6190 "
    "(pie-js-16-one-class-with-270-members) burned its full 300-iteration budget on "
    "ling-3.0-flash-sante:free - 51 file_editor calls, 25 with a completely empty action "
    "(immediate malformed failure), zero successful edits, git diff empty after (2026-09-15, "
    "rig-model-2026-09-15-the-only-lane-standing-was-never-in-agent-unfit). Matched by family, not "
    "exact id: OpenRouter rotated the same lane's head to the unmeasured sibling ling-3.0-flash-vl:free "
    "within the hour, and ling-3.0-flash-fin:free was separately seen serving `code` on 2026-09-13 "
    "(rig-model-02) - three ids behind one lane inside a week (2026-09-15, "
    "rig-model-2026-09-15-the-fleet-is-not-spent-while-one-weak-lane-still-answers)")

text = io.open(POLICY, encoding="utf-8").read()
if NEW_KEY + ":" in text:
    print("  already matched by family")
else:
    import yaml
    LINE = "  %s\n" % yaml.safe_dump({NEW_KEY: REASON}, default_flow_style=False,
                                      allow_unicode=True).strip().replace("\n", "\n  ")
    before = yaml.safe_load(text)
    assert OLD_KEY in (before.get("agent_unfit") or {}), \
        "ling-3.0-flash-sante is not in agent_unfit - nothing to widen"

    # Remove the old entry's block (its key line and every deeper-indented continuation line), then
    # splice the new one in at the same position.
    lines = text.splitlines(True)
    out, skipping = [], False
    for line in lines:
        if line.startswith("  %s:" % OLD_KEY):
            skipping = True
            out.append(LINE)
            continue
        if skipping:
            if line.startswith("    ") or (line.strip() == "" and False):
                continue                                            # a continuation line of the old entry
            skipping = False
        out.append(line)
    new_text = "".join(out)

    parsed = yaml.safe_load(new_text)                                # validated before anything is written
    after_keys = set(parsed.get("agent_unfit") or {})
    before_keys = set(before.get("agent_unfit") or {})
    assert after_keys == (before_keys - {OLD_KEY}) | {NEW_KEY}, \
        "agent_unfit changed by more than the one rename: %s -> %s" % (sorted(before_keys), sorted(after_keys))
    assert parsed["agent_unfit"][NEW_KEY] == REASON

    import os
    mode = os.stat(POLICY).st_mode
    shutil.copy2(POLICY, POLICY + ".bak-ling-family")
    tmp = POLICY + ".tmp-ling-family"
    io.open(tmp, "w", encoding="utf-8", newline="\n").write(new_text)
    os.chmod(tmp, mode)
    os.replace(tmp, POLICY)

    after = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
    assert after == parsed
    print("  agent_unfit now: %s" % sorted(after.get("agent_unfit") or {}))
