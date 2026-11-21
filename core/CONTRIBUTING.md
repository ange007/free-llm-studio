# Contributing

This is a working gateway published as-is, not a product with a roadmap. Contributions are welcome; these
are the conventions it runs on.

## What makes a good change here

**Measure, then write.** Every rule in these documents exists because something broke and the cost was
counted. A change that says "this is better" without a number is hard to accept, because the rule it
replaces has one. "489 calls and 21.5M tokens with nothing to show" is an argument; "cleaner" is not.

**Say what it cost.** If your change came out of a failure, the failure is the valuable half — including a
wrong diagnosis. Rolling back a version that was never the problem is worth a paragraph, because the next
person will reach for the same rollback.

**One boundary per change.** The thing you set out to fix is the deliverable. Something else looks wrong
nearby? That is a separate issue, not a drive-by edit — a fix bundled with unrelated changes gets reverted
whole, useful part included.

**A model failing is data, not an error.** A tool here exits non-zero when it could not read what it needed,
never because a provider said no. See [docs/contract.md](docs/contract.md) §4 before changing an exit code.

## Branches

Work on a branch cut from `origin/future` and merge it back into `future` (fast-forward or squash). `main` is the
release line: it moves only to a tested commit already on `future`, never by a rewind. README.md "Branches" has the
server's refusals and their fixes.

## Layout

`litellm/` and `lib/` look similar and are installed differently, which matters if you are adding code
rather than editing prose:

* **`litellm/`** is what `install.sh` puts on `$PATH` — one file per tool, `install -m 755 -t
  "$PREFIX/bin"`. A new tool goes here only if a person or a timer is meant to run it directly.
* **`lib/`** is shared code with no command line of its own, installed read-only to
  `$PREFIX/lib/free-llm` and imported by tools in `litellm/` via
  `sys.path.insert(0, os.environ.get("FREE_LLM_LIB", "/usr/local/lib/free-llm"))`. It imports the standard
  library and other `lib/` modules only (`tests/layering-rule5.py`). A helper that needs `provider_map` or
  `gateway_store` is a module of `litellm/` instead, installed to `/etc/litellm`: `prune_guard.py` is the pattern
  to follow, one question two tools needed the same answer to (`model-prune` and `model-watch`'s `prune_dead`),
  written once so the two could not quietly disagree again.

Everything else: `docs/` is reference material read by a person, `policy/providers.example.yaml` is the
policy to start from, `quickstart/` is the Docker path, `systemd/` is the units `install.sh` copies into
place, `tests/` is what `checks.yml` runs, `measurements/` is a snapshot to read, not to install.

## Language

Documentation, code, commits and error messages are English. `SETUP-CORE.md` and `SETUP-PC.md` also carry a
Ukrainian half; when the two disagree, the English one is the one to trust.

## Before opening a pull request

```bash
bash -n install.sh                    # and any shell script you touched
python3 -m compileall -q litellm lib  # compile only; these tools talk to a live gateway
python3 tests/guard-state-machine.py  # the one test that runs rather than compiles - no gateway needed
llm-verify                            # on a host that has one: every lane answers, zero FAIL
```

If you touched a tool that writes one of the files in `docs/contract.md`, say in the pull request whether
the schema changed. Adding a field needs no version bump; changing what a field *means* does, and the
contract has to say what moved.

## What not to send

- **Secrets**, including in examples. `.env`, key files and the runtime state files are in `.gitignore`;
  do not work around that. This repository was carved out of a tree where a private key sat unnoticed for
  five weeks — a history cannot be un-leaked.
- **Your addresses.** Hosts, container ids and internal names belong in configuration, not in documents.
  Every example here uses `<gateway>` and an environment variable with a default.
- **A notifier.** Sending a message is the consumer's job (`FREE_LLM_NOTIFY`). A pull request that teaches
  a tool to talk to one particular messenger will be declined however good the messenger is.
- **Reformatting passes.** A diff of a hundred files with equal insertions and deletions is a line-ending
  rewrite, and it hides real work inside itself.
