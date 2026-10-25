"""`rigcore.actions.parsers` - the ONE registry of result parsers (toolchain packs design 2026-10-25, section 8).

A suite a pack runs prints a header first: `---SUITE pack=<name>@<md5-8> suite=<suite> parser=<parser> tree=<sha>---`. The parser it names
is a module here, and `rigcore.actions.result` dispatches to it (`shape`, `failing_ids`, `load_site`, `not_collected`): one reader per
runner's output instead of one blended chain. Every parser has the same interface, reached only as `get(name).<function>`:

    NAME                        the name a pack's `parser =` says
    KEEP_LINE                   the lines obs_trim must never cut (`keep_patterns`, held equal to obs_trim.PARSER_KEEP)
    summary(text)               {passed, failed, skipped, files_total, files_failed, reported}
    failing(text)               ([{id, file, line, message}], complete) - complete False when fewer ids than `failed`
    load_site(text)             [{file, line, why}]: did not load or compile
    not_collected(text)         the runner's sentence when the name given selected nothing, else ""
    missing(text)               no suite here (`rig: no test files`, no test directory), else ""
    line(counts)                the sentence a person reads
    excerpt(text, limit=12)     the failing lines and why files did not load

Output without a header, or naming no parser of the registry (`parser=-`: node's typecheck and build), is read by `testrunner` - the chain
`result` held until the node and php runners moved onto packs (s6/s7); `vitest`, `jest`, `playwright` and `phpunit` are that same reader under
the runner's name (their `READER`). Pure, stdlib only.
"""
import re

import rigcore.actions.parsers.build as _build
import rigcore.actions.parsers.cargo_test as _cargo_test
import rigcore.actions.parsers.dart_analyze as _dart_analyze
import rigcore.actions.parsers.dart_format as _dart_format
import rigcore.actions.parsers.flutter_test as _flutter_test
import rigcore.actions.parsers.go_test as _go_test
import rigcore.actions.parsers.go_vet as _go_vet
import rigcore.actions.parsers.jest as _jest
import rigcore.actions.parsers.phpunit as _phpunit
import rigcore.actions.parsers.playwright as _playwright
import rigcore.actions.parsers.py_test as _py_test
import rigcore.actions.parsers.testrunner as TESTRUNNER
import rigcore.actions.parsers.unittest_run as _unittest_run
import rigcore.actions.parsers.vitest as _vitest

REGISTRY = {module.NAME: module for module in (_flutter_test, _dart_analyze, _dart_format, _go_test, _go_vet, _build, _py_test, _unittest_run,
                                               _vitest, _jest, _playwright, _phpunit,
                                               _cargo_test)}
HEADER = re.compile(r"(?m)^---SUITE (?P<body>[^\n]*?)---\s*$")
FIELD = re.compile(r"(\w+)=(\S+)")


def names():
    return sorted(REGISTRY)


def get(name):
    """The parser module called `name`, or None."""
    return REGISTRY.get(str(name or ""))


def header(text):
    """The first `---SUITE ...---` line of a run as `{pack, md5, suite, parser, tree}`, or None when the run printed none."""
    found = HEADER.search(str(text or ""))
    if not found:
        return None
    fields = dict(FIELD.findall(found.group("body")))
    pack, _at, md5 = fields.get("pack", "").partition("@")
    return {"pack": pack, "md5": md5, "suite": fields.get("suite", ""), "parser": fields.get("parser", ""), "tree": fields.get("tree", "")}


def of(text):
    """The parser a run's header names, or None (no header, or a name the registry does not have)."""
    head = header(text)
    return get(head["parser"]) if head else None


def keep_patterns():
    """{parser name: its KEEP_LINE pattern}: the lines obs_trim (which has no rigcore: the serverkit container mounts it alone) must never
    cut. It holds them as data, `obs_trim.PARSER_KEEP`, and a test keeps the two equal."""
    return {name: module.KEEP_LINE.pattern for name, module in sorted(REGISTRY.items())}


__all__ = ["HEADER", "REGISTRY", "TESTRUNNER", "get", "header", "keep_patterns", "names", "of"]
