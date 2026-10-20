# -*- coding: utf-8 -*-
"""rig-model-2026-09-15: a model measured to burn a whole room without a single edit joins agent_unfit.

Room a82e6190 (pie-js-16-one-class-with-270-members, a large careful component refactor) was dispatched
three times through the panel's /api/dash/task, twice by hand and once by room-outcome-audit's
replace_stranded(). All three landed on the `plan` LLM profile because canvas-lane-follow correctly follows
guard.json's recommended_lane, and guard.json reported `code`/`review`/`reasoning` all dead (75s timeouts,
a real outage) with `plan` the only lane answering - served by openrouter/inclusionai/ling-3.0-flash-sante:free.

That is a real, live capacity outage upstream, not a bug in profile selection - canvas-lane-follow and
dispatch_task() are both working exactly as designed. But `recommended_unfit` stayed `false` throughout,
because this model was never added to the `agent_unfit` list `lane_is_unfit()` checks - so nothing held
dispatch even though the only lane standing could not carry a loop.

Measured directly from the room's own event history (GET /api/conversations/a82e6190.../events/search):
51 file_editor tool calls total, 25 with a completely empty `action: {}` (a malformed call that ends the
step per bridge.py's own DISPATCH_NOTES - "a whole step paid for and lost"), only 26 read-only `view` calls,
and zero successful str_replace/create/insert. `git status`/`git diff` in the room's worktree were both
completely clean after the full 300-iteration budget was spent. Cross-referenced against LiteLLM_SpendLogs:
279 of 282 calls for this room's key were served by exactly this model. This is the same shape of evidence
`codestral` and `nemotron-3-nano-omni` were already barred for - a model that answers a short probe fine and
cannot sustain a hundred-step agent loop.

Idempotent: does nothing if the entry is already present. Validates the merged YAML before writing anything
(an earlier hand-run of this same edit validated only after the write, and a stray unquoted colon in the
reason text landed briefly-broken YAML on the live file until the .bak- copy restored it - reordered here so
that mistake cannot repeat itself).
"""
import io
import shutil

POLICY = "/etc/litellm/providers.yaml"
KEY = "ling-3.0-flash-sante"
REASON = ("answers a probe fine and cannot carry an agent loop - room a82e6190 "
          "(pie-js-16-one-class-with-270-members) burned its full 300-iteration budget on it - "
          "51 file_editor calls, 25 with a completely empty action (immediate malformed failure), "
          "zero successful edits, git diff empty after (2026-09-15, "
          "rig-model-2026-09-15-the-only-lane-standing-was-never-in-agent-unfit)")

text = io.open(POLICY, encoding="utf-8").read()
if KEY + ":" in text:
    print("  already listed")
else:
    import yaml
    LINE = "  %s\n" % yaml.safe_dump({KEY: REASON}, default_flow_style=False,
                                      allow_unicode=True).strip().replace("\n", "\n  ")
    marker = "\n  nemotron-3-nano-omni: answers with non-text tokens (2026-09-04, 2026-09-07)\n"
    assert marker in text, "anchor line not found - agent_unfit block shape has changed"
    new_text = text.replace(marker, marker + LINE, 1)

    before = yaml.safe_load(text)
    parsed = yaml.safe_load(new_text)                                # validated before anything is written
    assert set(parsed.get("agent_unfit") or {}) == set(before.get("agent_unfit") or {}) | {KEY}
    assert parsed["agent_unfit"][KEY] == REASON

    shutil.copy2(POLICY, POLICY + ".bak-ling-sante-unfit")
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(new_text)

    after = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
    assert after == parsed
    print("  agent_unfit now: %s" % sorted(after.get("agent_unfit") or {}))
