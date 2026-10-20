"""Guard: no working-code file holds a literal private (RFC 1918) address.

docs/TASKS/proposed/rig-repo-2026-09-27-rig-code-falls-back-to-this-rigs-addresses.md: a default that
happens to be *this* rig's own address is the worst failure mode a fresh rig can hit - it does not
break, it quietly talks to this one. `rig.conf`, `rig/mcp/hosts.toml` and the generated
`devtools-stacks/litellm/config.yaml` are where an address belongs; comments and docstrings may name
one too, since they record where something was measured (that is the bulk of the ~300 hits the task's
own evidence found: ~225 lines of comments/docs, `rig/.*.py` one-off patch scripts already run against
a specific host, and test fixtures). This guard is narrower than that whole count on purpose: only
`devtools-stacks/` - what `rig-architecture`'s own "source -> live map" calls the actual deployed
surface - and only outside a comment or a docstring, which is where a *fallback default* like
`os.environ.get("APP_HOST", "192.168.1.247")` lives.

Two tests: the live guard (must pass on the current tree - the five places named in the task were
fixed to read rig.conf/the documented env var with no such fallback), and a proof read straight out of
git history (`PRE_FIX_REF` below, the commit right before this task's fix) that the same scanner really
did fire on the exact lines the task named - not a synthetic example that could drift from the real bug.
"""
import ast
import io
import os
import re

import conftest

# The commit this task's own fix follows - "HEAD" would stop meaning "pre-fix" the moment this fix
# itself is committed, the same reason test_patch_scripts.py's IDEMPOTENCY_CASES pin a sha rather than
# a relative ref.
PRE_FIX_REF = "5e147eff60b474e5ca214360bc8f136baccd4989"

PRIVATE_IP_RE = re.compile(
    r"\b(?:192\.168\.\d{1,3}\.\d{1,3}"
    r"|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"
)

SCAN_ROOTS = (os.path.join(conftest.REPO_ROOT, "devtools-stacks"),     # the rig's own code ...
              conftest.GATEWAY_DIR, conftest.GATEWAY_LIB, conftest.CORE_SYSTEMD)    # ... and the gateway of the pinned core, which sat in it before the pin

# Not code this guard has any business reading as Python/shell: generated data, styling, images,
# vendored/minified JS, lockfiles, and config (`.yaml`/`.yml` - "the generated litellm config.yaml"
# is one of the task's own named exceptions; `providers.yaml` is the same kind of generated file). A
# literal address in one of these is either a real IP some other process wrote (providers-state.json,
# model-catalog.json, config.yaml) or plain CSS/markup, never a fallback default in code.
SKIP_SUFFIXES = (".json", ".css", ".md", ".lock", ".png", ".jpg", ".jpeg", ".ico", ".woff", ".woff2",
                  ".min.js", ".min.css", ".yaml", ".yml")
# `rig.conf` here is a tracked copy of the config file itself (rig-architecture: config is where an
# address belongs), not a script that runs. `hooks.env` is the same for the gateway host: this rig's answers to the
# questions the core leaves to its consumer (core-as-a-dependency design, W1/W8), read by lib/env.py - config, not code.
SKIP_BASENAMES = {"rig.conf", "hooks.env"}


def _candidate_files(root):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "node_modules", ".git")]
        for name in filenames:
            if name.endswith(SKIP_SUFFIXES) or name in SKIP_BASENAMES:
                continue
            out.append(os.path.join(dirpath, name))
    return sorted(out)


SELF_TEST_NAME_RE = re.compile(r"self.?test", re.I)


def _docstring_line_ranges(tree):
    """(start, end) 1-based, inclusive, for every module/function/class docstring in `tree` - the
    only *string literals* this guard treats as prose rather than code. An ordinary string literal
    that happens to hold an address (`os.environ.get("APP_HOST", "192.168.1.247")`) is exactly the
    bug this exists to catch, so only a true docstring - the first statement of a module/def/class
    body, and nothing else - is excluded.

    Also excludes the full body of any function named like a self-test (`self_test`, `selftest`,
    ...): the task's own evidence names "self-test fixtures inside rig-vhost-nfs-guard" - test data
    captured verbatim from a real incident (`BASELINE_CMDLINE`, `self_test()`) - as one of the
    already-accounted-for, allowed categories, the same as a file under tests/ itself.
    """
    ranges = []
    nodes = [tree] + [n for n in ast.walk(tree)
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    for node in nodes:
        body = getattr(node, "body", None)
        if not body:
            continue
        first = body[0]
        if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)):
            ranges.append((first.lineno, first.end_lineno or first.lineno))
    for node in ast.walk(tree):
        if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and SELF_TEST_NAME_RE.search(node.name)):
            ranges.append((node.lineno, node.end_lineno or node.lineno))
    return ranges


SELF_TEST_SECTION_RE = re.compile(r"^#\s*-*\s*self-test\s*-*$", re.I)
TOPLEVEL_DEF_RE = re.compile(r"^def \w+\(")


def _self_test_section_range(lines):
    """(start, end) 1-based inclusive for a `# --- self-test ---`-marked section, up to (but not
    including) the next top-level `def` after it, or EOF. rig-vhost-nfs-guard's own module-level
    fixtures (`BASELINE_MOUNTINFO`, `BASELINE_ARP`, ... - captured incident data, sitting beside
    `self_test()` rather than inside it) are not caught by a per-function exclusion; the task's own
    evidence names exactly this file's "self-test fixtures" as an already-accounted-for exception,
    the same as anything under tests/."""
    start = None
    for idx, line in enumerate(lines):                       # idx is 0-based
        if SELF_TEST_SECTION_RE.match(line.strip()):
            start = idx + 1                                  # 1-based line number of the marker
            break
    if start is None:
        return None
    end = len(lines)
    for idx in range(start, len(lines)):                     # only lines strictly after the marker
        if TOPLEVEL_DEF_RE.match(lines[idx]):
            end = idx                                        # 1-based number of the line before this def
            break
    return (start, end)


def _strip_line_comment(line):
    """Drop a trailing `#...` that sits outside quotes - good enough for this repo's own style (every
    address-shaped literal here is a plain `"192.168.x.x"`, never one with a `#` inside it)."""
    in_single = in_double = False
    for i, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            return line[:i]
    return line


def violations_in_source(text, path="<string>"):
    """[(line_no, matched_ip, source_line), ...] - every literal private address in `text` that is
    not inside a `#` comment or a real docstring. Shared by the live scan and the pre-fix proof below,
    so the two can never quietly disagree about what counts."""
    lines = text.splitlines()
    excluded_lines = set()
    try:
        tree = ast.parse(text, filename=path)
    except SyntaxError:
        tree = None
    if tree is not None:
        for start, end in _docstring_line_ranges(tree):
            excluded_lines.update(range(start, end + 1))
    self_test_range = _self_test_section_range(lines)
    if self_test_range is not None:
        excluded_lines.update(range(self_test_range[0], self_test_range[1] + 1))
    out = []
    for i, line in enumerate(lines, start=1):
        if i in excluded_lines:
            continue
        checked = _strip_line_comment(line)
        for match in PRIVATE_IP_RE.finditer(checked):
            out.append((i, match.group(0), line.strip()))
    return out


def test_no_literal_private_address_in_working_code():
    all_violations = {}
    for path in [p for root in SCAN_ROOTS for p in _candidate_files(root)]:
        try:
            with io.open(path, encoding="utf-8", errors="strict") as fh:
                text = fh.read()
        except (UnicodeDecodeError, OSError):
            continue                                              # a binary asset, not code
        found = violations_in_source(text, path=path)
        if found:
            all_violations[os.path.relpath(path, conftest.REPO_ROOT)] = found
    assert not all_violations, (
        "literal private address(es) in working code, outside comments/docstrings - the address "
        "belongs in rig.conf (or rig/mcp/hosts.toml), read through rigconf.get()/os.environ, never a "
        "fallback default:\n" +
        "\n".join("  %s:%d %s - %s" % (fname, line_no, ip, src)
                 for fname, found in sorted(all_violations.items())
                 for line_no, ip, src in found))


# (repo path, the one literal address the task's own evidence named there)
# A file that has moved since (into the pinned core) stood at its old repo path when PRE_FIX_REF was committed.
PLACE_AT_PRE_FIX = {"core/litellm/model-score": "devtools-stacks/litellm/model-score"}
NAMED_VIOLATIONS = [
    ("devtools-stacks/host-scripts/review-server", "192.168.1.247"),
    ("devtools-stacks/host-scripts/rig-hv-pull", "192.168.1.247"),
    ("devtools-stacks/host-scripts/rig-overseer", "192.168.1.162"),
    ("devtools-stacks/litellm/oh-model-bench", "192.168.1.162"),
    ("core/litellm/model-score", "192.168.1.232"),
]


def test_guard_fails_on_the_pre_fix_tree_and_passes_after():
    """The proof the acceptance criterion asks for: read each of the five files named in
    docs/TASKS/proposed/rig-repo-2026-09-27-rig-code-falls-back-to-this-rigs-addresses.md as they
    stood right before this task's fix (git history, not retyped), confirm the guard's own scanner
    fires on the exact address named there, then confirm the current working tree (this fix) is
    clean of it."""
    for path, expected_ip in NAMED_VIOLATIONS:
        pre_fix_text = conftest.git_show("%s:%s" % (PRE_FIX_REF, PLACE_AT_PRE_FIX.get(path, path)))
        pre_fix_hits = violations_in_source(pre_fix_text, path=path)
        pre_fix_ips = {ip for _ln, ip, _src in pre_fix_hits}
        assert expected_ip in pre_fix_ips, (
            "%s at %s: expected the guard to catch the literal %s the task's evidence named - found "
            "%r instead (the file changed shape since the task was filed, or the guard regressed)"
            % (path, PRE_FIX_REF, expected_ip, sorted(pre_fix_ips))
        )

        full_path = os.path.join(conftest.REPO_ROOT, path)
        with io.open(full_path, encoding="utf-8") as fh:
            current_text = fh.read()
        current_hits = violations_in_source(current_text, path=full_path)
        current_ips = {ip for _ln, ip, _src in current_hits}
        assert expected_ip not in current_ips, (
            "%s still holds the literal %s after the fix" % (path, expected_ip))
