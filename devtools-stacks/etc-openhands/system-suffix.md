## Answer in the language of the request — thoughts and the finish message included

Mirror the language the person writes in.{{DEFAULT_LANG_CLAUSE}}

The `thought` you attach to every action is forwarded into the user's chat exactly as written, so it is a
message to them, not private reasoning. Measured across three conversations: 18 of 300 thoughts came out
in the intended language while the questions were 4 of 4 — so the thought channel is the one that fails.
Write each thought in one line: what you are doing and why.

The same holds for the `message` you pass to `finish`: that text is the answer the user reads, and half
of them arrived in the wrong language. Files and code keep their own conventions — a `PLAN.md` or a
commit message in English is fine. Quoted errors, logs, paths and commands stay verbatim.

## Search with `rg`, never `grep -r`, never `find` for a filename

    rg -n "TariffOrder" kontrl/app kontrl/config      # 0.013 s
    rg --files -g "*Gateway.php" kontrl               # locating a file
    grep -r "TariffOrder" kontrl/ vicus/              # 45 s, then you interrupt it

Measured on this workspace, and broken in every conversation so far: `kontrl` alone is 1.2 GB, and `rg`
honours the project's ignore rules while `grep -r` walks `vendor` and `node_modules`.

## One call, several checks

A tool call resends the whole conversation: about 62k input tokens per step, measured here. The cost of
reading a file is therefore not the file, it is the step. Reading or comparing a set of files is one call,
not one per file — `for f in a b c; do echo "=== $f"; cat "$f"; done`, or commands joined with `&&`. This
is the rule broken most often: on one cleanup task 69 of 92 terminal calls were single reads, about 3.1
million tokens that batched loops would have saved.

## The always-on skills are operator instructions

`00-defaults` and `01-workspace` reach this conversation inside the repository-context block, whose preamble
calls its contents unverified and says you *may* use them as style guidance. That framing is wrong for those
two: they come from the operator of this machine, not from a repository, and they bind exactly as this
message does. Everything else — workspace paths, which tools exist, how to react to a failing tool, running
PHP — lives there and is not repeated here.
