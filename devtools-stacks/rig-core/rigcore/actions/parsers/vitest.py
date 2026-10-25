"""vitest's output (node22's `unit` on a project whose package.json names vitest: `npm run test`, `npx vitest run <spec>`): `✓`/`×`
lines, `FAIL <file> > <test>`, `FAIL <file> [ <file> ]` for a file that did not load, `Test Files  N failed | M passed (T)`, `Tests  ...`.
Read by the test-runner reader (`testrunner`, the chain result.py held until s6), unchanged."""
import rigcore.actions.parsers.testrunner as READER  # noqa: N812 - the reader of this parser's runs (rigcore.actions.result asks it)

NAME = "vitest"
KEEP_LINE, summary, failing, load_site, not_collected = READER.KEEP_LINE, READER.summary, READER.failing, READER.load_sites, READER.not_collected
missing, line, excerpt = READER.missing, READER.line, READER.excerpt
