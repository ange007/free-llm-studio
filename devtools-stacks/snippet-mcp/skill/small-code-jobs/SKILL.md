---
name: small-code-jobs
description: >
  When to hand one self-contained piece of code (a pure function, a test file, a regex, a SQL query, a
  small component) to `snippet_write_code`, a cheap model on the `snippet` lane, and why you must run the
  tests on whatever it returns.
triggers: [snippet_write_code, write_code, pure function, helper function, regex, regular expression, unit test, test file, sql query, регулярн, юніт-тест]
---

# Small, self-contained code can be written by a cheaper model

`snippet_write_code(spec, language, context_snippets, tests, signature)` sends ONE bare request to the
`snippet` lane (codestral, then other small free models, the local granite4:tiny-h last). It carries no
system prompt of yours and no tool list - only what you pass. The answer is code, nothing else.

## Delegate when all of these hold

- The job is one unit: a function, a test file for code you can paste, a regex, a SQL query, a small
  component with a clear props/signature.
- You can state the signature and the behaviour exactly - inputs, outputs, edge cases, errors.
- Everything it needs fits in `context_snippets`: the types it uses, the signature of what it calls, a
  neighbouring function to match in style. Paste signatures, not whole files.

## Do not delegate

- Changes across several files, refactors, renames, anything that needs the repository's layout.
- Anything whose context you cannot paste in about 6 000 tokens - the tool refuses such a request and
  says how big it was; it never cuts it. That refusal means: do it yourself.
- Code you would still have to read line by line to trust. Delegating that saves nothing.

## The output is never trusted

The worker is a small model and it is wrong often enough to matter. After every call:

1. Save the code to its file yourself.
2. Run the tests (the project's own, or the ones you passed in `tests`). No tests, no delegation.
3. If they fail, either fix it yourself or call once more with the failure in `spec`. Not a third time.

Say in your report which parts were written by the worker and that the tests passed on them.
