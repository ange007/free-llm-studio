---
id: rig-host-2026-09-15-a-deploy-that-installs-the-same-file-reports-success
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "Measured on the gateway 2026-09-15. `/usr/local/bin/model-guard` and
    `/usr/local/bin/model-guard.bak-fit-usable` were **byte-identical** (`md5
    554c34b87d82deb4d3c22e503f768cd2`, both 47678 bytes, both stamped 20:05) and **neither contained
    `fit_usable`** - the function the deploy existed to install. Same shape on
    `/usr/local/bin/provider-audit` and `.bak-paid-boolean` (11907 bytes each, neither containing the
    fixed `items() if on`). A backup that equals the file it backs up is the signature: the replacement
    was the same content as the original."
  - "Cause, traced rather than guessed. The fixes lived only on `worktree-agent-a83f8d14a7bcfad72`, which
    was **not merged into `main`** - confirmed by `git branch --no-merged main` on 2026-09-15, five hours
    after the deploy was reported done. The staging step took the file from `main`, which did not carry
    the change. So the `.new` file, the installed file and the backup were all the same pre-fix content."
  - "**The verification that was performed could not have caught it.** The discipline this repo follows is
    to confirm the live file's md5 matches the pre-change committed version before installing, so that a
    deploy never overwrites somebody else's edit. That check passed - and it passed *because* the
    replacement was also the pre-change version. Every guard in the patch discipline (`ast.parse` first,
    `chmod` before `os.replace`, a `.bak` beside the file) is about installing the file **safely**. None of
    them asks whether the file being installed is the **right** one."
  - "The cost was five hours of false confidence and one wrong statement to the owner: the session reported
    `fit_usable()` deployed and live, then reasoned about a later `model-guard --force` sweep as though the
    fix were in it. The sweep's output was consistent either way, so nothing contradicted the claim. The
    error surfaced only when an unrelated repo cleanup asked why a branch was still unmerged."
  - "This is not confined to one deploy. Every `.scratch/deploy-*.py` this session wrote follows the same
    template, and the template has no content assertion in it."
acceptance: "A deploy refuses, loudly and with a non-zero exit, when the content it is about to install is
  byte-identical to what is already installed - because an intended change that produces no difference
  means the wrong source was staged, not that the work is done. It also refuses when the staged content
  does not contain a caller-named marker for the change being deployed (the new function's name, the fixed
  expression), so that staging from the wrong ref fails at the point of staging rather than five hours
  later. Both checks belong in the shared pattern, not in one script: whatever the next deploy helper is
  copied from should carry them. Proven by staging a deliberately wrong (unchanged) file and showing the
  deploy refuses it, and by a correct deploy still succeeding and reporting the byte-size change."
generated_by: measurement
proposed_on: 2026-09-15
priority: P1
estimate_h: 3
triage: "rig-ship (12667434 (archive: «rig-ship: one command to ship a commit to the live rig (plan, md5…»)) stages from the commit and md5-checks, but an identical file is only skipped as already live; the refusal plus marker check exists only in one-off rig/.deploy-refuses-a-no-op.py, with no shared helper or test (2026-10-18)"
status: obsolete
resolved_on: 2026-10-26
---

# The backup and the file it backed up were the same bytes

The patch discipline on this rig is careful in every direction but one. It parses before it writes, it
preserves the mode, it replaces atomically, it leaves the previous copy beside the new one, and it checks
that the live file still matches what the repository last committed so that nobody's edit is silently
destroyed. All of that is about installing a file *safely*.

None of it asks whether the file is the *right* file. On 2026-09-15 two gateway tools were deployed from
a branch that had never been merged, so the staging step read the unchanged version out of `main` and
installed it over itself. Every check passed. The script printed `deployed`. The live md5 matched the
expected pre-change commit, which is exactly what the discipline says it should match - and the fix was
not there, and stayed not there for five hours while the session reasoned on top of the claim that it was.

The tell was sitting on disk the whole time: a `.bak` file identical to the file it was the backup of.
Nothing looks at that, because nothing expects a replacement to be a no-op. It should - a deploy that
changes nothing is not a successful deploy, it is a deploy of the wrong thing.

## Obsolete (audit 2026-10-26)

Premise gone: the task asked hand-written deploy helpers to refuse a byte-identical install and a missing marker. Every install now goes through rig/rig-ship (rule "Everything installs through rig scripts", OPERATOR.md:30), which stages from the commit, requires live md5 == the file at the base (refusing live drift, exit 3), writes, reads the md5 back and exits non-zero on mismatch, and prints a per-file plan (`--plan-only`, 1607cd8c) where an identical file is shown as "already live (nothing to do)" instead of a silent success. The wrong-ref staging failure (staging from the wrong ref) cannot occur: rig-ship takes the commit sha. A caller-named marker check is not built and is not needed while the source is a commit.
