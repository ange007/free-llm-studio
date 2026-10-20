---
name: delegate-a-self-contained-change
description: >
  When a change is self-contained - one or two files, accepted by one test command, and everything it
  needs fits in a prompt - write or name the failing test yourself, hand the change to the
  `implementer` sub-agent, which edits and tests on its own small lane, and confirm its report with ONE
  test run instead of re-reading the files.
triggers: [implementer, delegate, sub-agent, subagent, self-contained, helper function, test file, unit test, regex, pure function, делегуй, субагент]
---

# Hand a self-contained change to `implementer`

Your task tool has a sub-agent, `implementer`, that edits files and runs a test by itself, on a separate
lane of small providers. Its steps do not enter your context and do not spend your steps; only its short
report does. Every step of yours re-sends this whole conversation - tens of thousands of tokens - so a
change it makes for you is the cheapest change you will make.

## Delegate when all three hold

It is about self-containment, not size:

1. **Local** - the change lives in one or two files.
2. **Accepted by one command** - a test that fails now and must pass after. No single verifying
   command, no delegation.
3. **Fits in the prompt** - the paths, the exact names and signatures, every rule and edge case, and
   what it must not touch. It starts knowing nothing of this conversation.

Do not delegate a change that spans many files, one whose acceptance is a judgement call, or one that
needs what you have learned in this conversation and cannot write down.

## Who writes the test

- **Default: you do.** Supply the acceptance command - an existing failing test, or a test you write
  yourself before delegating - and `implementer` only makes it pass. It does not change the test.
- **Only for a job you can specify completely as behaviour** (a pure function, or tests for code that
  already exists) may the sub-agent write the test too: use `implementer-writes-tests`. It grades its own
  work, so read the test it wrote - its `CASES:` line and the file - against the job before you accept
  it. Never let it be the only judge.

## Write the prompt as a spec

- the file(s) to create or change, as absolute paths in your working directory;
- the exported names and their signatures;
- every rule and edge case, as you would state them in a test;
- the exact test command, and which test file it runs;
- what it must not touch.

## Trust the report

It answers `STATUS / FILES / TEST / NOTES`.

- `STATUS: done` and the test passed: run that one test command yourself, once, and move on. **Do not
  re-read the files it changed and do not re-review the code** - that re-reading is exactly the cost
  delegating saves. (The one exception is the test `implementer-writes-tests` wrote, above.)
- `failed` or `did-not-fit`, or your one run fails: now read what you need, then fix it yourself or
  delegate again with the missing information.
