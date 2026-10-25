---
id: free-llm-self-repair-02-a-verdict-a-machine-can-read
project: free-llm-studio
source: owner-request
severity: major
depends_on: []
evidence:
  - "**Not one of this rig's verification tools returns a verdict.** `devtools-stacks/litellm/llm-verify`
    loops over thirteen aliases, wraps each call in `try/except Exception as e: served, note = \"FAIL\",
    str(e)[:70]`, prints the row and ends. Its only `SystemExit` in the whole file is the missing-key guard
    at line 26. There is no summary, no count, and **no exit code** - `llm-verify` exits 0 with every lane
    red. On LXC 109, `grep -c exit /usr/local/bin/oh-verify-infra` -> `0` and `grep -c exit
    /usr/local/bin/canvas-verify` -> `0`; both contain the string `exit` zero times and end on an
    `echo`/`print`. `oh-verify-infra` marks results with `ok(){ printf '  [ok] %s\\n' }` /
    `bad(){ printf '  [!!] %s\\n' }`; `canvas-verify` ends on `print(\"discrepancies: %d of %d\")`."
  - "`note_test_result` (bridge.py:7699) - the only path by which a room's own run reaches the bridge -
    requires an observation carrying `\"exit_code\"` and a line matching
    `(?i)(tests?:\\s*\\d|ok\\s*\\(\\s*\\d|\\d+\\s*(passed|failed|assertions))`. Its own comment records why
    the regex is that strict: without it, `tests: command not found` was recorded as a green run.
    `llm-verify`'s output matches none of these shapes, so a room could run every verifier this rig owns -
    green or red - and the bridge would record nothing at all."
  - "`gate_run` (bridge.py:7624) is the only thing that ever sets `test_green`, and it does so through
    `sk_call(\"run_tests\", {\"app\": ...})` -> `sk-run` on the app host. `sk-run`'s `is_project_app()`
    requires both `$PROJECTS/<app>` and `$STACKS/<app>`; on 192.168.1.247,
    `/opt/data/cloud/mega/Domains/free-llm` exists but `ls /opt/stacks` returns `dnsmasq kontrl lampac
    pie-js-demo proxmox-mcp-http rclone serverkit traefik vicus` - no `free-llm`. Even past that check,
    `tool_of()` finds no `.rig/toolchain`, no `package.json` and no `composer.json` in `free-llm` (verified:
    neither file exists at the repository root), and denies: \"declares no toolchain\". `gate_run` for
    free-llm can only ever return `None`."
  - "`merge_allowed` (bridge.py:7753) then falls through `test_green is None` to
    `diff_is_docs_only(row_projects(row), row.get(\"branch\"))`, which runs git in the project directory -
    which for free-llm is `/workspace/free-llm`, not a repository (see `-01`). So the gate is permanently
    shut for free-llm and shut for the wrong reason: it carries no information about the work, only about
    the absence of a repository."
  - "`rig-model-24-plan-paid-answered-500`, closed tonight, ends with this in 'what is still owed':
    \"nothing **tests** that `add_block()` and `current_blocks()` agree. They disagreed silently for days and
    the tool reported success the whole time. A round-trip assertion ... belongs in whatever passes for this
    rig's test surface.\" That gap is the subject of this proposal; it is owed whether or not a room ever
    touches free-llm."
  - "A declaration hook already exists and is unused here: `sk-run`'s `tool_of()` reads a one-line
    `.rig/toolchain` from the repository before falling back to file sniffing - \"a one-line `.rig/toolchain`
    keeps the choice in the repository, where the code that needs it lives\". free-llm has no `.rig/`
    directory."
acceptance: "a single command, runnable inside a throwaway sandbox with no live-host credential, that runs
  the checks appropriate to a named scope, **exits non-zero if any of them failed**, and prints a final line
  in the shape `gate_run`/`note_test_result` already parse; plus, for the class of task in scope, a
  mechanically-checked red-before-green: the same command at the base commit fails and at the room's head
  passes, in the same container, with both runs recorded. A green that was never red is not accepted as a
  proof."
generated_by: owner-request
proposed_on: 2026-09-12
owner_decision: "2026-09-28: deferred with self-repair-00"
priority: P2
estimate_h: 4
triage: "narrowed: each verifier (canvas-verify, llm-verify, oh-verify-infra) exits non-zero when any row fails; canvas-verify has 0 `exit` (2026-10-13)"
---

# This rig has no way to say "it passed", to a person or to a machine

The request behind this is "a room fixes a free-llm task and tests the fix". Every part of that sentence
has an existing mechanism except the last one, and the last one does not partially exist - it does not
exist at all.

`vicus` and `kontrl` get a verdict because `sk-run` runs a real suite in the app's own container and the
exit code comes back through `sk_call`. `free-llm` has no suite, and - this is the part that surprised the
measurement - it also has no verifier that answers yes or no. `llm-verify`, `oh-verify-infra` and
`canvas-verify` are all *report* tools: they print rows a person reads. Tonight's own task files are full
of their output pasted in and interpreted by hand, which is exactly what they are for and exactly why they
cannot gate anything.

So there are two separate problems, and it is worth keeping them apart:

1. **the tools have no verdict** - fixable, small, and worth doing on its own merits;
2. **there is no path by which a verdict about free-llm reaches the bridge** - `gate_run` goes through
   `sk-run`, and `sk-run` structurally cannot serve free-llm.

## Part A - give the existing tools an answer

Minimal, and deliberately not a rewrite. Each tool keeps its human output exactly as it is; each gains a
strict mode.

* **`llm-verify --strict`**: exit 1 if any alias came back `FAIL`. Eight lines. The information is already
  computed - it is thrown away at the `print`.
* **`oh-verify-infra`**: `bad()` already exists and is the single place a failure is printed. Have it set a
  flag; exit non-zero at the end. Roughly five lines, and it makes the script honest about what it already
  knows.
* **`canvas-verify`**: it already ends on `discrepancies: %d of %d`. Exit non-zero when the first number is
  not zero.

None of these changes what a person sees. All three are independently useful: a timer that runs
`oh-verify-infra` today cannot notice that it failed.

## Part B - `rig-verify`, a wrapper that produces a line the bridge already understands

A new script (proposed home: `devtools-stacks/host-scripts/rig-verify`), whose whole job is to run a named
set of checks and end with a verdict. The shape of the final line is not a new convention - it is
deliberately the *application* convention, because `gate_run`'s `has_summary` accepts `Tests:` / `OK (` /
`assertions`, and `note_test_result`'s regex accepts `tests?:\s*\d` and `\d+\s*(passed|failed)`:

```
$ rig-verify --scope=bootstrap
  [ok]  bootstrap.sh --check: buildx 0.37.1 >= 0.17.0
  [ok]  oh-provision --apply: 4 of 4 Dockerfile stacks Built
  [!!]  serverkit-mcp: container did not reach Started
Tests: 2 passed, 1 failed (3 checks, scope=bootstrap)
$ echo $?
1
```

Reusing the application shape is a choice with a cost - an infra result and a PHPUnit result look alike in
a log line - and the reason to pay it is that no parser in `bridge.py` has to change. `run_scope`
(bridge.py:7400) already distinguishes full from narrow runs by the command, so a `--scope=` argument lands
in the place the bridge already looks.

Scopes, defined by what a throwaway container can honestly prove:

| scope | what it runs | can it run without a live key? |
|---|---|---|
| `bootstrap` | `bootstrap.sh --apply` on a fresh container, then `docker compose build` per Dockerfile stack | yes |
| `provision` | `oh-provision --apply`, stack-by-stack reachability | yes |
| `syntax` | `ast.parse` every `*.py`, `bash -n` every `*.sh`, YAML parse every compose file | yes |
| `policy` | `model-plan`/`model-daily-cap` round-trips against a **fixture** policy file, not the live one | yes |
| `gateway` | `llm-verify --strict` against a LiteLLM | **no** - see below |

The `policy` scope is where `rig-model-24`'s owed round-trip assertion belongs: write a block with
`add_block()`, read it back with `current_blocks()`, lift it with `drop_block()`, assert the three agree.
That test would have caught, in one second, a disagreement that ran silently for four days. It needs no
key and no live gateway - only a policy file to operate on, which can be a fixture committed to the repo.

## Part C - the secrets problem, stated rather than dodged

`llm-verify` opens `/etc/litellm/.env` and reads `LITELLM_MASTER_KEY`, with its own docstring explaining
why it no longer carries a literal: "this tool is copied to the mirror". `room_keys.py` records the
standing boundary in the same words - the master key stays on the gateway - and `keys.md` records that
these keys were in this tree in clear text until 2026-09-09 and are therefore in MEGA's version history,
with a rotation still owed.

So the `gateway` scope cannot run in a sandbox, and must not be made to. Three options, in order of
preference:

1. **Don't.** Keep gateway-class tasks out of room scope entirely (`-00` already proposes this for the
   first version). `rig-model-24` is a person's task.
2. **Stand up a LiteLLM inside the sandbox** with its own throwaway master key and a fixture config, and
   verify the *shape* of a change (does the policy still plan, does the lane still resolve) rather than the
   *behaviour* against real providers. This proves less than it looks like it proves and should be labelled
   as such in the output.
3. **A human runs `llm-verify` on 104 after the merge.** Which is what happens today, and is fine - it is
   just not something the room can claim.

There is no fourth option in which the sandbox holds a real provider key. A throwaway container is, by
construction, a machine nobody audits.

## Part D - the part that actually substitutes for a test: red before green

For infrastructure there is no unit test, but there is something almost as good and this rig already
practises it by hand. Every task closed tonight did it:

* `rig-host-01` ran `docker compose build --no-cache` on LXC 121 **before** any fix existed and quoted the
  failure verbatim (`compose build requires buildx 0.17.0 or later`), then ran it again after;
* `rig-model-24` recorded `plan-paid FAIL 5.2s HTTP Error 500` as a baseline an hour before the change and
  the full thirteen-lane green after it, and separately reproduced the underlying failure straight at
  ollama with LiteLLM removed from the path.

Mechanised, that is: in the room's own container, run `rig-verify --scope=<s>` at `origin/main` and at the
room's head. The pair is the proof.

```
base  <sha>  Tests: 2 passed, 1 failed  -> exit 1
head  <sha>  Tests: 3 passed, 0 failed  -> exit 0
```

Anything else is refused, and each refusal means something specific:

* base **passes** -> the room never reproduced the reported failure, so it has not demonstrated that it
  fixed the thing the task is about. This is the single most valuable check in the whole design, because it
  is exactly the failure mode `rig-canvas-19` caught by hand: a room that "reported success by running the
  wrong test suites (PHP suites that never execute the code path it broke)".
* head **fails** -> obvious.
* the two runs used different scopes, or different containers -> not comparable.

This is checkable mechanically, it needs no oracle, and it is strictly stronger than an exit code alone.

## Part E - who does the measuring

`note_test_result`'s own comment is the doctrine and it should not be weakened: "A run made by the agent
stays a note ... The evidence for the gate is measured by `gate_run`." A free-llm room's own `rig-verify`
output is a note. The proof has to be a run the bridge started.

`gate_run` cannot do that through `sk-run`, for the structural reason in the evidence above. What is
proposed instead mirrors `sk-run`'s shape rather than extending it: a small forced-command entry point on
the **sandbox** (`rig-run`), reached over the room's own key, with a fixed verb list (`verify <scope>`,
`bundle`, `diff`), no metacharacters, no shell - `sk-run`'s first thirty lines are the template. The bridge
calls it, gets an exit code and a summary line, and records `test_by: "місток"` exactly as it does today.

The alternative - teaching `sk-run` about free-llm - is the wrong shape twice over: `sk-run` runs on the
live app host, against `/opt/data/cloud/mega/Domains`, which is the MEGA tree this whole design exists to
keep a room out of.

## Why this is worth doing even if self-repair is rejected

Part A and the `policy` scope of Part B close a gap that is already open and already cost this rig
something measurable: `model-daily-cap` reported success for four days while returning `{}`, and nothing in
the rig could have noticed. That is `rig-model-24`'s own closing note, filed before any of this was
proposed.

> A draft, not a task. Written 2026-09-12 at the owner's direct request. The exit-code claims were measured
> directly (`grep -c exit` on the live scripts, and reading `llm-verify` end to end), not inferred. Nothing
> on this rig reads `docs/TASKS/proposed/`.

## Triage note (2026-10-13)

Narrowed scope (triage 2026-10-13): each verifier exits non-zero when any row fails. Repo `host-scripts/canvas-verify` has 0 `exit`; `llm-verify` and `oh-verify-infra` have 1 each; the live copies of `oh-verify-infra` and `canvas-verify` have 0. The gate-for-infra acceptance (no docs-only escape, two taps, ...) lives in the umbrella free-llm-self-repair-00.
