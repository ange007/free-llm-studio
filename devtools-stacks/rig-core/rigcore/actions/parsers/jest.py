"""jest's output (node22's `unit` on a project whose package.json names jest and not vitest): `✓`/`✕` lines, `FAIL <file>`,
`Test Suites: N failed, M passed, T total`, `Tests: ...`. Read by the test-runner reader (`testrunner`, the chain result.py held until s6),
unchanged."""
import rigcore.actions.parsers.testrunner as READER  # noqa: N812 - the reader of this parser's runs (rigcore.actions.result asks it)

NAME = "jest"
KEEP_LINE, summary, failing, load_site, not_collected = READER.KEEP_LINE, READER.summary, READER.failing, READER.load_sites, READER.not_collected
missing, line, excerpt = READER.missing, READER.line, READER.excerpt
