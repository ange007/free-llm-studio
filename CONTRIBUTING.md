# Contributing

This is a working rig published as-is, not a product with a roadmap. Contributions are welcome; these
are the conventions it runs on.

## What makes a good change here

**Measure, then write.** Every rule in these documents exists because something broke and the cost was
counted. A change that says "this is better" without a number is hard to accept, because the rule it
replaces has one. "The suite went 337 → 430 green" is an argument; "cleaner" is not.

**Say what it cost.** The most useful paragraphs in `log.md` are the ones admitting a wrong diagnosis —
rolling back an upgrade that was never the problem, a test that turned red while protecting nothing. If
your change came out of a failure, the failure is the valuable half.

**One boundary per change.** The task you took is the deliverable. Something else looks wrong nearby?
That is a separate issue, not a drive-by edit — a fix bundled with unrelated changes gets reverted whole,
useful part included. That has already happened here.

## Branches

Work on `future`, or on a branch cut from `origin/future` and merged back into it (fast-forward or squash). Never
commit to or check out `installed` (the pointer to what is deployed, moved only by `rig/rig-ship`) and never push
`main` (the release line, moved only by `rig/release-main`). The server refuses anything else; README.md "Branches"
has each refusal and its fix.

## Language

Documentation, code, commits and error messages are English. The two entry points (`README`,
`SETUP-NEW-RIG`) also exist in Ukrainian as `*.uk.md`; when they disagree, the English file is the one to
trust. `log.md` keeps its existing entries in the language they were written in — it is a dated journal,
and rewriting old records is not editing, it is destroying evidence.

## Before opening a pull request

```bash
oh-skills-lint          # skills: always-on ones, trigger counts, vendor pickups
oh-verify-infra         # containers, backends, keys, working directories
llm-verify              # every model tier answers — zero FAIL
```

If you touched anything that generates a document (`shared-map-gen`, `model-audit-report`), change the
generator, not its output. Generated files are in `.gitignore` for that reason.

## What not to send

- **Secrets**, including in examples. `keys.md` and the bridge state file are ignored; do not work around
  that.
- **Your addresses.** Real hosts belong in `/etc/rig.conf`, not in documents. `rig/make-public.sh`
  replaces them with placeholders when building the public copy — do not undo that by hand.
- **Reformatting passes.** A diff of a hundred files with equal insertions and deletions is a line-ending
  rewrite, and it hides real work inside itself. It has happened here at 234 files.
