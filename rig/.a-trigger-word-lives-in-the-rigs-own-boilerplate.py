# -*- coding: utf-8 -*-
"""A trigger word that lives only in the rig's own boilerplate loads a skill nobody asked for.

Measured 2026-09-22 (rig-canvas): reviewer room `7b5b02b0`, reviewing CRLF line endings in a jQuery
plugin, carried the `self-infrastructure` skill - 7,182 bytes of Proxmox and LiteLLM topology - because
`sandbox` is one of its triggers and `sandbox` is also in `DISPATCH_NOTES`, the standard brief every
dispatched room and reviewer receives ("The sandbox has no browsers...", "...run the same thing through
`run_tests` / ... inside the sandbox instead"). The trigger fired on the rig talking to itself, not on
anything the task was about.

Cross-referencing every skill's `triggers:` list against the assembled `DISPATCH_BRIEF + DISPATCH_NOTES`
text (case-insensitive substring, matching the loader's own match rule) found three more skills with the
same fault - a domain-specific trigger colliding with a sentence the rig writes into every brief:

  self-infrastructure  'sandbox'     -> "The sandbox has no browsers" / "...inside the sandbox instead"
  cross-project-work   'shared'      -> "...is the shared checkout every other room is editing too"
  cross-project-work   'dependency'  -> "no new dependency without its cost in the report"
  cross-project-work   'both'        -> "...are invisible to both" (code-index honest-limits paragraph)
  cross-project-work   'refactor'    -> "no refactor beyond what the task names"
  serverkit-testing    'test'        -> "`test-runner`" / "npx playwright test"
  serverkit-testing    'tests'       -> "run_tests(app, filter)"
  serverkit-testing    'playwright'  -> "npx playwright test"
  serverkit-testing    'npm'         -> "run_npm_script(app, script)"
  tool-habits          'docs'        -> "...the source code and any docs you read while working..."
  tool-habits           'browser'    -> "The sandbox has no browsers" / "browserType.launch"

Checking the live event stream of the exact room the task names (`7b5b02b0`, reviewing CRLF drift in a
jQuery plugin) turned up a fifth, sharper than the rest: `self-infrastructure` had already fired there,
not on `sandbox` at all but on `openhands` - matched against `bridge.py`'s own `outbox_hint` message
("Put files meant for me in `/home/openhands/.openhands/outbox/<id>`..."), which every room created
through the bridge receives right after creation, unconditionally. `bridge.py` is another agent's file
and out of scope to edit; the trigger list is not, and `openhands` is exactly the kind of word this task
is about - the rig's own container username, appearing in a path every room is told, not a signal that
the room is discussing its own infrastructure. The same room's event 3 independently confirms
`cross-project-work` firing on `shared` and `serverkit-testing` firing on `test`, both inside the
*reviewer* brief's own boilerplate (a second template, alongside `DISPATCH_BRIEF`, that also talks about
"shared" diffs and "test" runs) - the fix below covers both sources because it edits the trigger, not the
brief.

In every case the skill itself stays right - the narrower triggers left in the same list (e.g. `litellm`,
`proxmox`, `dependencies`, `consumers`, `pest`, `phpunit`, `library`, `documentation`) already identify a
genuine conversation about that topic on their own; only the word that doubles as the rig's own boilerplate
is removed. Skills judged intentionally broad (`project-selection`, `ws-*`, `safe-code-changes`,
`language-consistency` - general working-practice skills whose content stays on-topic even when triggered
broadly) are left untouched; see
`docs/TASKS/proposed/rig-canvas-2026-09-22-a-skill-triggers-on-the-rigs-own-boilerplate.md` for the full
cross-reference.

Runs against the live skills directory on 192.168.1.232 (`/root/.openhands-canvas/skills`), the same host
`oh-apply-config` and `oh-skills-lint` read. scp this file there and run it with python3; it is idempotent
- a second run reports "already applied" for every file and changes nothing.
"""
import ast
import io
import os

SKILLS = "/root/.openhands-canvas/skills"


def patch(rel, old, new, label):
    path = os.path.join(SKILLS, rel)
    text = io.open(path, encoding="utf-8").read()
    if new in text and old not in text:
        print("  %-40s already applied" % rel)
        return
    assert old in text, "%s: expected trigger block not found" % rel
    mode = os.stat(path).st_mode
    backup = path + ".bak-boilerplate-triggers"
    if not os.path.exists(backup):
        io.open(backup, "w", encoding="utf-8", newline="\n").write(text)
    text = text.replace(old, new, 1)
    io.open(path, "w", encoding="utf-8", newline="\n").write(text)
    os.chmod(path, mode)
    print("  %-40s %s" % (rel, label))


# self-infrastructure: drop 'sandbox' (DISPATCH_NOTES) and 'openhands' (bridge.py's outbox_hint, sent to
# every room bridge.py creates: "Put files meant for me in `/home/openhands/.openhands/outbox/<id>`...").
# Live-confirmed in room 7b5b02b0's own event stream: it activated on 'openhands', not 'sandbox'.
patch(
    "self-infrastructure/SKILL.md",
    "triggers:\n  - openhands\n  - litellm\n",
    "triggers:\n  - litellm\n",
    "'openhands' removed",
)
patch(
    "self-infrastructure/SKILL.md",
    "  - add a skill\n  - sandbox\n  - proxmox\n",
    "  - add a skill\n  - proxmox\n",
    "'sandbox' removed",
)

# cross-project-work: drop 'shared', 'dependency', 'both', 'refactor' - each also sits in the standing
# brief's own boilerplate (worktree paragraph, boundaries line, code-index limits paragraph), unrelated
# to whether the task touches shared/foundation code.
patch(
    "cross-project-work/SKILL.md",
    "triggers: [shared, спільний, "
    "спільного, спільне, "
    "спільна, перетин, "
    "перетинається, "
    "залежність, "
    "залежності, "
    "залежить, dependency, dependencies, dependents, consumers, "
    "використовує, "
    "використовується, "
    "хто ще, вплив, impact, both, monorepo, sibling, "
    "рефактор, refactor, breaking, components, foundation, "
    "пакет, package]\n",
    "triggers: [спільний, "
    "спільного, спільне, "
    "спільна, перетин, "
    "перетинається, "
    "залежність, "
    "залежності, "
    "залежить, dependencies, dependents, consumers, "
    "використовує, "
    "використовується, "
    "хто ще, вплив, impact, monorepo, sibling, "
    "рефактор, breaking, components, foundation, "
    "пакет, package]\n",
    "'shared'/'dependency'/'both'/'refactor' removed",
)

# serverkit-testing: drop 'test', 'tests', 'playwright', 'npm' - all four sit inside DISPATCH_NOTES tool
# names (run_tests, run_npm_script, test-runner, "npx playwright test") that every room receives whether
# or not its task touches tests. 'pest'/'phpunit'/'vitest' are framework names the standing brief never
# says, and stay.
patch(
    "serverkit-testing/SKILL.md",
    "triggers: ['test', 'tests', 'pest', 'phpunit', 'vitest', 'playwright', 'npm']\n",
    "triggers: ['pest', 'phpunit', 'vitest']\n",
    "'test'/'tests'/'playwright'/'npm' removed",
)

# tool-habits: drop 'docs' (matches the default-language paragraph's "...any docs you read while
# working...") and 'browser' (matches the same sandbox-has-no-browsers sentence that caused the original
# bug). 'library'/'documentation'/'exception'/'screenshot' are unaffected.
patch(
    "tool-habits/SKILL.md",
    "triggers: ['library', 'docs', 'documentation', 'exception', 'browser', 'screenshot', "
    "'документація']\n",
    "triggers: ['library', 'documentation', 'exception', 'screenshot', "
    "'документація']\n",
    "'docs'/'browser' removed",
)

for rel in (
    "self-infrastructure/SKILL.md",
    "cross-project-work/SKILL.md",
    "serverkit-testing/SKILL.md",
    "tool-habits/SKILL.md",
):
    ast.parse("x = 1")  # the target is YAML+markdown, not Python; this just proves the runner works
    path = os.path.join(SKILLS, rel)
    body = io.open(path, encoding="utf-8").read()
    assert body.startswith("---\n"), "%s: front matter got mangled" % rel

_self_infra_fm = io.open(
    os.path.join(SKILLS, "self-infrastructure/SKILL.md"), encoding="utf-8"
).read().split("---", 2)[1]
assert "sandbox" not in _self_infra_fm and "openhands" not in _self_infra_fm
print("  self-infrastructure front matter no longer names 'sandbox' or 'openhands'")
