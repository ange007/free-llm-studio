"""Playwright's list reporter (node22's `e2e-desktop`/`e2e-mobile`, an application's e2e): `✘  N [project] › file:line › test`, the
numbered failure blocks, and the summary one count per line (`9 failed`, `37 skipped`, `466 passed (6.9m)`). Read by the test-runner reader
(`testrunner`, the chain result.py held until s6), unchanged."""
import rigcore.actions.parsers.testrunner as READER  # noqa: N812 - the reader of this parser's runs (rigcore.actions.result asks it)

NAME = "playwright"
KEEP_LINE, summary, failing, load_site, not_collected = READER.KEEP_LINE, READER.summary, READER.failing, READER.load_sites, READER.not_collected
missing, line, excerpt = READER.missing, READER.line, READER.excerpt
