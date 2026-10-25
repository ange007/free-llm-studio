"""phpunit's output, Pest's and `php artisan test`'s (php83's `tests` and `phpunit`): `Tests: N, Assertions: M`, `OK (N tests, ...)`,
`FAILURES!`, `Tests:  N failed, M passed`, a PHP parse or fatal error while loading. Read by the test-runner reader (`testrunner`, the chain
result.py held until s7), unchanged."""
import rigcore.actions.parsers.testrunner as READER  # noqa: N812 - the reader of this parser's runs (rigcore.actions.result asks it)

NAME = "phpunit"
KEEP_LINE, summary, failing, load_site, not_collected = READER.KEEP_LINE, READER.summary, READER.failing, READER.load_sites, READER.not_collected
missing, line, excerpt = READER.missing, READER.line, READER.excerpt
