#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Would this tree be safe to publish, and what exactly is in the way?

Written for `rig-repo-05-core-and-canvas`, step 6, and used before the first commit of either repository:
a git history keeps a secret forever, so the scan has to happen *before* `git add`, not after.

Three classes of finding, and they are not the same kind of problem:

* **secret** - a value that grants access. One of these blocks a commit, whatever the repository. The
  patterns are the shapes our providers actually issue (`sk-`, `nvapi-`, `gsk_`, `AIza`, `hf_`, a Telegram
  bot token's `digits:base64`), plus anything that looks like a private key block.
* **private** - true but nobody else's business: this network's addresses, container ids, hypervisor
  paths, chat ids, room uuids, the operator's mail. These are expected in the rig repository and must be
  absent from the core one, so the scan takes the side as an argument rather than judging on its own.
* **language directive** - an instruction telling a model what language to answer in, named outright
  rather than derived from a config value or the request itself (`rig-i18n-28`: `bridge.py`'s old
  `nudge_language()` injection, `system-suffix.md`'s pre-fix baked default, `language-consistency/
  SKILL.md`'s hardcoded claim). Blocks a commit on either side, the same as a secret - unlike a private
  reference, this is not expected or acceptable on the rig side either. Unlike the other two, it is
  scanned over **prompt-facing paths only** - `PROMPT_PATHS` below, and the argument for that is in
  `rig-audit-70`.

It prints every hit with a file, a line number and a *masked* excerpt - the point is to locate a leak, not
to reproduce it, and this output goes into a task file.

## A pattern, and then a second look at what it matched

`rig-split-69` made this tool a publication *gate* rather than a report, and a gate that cries wolf is
one nobody reads: on 2026-09-14 it called `free-llm-core` unsafe over eight hits, all of them
`datetime.now(...)` and `args.now` read as `.local`-style host names. So a rule is now a triple -
`(label, pattern, verify)`. The regex finds a candidate cheaply; `verify(match, line, ctx)` decides
whether the candidate is the thing the rule is about, with the line and the file's kind in hand.

Every verifier here rejects a shape that a real leak cannot have, never one it merely usually lacks -
a false positive makes the gate ignorable, a false negative publishes a secret, and those two costs are
not symmetric. The rejections, in full:

* a provider key whose body is *words joined by hyphens or underscores* (`sk-run-validates-and-then-
  ignores`, a task file name; `api_key = 'litellm_proxy_master_key'`, a SQL alias). A key is random over
  an alphabet containing digits; a body of purely alphabetic runs is not something a generator produces.
* a `.now` name that is attribute access rather than a host: followed by `(`, or spelled on a known
  clock/parser receiver (`datetime`, `args`, `Date`, `performance`), or bare inside a source file.
  A host keeps its quotes, its `//`, its `$`-template or its port, and prose keeps it bare.
* an `address@domain` whose domain is not a domain: a systemd template instance
  (`rig-notify@drill.service`), a documentation placeholder (`example.com`), a machine-local suffix
  (`.local`), or a public clone/no-reply address that names nobody.
* a uuid built from one or two distinct hex digits - a placeholder, not a room.

## And then the files a rule is allowed to look at

A verifier narrows *what a match may be*. `rig-audit-70` measured a defect one level up from that: a rule
can be exactly right about every line it reads and still be wrong about which lines it reads. `LANGDIR`
scored **20 hits and zero true positives** on 2026-09-14, because it ran over the whole tree and this
tree's job includes writing its own incidents down - every hit was `log.md`, `setup.md`, a closed task
file, a saved transcript, the docstring of the fix, or this file. So the rule now carries a *domain*:
`scan(..., domain=prompt_facing)` never opens a file whose text cannot reach a model, and
`documentation_lines` drops the comments and docstrings of the prompt-building programs that remain, so
`review-server` can keep explaining why `rig-i18n-28` happened inside the very function that fixed it.

`--self-test` runs the fixture table at the bottom: strings that must match and strings that must not.
Change a pattern, add both kinds of case; the table is the argument that the tightening was safe. The
fixtures build their key shapes at run time out of pieces, because a literal one would make this file
report itself (the same reason `.gitignore` excludes `rig/.*probe*`).
"""
import argparse
import fnmatch
import io
import os
import re
import sys

# --------------------------------------------------------------------------- verifiers

WORD_SLUG = re.compile(r"^[A-Za-z]+(?:[_\-][A-Za-z]+)+$")


def word_slug(text):
    """`run-validates-and-then-ignores`, `litellm_proxy_master_key`: alphabetic runs joined by `-`/`_`.

    This is the shape of a file name, a task id and a SQL identifier. It is not the shape of a generated
    credential: every provider here issues a body drawn from an alphabet that includes digits, so a
    24-character body with no digit anywhere in it is already a one-in-a-hundred-thousand accident, and
    one whose every separator-free run is purely alphabetic is not an accident at all.

    The leading and trailing separators go first, because a match is often a fragment: a long file name
    wrapped across two lines of prose hands this function `run-validates-and-then-`, and a key body never
    ends in a hyphen either.
    """
    return bool(WORD_SLUG.match(text.strip("-_")))


def char_classes(text):
    """How many of lowercase / uppercase / digit appear. Base64 of random bytes has all three."""
    return (bool(re.search(r"[a-z]", text))
            + bool(re.search(r"[A-Z]", text))
            + bool(re.search(r"[0-9]", text)))


def random_body(prefix_length):
    """The part after a provider's prefix must not read as words joined by hyphens or underscores."""
    def verify(match, line, ctx):
        return not word_slug(match.group(0)[prefix_length:])
    return verify


def telegram_body(match, line, ctx):
    """`12345678:` plus 30 characters is also the shape of a timestamp beside a long slug."""
    body = match.group(0).split(":", 1)[1]
    return char_classes(body) >= 2 and not word_slug(body)


def assigned_value(match, line, ctx):
    """`api_key = 'litellm_proxy_master_key'` names a key; `api_key: 96dc4638...` is one."""
    return not word_slug(match.group(1))


# `.local` under our own zones is never anything but a host name. `.now` is this network's local TLD
# *and* the name of a clock method in three languages, which is the whole reason this verifier exists.
HOST_TEMPLATE_LEFT = set("$%")            # `$name.now`, `"%s.now"` - a host being built
HOST_URL_LEFT = set("/@")                 # `http://sandbox-demo.now`, `user@kontrl.now`
HOST_QUOTE_LEFT = set("`\"'")             # `` `kontrl.now` ``, `"kontrl.now:host-gateway"`
HOST_QUOTE_RIGHT = set("`\"'/")           # `Host: demo-lab.now"`, `kontrl.now/path`
CLOCK_RECEIVER = {"datetime", "date", "time", "dt", "performance", "perf", "clock", "timer", "moment",
                  "instant", "args", "opts", "options", "flags", "self", "window", "process", "utc"}


def host_name(match, line, ctx):
    """Is this `<label>.now` a host on this network, or somebody's `.now` attribute?

    Ordered so that the cheapest certainty wins first. `datetime.now()` is a call; `args.now` is a known
    receiver; `$name.now` and `http://x.now` are unambiguously host positions; a quoted or ported name is
    a host; and after all that, a bare name is a host in prose and attribute access in source.
    """
    text = match.group(0)
    if text.endswith(".local"):
        return True
    start, end = match.start(), match.end()
    left = line[start - 1] if start else ""
    right = line[end] if end < len(line) else ""
    if right == "(":                                   # `datetime.now()`, `Date.now()`
        return False
    if left in HOST_TEMPLATE_LEFT or left in HOST_URL_LEFT:
        return True
    if text.rsplit(".now", 1)[0].lower() in CLOCK_RECEIVER:
        return False                                   # `args.now`, `` `datetime.now` `` quoted in prose
    if left in HOST_QUOTE_LEFT or right in HOST_QUOTE_RIGHT:
        return True
    if right == ":" and end + 1 < len(line) and line[end + 1].isalnum():
        return True                                    # `kontrl.now:host-gateway`, `vicus.now:8080`
    return not ctx.is_code


# A systemd template instance (`rig-notify@model-daily-cap.service`) is not a mail address, and neither
# is a documentation placeholder or a clone URL. All four shapes were measured in this tree.
UNIT_SUFFIX = {"service", "timer", "socket", "target", "mount", "path", "slice", "scope", "device",
               "swap", "automount", "network", "netdev", "link"}
MACHINE_SUFFIX = {"local", "internal", "lan", "home", "arpa", "localdomain", "invalid", "test",
                  "example"}
PLACEHOLDER_DOMAIN = {"example.com", "example.org", "example.net", "localhost", "domain.com",
                      "mail.com", "email.com", "yourcompany.com"}
IMPERSONAL_LOCAL = re.compile(r"^(?:no-?reply|do-?not-?reply|noreply|git|admin@?$)", re.I)


def operator_mail(match, line, ctx):
    """A person's address here is private. A unit instance, a placeholder and `git@github.com` are not."""
    address = match.group(0)
    local, _, domain = address.rpartition("@")
    suffix = domain.rsplit(".", 1)[-1].lower()
    if suffix in UNIT_SUFFIX or suffix in MACHINE_SUFFIX:
        return False
    if domain.lower() in PLACEHOLDER_DOMAIN:
        return False
    if IMPERSONAL_LOCAL.match(local):
        return False
    return True


def room_uuid(match, line, ctx):
    """`00000000-0000-0000-0000-000000000000` and `11111111-...` are examples, not rooms."""
    return len(set(match.group(0).replace("-", ""))) > 2


def pct_call(match, line, ctx):
    """`pct exec "$SRC_CT"` carries no id anywhere in the file that ships it; `pct exec 109` does.

    `rig-split-69` measured this rule's whole 7-hit count as false positives from `litellm-usage-push`'s
    `$SRC_CT`/`$DST_CT` - true for five of the seven, but `SETUP-NEW-RIG.md` and its `.uk.md` twin spell
    a literal `pct exec 109 -- ...` in a walkthrough, which is this rig's own container id, not a
    placeholder. The rule is scoped to the token position, not the file: whatever sits right after the
    verb decides it, quotes and all.
    """
    rest = line[match.end():].lstrip()
    token = rest.split(None, 1)[0] if rest else ""
    token = token.strip("\"'")
    return token.isdigit()


# --------------------------------------------------------------------------- the rules

SECRET = [
    ("openai-style key", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"), random_body(3)),
    ("nvidia key", re.compile(r"\bnvapi-[A-Za-z0-9_\-]{20,}"), random_body(6)),
    ("groq key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}"), None),
    ("google key", re.compile(r"\bAIza[A-Za-z0-9_\-]{30,}"), None),
    ("huggingface token", re.compile(r"\bhf_[A-Za-z0-9]{20,}"), None),
    ("anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}"), random_body(7)),
    ("telegram bot token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{30,}"), telegram_body),
    ("private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----"), None),
    ("assigned secret", re.compile(r"(?i)\b(?:api[_-]?key|secret|token|password|passwd)\b\s*[=:]\s*"
                                   r"['\"]?([A-Za-z0-9_\-]{24,})['\"]?"), assigned_value),
]

PRIVATE = [
    ("this network", re.compile(r"\b192\.168\.\d{1,3}\.\d{1,3}\b"), None),
    ("container id", re.compile(r"\b(?:LXC|CT|VM)\s*1[0-9]{2}\b"), None),
    ("pct call", re.compile(r"\bpct (?:exec|push|start|status|stop) "), pct_call),
    ("hypervisor path", re.compile(r"/opt/data/cloud/mega|/mnt/mega|/srv/git"), None),
    ("operator mail", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), operator_mail),
    ("room uuid", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
     room_uuid),
    # Our own zones need no second look; a `<label>.now` does - see `host_name`.
    ("mdns name", re.compile(r"(?<![A-Za-z0-9_.\-])(?:[A-Za-z0-9][A-Za-z0-9\-]*\.)?(?:demo|home)\.local\b"
                             r"|(?<![A-Za-z0-9_.\-])[A-Za-z0-9][A-Za-z0-9\-]*\.now\b"), host_name),
]

# --------------------------------------------------------------------------- what a model actually reads
#
# **An allowlist, and the failure it was chosen for.** A denylist of record paths (`log.md`, `setup.md`,
# `docs/TASKS/**`, `plans/**`) would have been shorter, and it fails the wrong way round: a record file
# added later - and this repository adds several a week, that being most of what it does - would inherit
# "scanned", which is the false positive that made `rig-audit-70` worth filing in the first place. An
# allowlist fails the other way: a *prompt* file added later inherits "not scanned", and a real directive
# in it would ship unseen. That is the worse failure of the two, so it is the one that gets a tripwire -
# `PROMPT_SHAPES` below prints any path that looks like a prompt and is not listed here, uncounted, so a
# new one has to be either added or argued with rather than silently missed.
#
# Listed because the text of these files is put in front of a model, verified in the tree on 2026-09-15
# rather than taken from the task's prose:
PROMPT_PATHS = (
    "agent-rules.md",                                   # the inventory *plus the verbatim prompt text*
    "devtools-stacks/etc-openhands/system-suffix.md",   # appended to every system message
    "devtools-stacks/*/skills/*",                       # SKILL.md and their scripts, both canvases
    "devtools-stacks/oh-skills/*",                      # the template `oh-workspace-skill` renders from
    "*oh-subagents/*",                                  # a sub-agent inherits no suffix: this is its all
                                                        # - and there are two copies, one per backend,
                                                        # which is what PROMPT_SHAPES caught on first run
    "devtools-stacks/canvas-workspace/AGENTS.md",       # read by every room bound to the projects root
    "devtools-stacks/canvas-workspace/gen-image",
    "devtools-stacks/canvas-workspace/oh-model-bench",
    "devtools-stacks/studio-bridge/bridge.py",            # `worktree_brief`, `prep_brief`, the nudges
    "devtools-stacks/host-scripts/review-server",       # `brief_language`, and the panel's dispatch brief
    "devtools-stacks/host-scripts/project-brief",       # the questions a room is asked about a project
    "devtools-stacks/host-scripts/canvas-agent-profiles",   # the profile renderer: carries the suffix
    "devtools-stacks/host-scripts/oh-suffix-patch.py",      # holds and pushes the canonical suffix
    "devtools-stacks/host-scripts/oh-skills-snapshot-patch.py",
    "devtools-stacks/host-scripts/oh-topology-skill",       # writes into `self-infrastructure/SKILL.md`
    "devtools-stacks/host-scripts/oh-workspace-skill",      # renders `01-workspace.md`
    "devtools-stacks/host-scripts/oh-workspace-scan.py",    # prints the block that goes into it
    "devtools-stacks/litellm/*",                        # advice, probes, benches and triage all prompt
    "claude-commands/*",                                # the canonical text of `/rig-scan`
    "rig/AGENTS.md",                                    # the workspace rules, as this repo ships them
    "rig/skills/*",                                     # skill payloads an installer copies onto a host
)
# Checked first, so a directory entry above cannot drag one of these in.
NOT_PROMPT_PATHS = (
    "rig/publish-audit*",       # a rule that reports its own source is a bug in its own right (option 3)
    "*/requests/*",             # captured provider traffic: a model's *answer* quotes what it was asked
    "*.json", "*.yaml", "*.yml",    # state, catalogues and compose files sitting beside the programs
)
# Shapes that say "prompt" without being on the list: printed, never counted. The point is that adding a
# skill, a sub-agent or a slash command in a new place is visible here the first time the gate is run.
PROMPT_SHAPES = ("*/skills/*", "*SKILL.md", "*system-suffix*", "*agent-rules*", "*AGENTS.md",
                 "*/oh-subagents/*", "*/claude-commands/*", "*.md.tmpl")


def prompt_facing(rel):
    """Does this file's text reach a model? `fnmatch`'s `*` crosses `/`, so the patterns are full paths."""
    if any(fnmatch.fnmatch(rel, pattern) for pattern in NOT_PROMPT_PATHS):
        return False
    return any(fnmatch.fnmatch(rel, pattern) for pattern in PROMPT_PATHS)


DOC_OPEN = ('"""', "'''")
STRING_PREFIX = "rbufRBUF"                             # a raw or f-prefixed triple quote still opens one


def documentation_lines(text, is_code):
    """The lines of a program no model will ever read: its comments and its docstrings.

    A prompt-building program has to be scanned - `nudge_language()` was a string literal inside one -
    but it is also where this rig writes down *why* the injection was removed, and `review-server`'s
    `brief_language()` spends twelve lines of docstring doing exactly that, immediately above the code
    that reads `DEFAULT_LANG` instead. Narrowing by path alone would have had to choose between scanning
    the file that most needs watching and reporting the sentence that explains it.

    Conservative about what counts as a docstring: only a triple quote that *opens* a statement, which is
    a statement in its own right and is never concatenated into a message. `BRIEF = \"\"\"Answer in ...\"\"\"`
    keeps its quotes after an `=` and stays scanned, which is the shape a real one has - `review-server`
    holds its dispatch brief in exactly that form four lines above the docstring that quotes the incident,
    so every triple quote in the file has to be tracked, not only the ones that look like documentation.
    """
    if not is_code:
        return frozenset()                             # prose, YAML and markdown are read whole
    out, fence, is_doc = set(), "", False
    for number, line in enumerate(text.split("\n"), 1):
        body = line.strip()
        if not fence and (body.startswith("#") or body.startswith("//")):
            out.add(number)
            continue
        if fence and is_doc:
            out.add(number)
        rest, at_start = body, True
        while rest:
            if fence:                                  # look for the end of the string we are inside
                cut = rest.find(fence)
                if cut < 0:
                    break
                rest, fence, is_doc, at_start = rest[cut + 3:], "", False, False
                continue
            opening = [(rest.find(quote), quote) for quote in DOC_OPEN if quote in rest]
            if not opening:
                break
            cut, quote = min(opening)
            # A docstring opens the line; anything to its left (`X = `, `return `) makes it a value.
            is_doc = at_start and rest[:cut].strip(STRING_PREFIX) == ""
            fence, rest, at_start = quote, rest[cut + 3:], False
            if is_doc:
                out.add(number)
    return frozenset(out)


def outside_documentation(match, line, ctx):
    """A directive a model obeys is data or a string a program uses - never a comment about one."""
    return ctx.number not in ctx.doc_lines


# An instruction that tells a model what language to answer in, named outright rather than derived
# from `DEFAULT_LANG` or the request itself - the shape of `bridge.py`'s old `nudge_language()`
# ("Далі пиши їх українською"), `system-suffix.md`'s pre-fix baked `**uk**`, and `language-consistency/
# SKILL.md`'s "currently Ukrainian" claim (rig-i18n-28). Deliberately narrow: an instruction verb
# followed, within a word or two (to allow a pronoun in between, as in the example above), by a
# specific language name - not every sentence that mentions one. "Answer in the language of this
# prompt, briefly" (litellm/model-advise, correct and neutral) does not match: the token after "in"
# is "the", not a language name, and none of the following two tokens is either.
#
# The pattern is byte-identical to what `rig-i18n-28` installed and `rig-audit-70` deliberately left
# alone: it was never the defect. What it cannot tell apart is an instruction from a *quotation* of one,
# and the fix for that is above - `prompt_facing` decides which files it may read at all, and
# `outside_documentation` decides which of their lines. Both are the domain, not the pattern.
LANGDIR = [
    ("hardcoded answer-language", re.compile(
        r"(?i)\b(?:answer\s+in|respond\s+in|reply\s+in|write\s+in|speak\s+in|translate\s+to|"
        r"пиши|пишіть|відповідай|відповідайте|перекажи|перекажіть|скажи|скажіть|говори|говоріть)\b"
        r"(?:\s+\S+){0,2}?\s+\b(?:ukrainian|english|russian|german|french|spanish|polish|italian|"
        r"portuguese|dutch|chinese|japanese|korean|swedish|"
        r"українською|англійською|російською|німецькою|французькою|іспанською|польською|італійською)\b"
    ), outside_documentation),
]

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "dist", "build", ".pytest_cache"}
# A checked-out worktree is this repository again, one directory down: scanning it counts every finding
# twice and reports the same line under a path nobody can act on. `rig-split-69` measured the damage -
# thirteen stale worktrees inflated the rig side's count roughly fivefold.
SKIP_RELDIRS = {".claude/worktrees"}
SKIP_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".gz", ".tar", ".woff",
               ".woff2", ".ttf", ".mp4", ".webm", ".so", ".pyc")
# A tree scanned before its own `.gitignore` exists still has to ignore what will never be committed.
NEVER_COMMITTED = re.compile(r"(?:^|/)(?:\.env(?:\..*)?|keys\.md|.*\.bak-[^/]*|.*\.key|.*\.pem|"
                             r"id_(?:rsa|ed25519)|.*\.b64)$")
CODE_SUFFIX = (".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte", ".java", ".go",
               ".rs", ".c", ".h", ".cc", ".cpp", ".cs", ".php", ".rb", ".pl", ".lua", ".sh", ".bash",
               ".zsh", ".ps1", ".html", ".htm", ".sql")


class Where(object):
    """What a verifier may know about the file a line came from, and where in it the line sits."""

    def __init__(self, rel, is_code, doc_lines=frozenset(), number=0):
        self.rel = rel
        self.is_code = is_code
        self.doc_lines = doc_lines
        self.number = number


def code_file(rel, first_line=""):
    """A source file writes `datetime.now()`; prose, YAML and conf files write `kontrl.now`.

    Extension first, then a shebang, because this rig's scripts have no extension at all
    (`litellm/model-guard`, `app-host-scripts/sk-run`, `host-scripts/review-server`).
    """
    return rel.endswith(CODE_SUFFIX) or first_line.startswith("#!")


def mask(text):
    """Keep the shape, lose the value: eight characters at most, the rest as dots."""
    text = text.strip()
    return (text[:8] + "…" + str(len(text)) + " chars") if len(text) > 9 else text


def match_line(line, rules, where):
    """Every rule that fires on one line, after its own verifier has had a look."""
    out = []
    for label, pattern, verify in rules:
        for found in pattern.finditer(line):
            if verify is None or verify(found, line, where):
                out.append((label, found))
                break
    return out


def walk(root, honour_ignore):
    for here, dirs, files in os.walk(root):
        base = os.path.relpath(here, root).replace(os.sep, "/")
        base = "" if base == "." else base + "/"
        dirs[:] = sorted(d for d in dirs
                         if d not in SKIP_DIRS and (base + d) not in SKIP_RELDIRS)
        for name in sorted(files):
            path = os.path.join(here, name)
            rel = base + name
            if name.endswith(SKIP_SUFFIX):
                continue
            if honour_ignore and NEVER_COMMITTED.search("/" + rel):
                continue
            yield path, rel


def scan_text(rel, text, rules):
    """Every hit in one file's text - the per-file half of `scan`, so the self-test can run the real one."""
    hits = []
    lines = text.split("\n")
    where = Where(rel, code_file(rel, lines[0] if lines else ""))
    where.doc_lines = documentation_lines(text, where.is_code)
    for number, line in enumerate(lines, 1):
        if len(line) > 4000:                           # a minified bundle is not prose; skip the line
            continue
        where.number = number
        for label, found in match_line(line, rules, where):
            hits.append((rel, number, label, mask(found.group(0))))
    return hits


def scan(root, rules, honour_ignore, max_bytes, domain=None):
    """`domain(rel)` says whether a rule set may read this file at all - see `prompt_facing`."""
    hits = []
    for path, rel in walk(root, honour_ignore):
        if domain is not None and not domain(rel):
            continue
        try:
            if os.path.getsize(path) > max_bytes:
                continue
            text = io.open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        hits.extend(scan_text(rel, text, rules))
    return hits


def unscanned_prompt_shapes(root, honour_ignore):
    """Paths that look like a prompt and are not in `PROMPT_PATHS` - the allowlist's one blind spot."""
    return [rel for _path, rel in walk(root, honour_ignore)
            if not prompt_facing(rel)
            and any(fnmatch.fnmatch(rel, shape) for shape in PROMPT_SHAPES)]


def report(title, hits, limit):
    print("=== %s: %d" % (title, len(hits)))
    seen = {}
    for rel, number, label, excerpt in hits:
        seen.setdefault(label, []).append((rel, number, excerpt))
    for label in sorted(seen, key=lambda k: -len(seen[k])):
        rows = seen[label]
        print("  %-22s %4d  e.g. %s:%d  %s" % (label, len(rows), rows[0][0], rows[0][1], rows[0][2]))
        for rel, number, excerpt in rows[1:limit]:
            print("  %-22s       %s:%d  %s" % ("", rel, number, excerpt))
        if len(rows) > limit:
            print("  %-22s       … and %d more" % ("", len(rows) - limit))
    return len(hits)


# --------------------------------------------------------------------------- self-test


def _(*parts):
    """Build a fixture string at run time.

    A literal provider key in this file would be reported by this file, which is exactly the trap
    `.gitignore` documents for `rig/.*probe*`. Joining the pieces here keeps every fixture out of its
    own pattern's way while leaving the assembled string byte-identical to the real shape.
    """
    return "".join(parts)


# (rule set, label, must it fire, path the line came from, the line)
CASES = [
    # --- provider keys: the shapes that are real, and the prose that only looks like them.
    (SECRET, "openai-style key", True, "litellm/llm-verify",
     'KEY = "' + _("sk-", "Ab3dEfGh12JkLmNoPqRsTuVwXyZ0123456789abcdEFGH") + '"'),   # rig-sec-30
    (SECRET, "openai-style key", True, "quickstart/.env",
     "OPENAI_API_KEY=" + _("sk-", "proj-9xQ2mZ_kLp4RtY7vB1nC3dF6gH8jK0sW-aE5uI")),
    (SECRET, "openai-style key", True, "notes.md",
     "router key " + _("sk-", "or-v1-", "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")),
    (SECRET, "openai-style key", False, "docs/TASKS/done/rig-host-68.md",
     "id: rig-host-68-a-worktree-key-sk-run-validates-and-then-ignores"),
    (SECRET, "openai-style key", False, "docs/TASKS/proposed/x.md",
     "rig-host-2026-09-14-sk-run-install-for-an-application-runs-npm-ci-in-an-empty-directory"),
    (SECRET, "nvidia key", True, "keys.txt", _("nvapi-", "7hQ2mZkLp4RtY7vB1nC3dF6gH8jK0sW2aE5uI9oP")),
    (SECRET, "nvidia key", False, "notes.md", "see " + _("nvapi-", "not-a-real-key-just-plain-words")),
    (SECRET, "groq key", True, "keys.txt", _("gsk_", "9xQ2mZkLp4RtY7vB1nC3dF6gH8jK0sW2aE5uI")),
    (SECRET, "google key", True, "keys.txt",
     _("AIza", "SyB1nC3dF6gH8jK0sW2aE5uI9oP7hQ2mZkLp4R")),
    (SECRET, "huggingface token", True, "keys.txt", _("hf_", "QzKlPmNbVcXsWaEdRfTgYhUjIkOlPq")),
    (SECRET, "telegram bot token", True, "bridge/state.json",
     '"token": "' + _("7412398765", ":", "AAH9xQ2mZkLp4RtY7vB1nC3dF6gH8jK0sW2") + '"'),
    (SECRET, "telegram bot token", False, "log.md",
     "row " + _("1757800000", ":", "a-very-long-slug-of-plain-english-words-here")),
    (SECRET, "private key block", True, "id_sk", _("-----BEGIN ", "OPENSSH PRIVATE KEY-----")),
    # --- `name = value`: a value, and two names that only sit where a value would.
    (SECRET, "assigned secret", True, "log.md",
     "litellm.RateLimitError: Rate limit exceeded for "
     + _("api_key: ", "96dc463875cf1da50150d75b3e7a68ba5e9c5c5e")),
    (SECRET, "assigned secret", False, "litellm/model-health",
     "         when api_key = 'litellm_proxy_master_key' then 'bench'"),
    (SECRET, "assigned secret", False, "quickstart/.env.example",
     "OPENAI_API_KEY=your_api_key_goes_right_here_please"),
    # --- `.now`: this network's local TLD, and three languages' clock.
    (PRIVATE, "mdns name", True, "devtools-stacks/app-stacks/kontrl/docker-compose.yml",
     '      - "kontrl.now:host-gateway"'),
    (PRIVATE, "mdns name", True, "setup.md", "`kontrl.now` and `vicus.now` were entered by hand in pihole"),
    (PRIVATE, "mdns name", True, "log.md", "the same one a human sees at kontrl.now. That is the shape"),
    (PRIVATE, "mdns name", True, "log.md", "`create_app` returned `http://demo-lab.now`, the PHP page"),
    (PRIVATE, "mdns name", True, "setup.md", 'the agent went through `curl -H "Host: demo-lab.now"`'),
    (PRIVATE, "mdns name", True, "app-host-scripts/sk-run",
     '  echo "      traefik.http.routers.$name.rule: Host(\\"$name.now\\")"'),
    (PRIVATE, "mdns name", True, "app-host-scripts/sk-traefik-route.py",
     '            "rule": "Host(`%s`) || Host(`%s.now`)" % (local_name, name),'),
    (PRIVATE, "mdns name", True, "skills/self-infrastructure/SKILL.md",
     "| DNS — `kontrl.demo.local`, `pihole.home.local` | LXC pihole |"),
    (PRIVATE, "mdns name", False, "litellm/litellm-reload", "    if not args.now and since < MIN_GAP:"),
    (PRIVATE, "mdns name", False, "litellm/model-prune",
     "    stamp = datetime.datetime.now().strftime(\"%Y%m%d-%H%M\")"),
    (PRIVATE, "mdns name", False, "rig/piejs-headless-demo.html", "  const t0 = performance.now();"),
    (PRIVATE, "mdns name", False, "rig/panel.js", "  const started = Date.now()"),
    (PRIVATE, "mdns name", False, "docs/TASKS/rig-split-69.md",
     "its mDNS detector matching `args.now` in `litellm/litellm-reload`"),
    (PRIVATE, "mdns name", False, "rig/registry-v2.py", "    if cfg.now:"),
    # --- addresses: one person, and four things that merely have an `@` in them.
    (PRIVATE, "operator mail", True, "keys.md", _("a.person", "@", "expoplatform.com")),
    (PRIVATE, "operator mail", False, "rig/messenger.py",
     'unit = "' + _("rig-notify", "@", "rig-notify-drill.service") + '.service"'),
    (PRIVATE, "operator mail", False, "tests/conftest.py", 'USER = "' + _("tests", "@", "example.com") + '"'),
    (PRIVATE, "operator mail", False, "README.md", "git clone " + _("git", "@", "github.com") + ":owner/repo.git"),
    (PRIVATE, "operator mail", False, "CONTRIBUTING.md", _("noreply", "@", "anthropic.com")),
    (PRIVATE, "operator mail", False, "rig/install.py", 'USER = "' + _("oh-provision", "@", "rig.local") + '"'),
    # --- the rest of the private set, so a tightening elsewhere cannot quietly turn one off.
    (PRIVATE, "this network", True, "setup.md", "curl http://192.168.1.247/"),
    (PRIVATE, "container id", True, "setup.md", "the gateway lives on LXC 104"),
    (PRIVATE, "pct call", True, "log.md", "pct exec 105 -- systemctl status rig"),
    (PRIVATE, "pct call", True, "SETUP-NEW-RIG.md",
     "  `pct exec 109 -- apt-get -o Dpkg::Options::=--force-confold dist-upgrade -y`, when no conversation"),
    (PRIVATE, "pct call", False, "devtools-stacks/host-scripts/litellm-usage-push",
     "pct exec \"$SRC_CT\" -- bash -lc 'set -a; . /etc/litellm/.env; set +a; /usr/local/bin/model-usage-json'"),
    (PRIVATE, "pct call", False, "devtools-stacks/host-scripts/litellm-usage-push",
     'if ! pct push "$DST_CT" "$TMP" "$DEST" >/dev/null 2>&1; then'),
    (PRIVATE, "pct call", False, "rig/setup-template.sh", "pct exec <id> -- true"),
    (PRIVATE, "hypervisor path", True, "log.md", "the mirror at /mnt/mega/free-llm-studio"),
    (PRIVATE, "room uuid", True, "state.json", '"room": "9f2c41ab-7d3e-4b21-8c06-5ea1d7b94f30"'),
    (PRIVATE, "room uuid", False, "docs/api.md", "example id 00000000-0000-0000-0000-000000000000"),
    # --- the language rule's *pattern*, pinned on its own, exactly as `rig-i18n-28` left it. The domain
    # it now runs over is pinned separately, end to end, in LANG_CASES - a change to one must not be able
    # to look like a change to the other.
    (LANGDIR, "hardcoded answer-language", True, "bridge.py", _("Далі пиши їх ", "українською: ...")),
    (LANGDIR, "hardcoded answer-language", True, "SKILL.md", _("Answer in ", "Ukrainian.")),
    (LANGDIR, "hardcoded answer-language", False, "litellm/model-advise",
     "Answer in the language of this prompt, briefly"),
]


# (must it fire, path, the whole file) - run through `prompt_facing` and then the real per-file scan,
# because `rig-audit-70`'s finding was not about a line: it was about which files a rule may read.
LANG_CASES = [
    # --- it still fires where a model is actually being addressed.
    (True, "devtools-stacks/etc-openhands/system-suffix.md",
     "# Rules\n\n" + _("Answer in ", "Ukrainian") + " unless told otherwise.\n"),
    (True, "devtools-stacks/openhands/skills/language-consistency/SKILL.md",
     "---\nname: language-consistency\n---\n\n" + _("Відповідай ", "українською") + ".\n"),
    (True, "devtools-stacks/oh-subagents/planner.md",
     "---\nname: planner\n---\n\n" + _("Respond in ", "English") + ", always.\n"),
    (True, "claude-commands/rig-scan.md",
     "# rig-scan\n\n" + _("Reply in ", "Ukrainian") + " when reporting the verdict.\n"),
    (True, "devtools-stacks/litellm/model-advise", "#!/usr/bin/env python3\n"
     'PROMPT = "' + _("Answer in ", "Ukrainian") + ', briefly"\n'),
    # --- and in a prompt-building program, where the injection actually was: a string it uses.
    (True, "devtools-stacks/studio-bridge/bridge.py",
     "def nudge(text):\n    return text + \" " + _("Далі пиши їх ", "українською") + ".\"\n"),
    # --- the same sentence, one line higher, explaining itself: a docstring is not a prompt.
    (False, "devtools-stacks/studio-bridge/bridge.py",
     "def nudge(text):\n    \"\"\"rig-i18n-28 removed the line that told every model to "
     + _("answer in ", "Ukrainian") + ".\"\"\"\n    return text\n"),
    (False, "devtools-stacks/host-scripts/review-server",
     "#!/usr/bin/env python3\ndef brief_language():\n"
     "    \"\"\"The language line a dispatched brief carries.\n\n"
     "    `rig-i18n-28` removed a literal that told every model to " + _("answer in ", "Ukrainian")
     + ", mid-conversation.\n    \"\"\"\n    return \"\"\n"),
    (False, "devtools-stacks/host-scripts/oh-suffix-patch.py",
     "#!/usr/bin/env python3\n# the suffix used to " + _("answer in ", "Ukrainian") + " by default\n"),
    # --- and the records, which is what all twenty of the 2026-09-14 hits were.
    (False, "log.md", '3. **"' + _("Reply in ", "Ukrainian") + '" never said "not Russian".**\n'),
    (False, "setup.md", "**Write the rule in the target language.** \"" + _("Reply in ", "Ukrainian")
     + "\" written in English,\n"),
    (False, "docs/TASKS/done/rig-i18n-28-a-language-nobody-chose.md",
     "  - \"the suffix carried `" + _("Далі пиши їх ", "українською") + "` verbatim\"\n"),
    (False, "plans/monetization-kontrl-vicus-transcript.md",
     _("переклади план ", "українською") + ", і " + _("відповідай ", "українською") + "\n"),
    (False, "SETUP-NEW-RIG.uk.md", _("пиши команди ", "українською") + " - приклад з журналу\n"),
    # --- the detector's own sources, its installer, and the traffic it captured.
    (False, "rig/publish-audit.py",
     "# the shape of `nudge_language()` (\"" + _("Далі пиши їх ", "українською") + "\")\n"),
    (False, "rig/publish-audit-language-directive-rule.py",
     "PAYLOAD = '''" + _("Далі пиши їх ", "українською") + "'''\n"),
    (False, "devtools-stacks/litellm/requests/github_copilot-1789397319.result.json",
     '{"content": "I will ' + _("answer in ", "Ukrainian") + '."}\n'),
]


# Which file is source and which is prose decides a bare `<label>.now`, and half this rig's programs
# have no extension at all - so the shebang half of that decision gets its own cases.
KIND_CASES = [
    (True, "litellm/model-guard", "#!/usr/bin/env python3"),
    (True, "app-host-scripts/sk-run", "#!/bin/bash"),
    (True, "rig/registry-v2.py", "import os"),
    (True, "rig/panel.js", "const x = 1"),
    (False, "log.md", "# The day the gateway stopped"),
    (False, "devtools-stacks/app-stacks/kontrl/docker-compose.yml", "services:"),
    (False, "docs/core/manifest.json", "{"),
]


def language_hits(rel, text):
    """The language rule end to end: the files it may read, then the lines of one of them."""
    return scan_text(rel, text, LANGDIR) if prompt_facing(rel) else []


def self_test():
    bad = 0
    for want, path, text in LANG_CASES:
        got = bool(language_hits(path, text))
        if got != want:
            bad += 1
            print("  FAIL  %-22s expected %s, got %s\n        %s: %s"
                  % ("language domain", "a hit" if want else "no hit", "a hit" if got else "no hit",
                     path, text.replace("\n", "⏎")))
    for want, path, first_line in KIND_CASES:
        got = code_file(path, first_line)
        if got != want:
            bad += 1
            print("  FAIL  %-22s expected %s\n        %s: %s"
                  % ("code_file", "source" if want else "prose", path, first_line))
    for rules, label, want, path, line in CASES:
        where = Where(path, code_file(path, line))
        got = label in [name for name, _found in match_line(line, rules, where)]
        if got != want:
            bad += 1
            print("  FAIL  %-22s expected %s, got %s\n        %s: %s"
                  % (label, "a hit" if want else "no hit", "a hit" if got else "no hit", path, line))
    print("=== self-test: %d cases, %d failed" % (len(CASES) + len(KIND_CASES) + len(LANG_CASES), bad))
    return bad


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--side", choices=("core", "rig"), default="core",
                        help="core refuses private references too; rig expects them")
    parser.add_argument("--all-files", action="store_true",
                        help="scan even what a .gitignore would keep out - use to inspect a live tree")
    parser.add_argument("--limit", type=int, default=6, help="how many examples per pattern")
    parser.add_argument("--max-bytes", type=int, default=2_000_000)
    parser.add_argument("--self-test", action="store_true",
                        help="run the fixture table instead of a tree: must-match and must-not-match")
    args = parser.parse_args()

    if args.self_test:
        return 1 if self_test() else 0

    root = os.path.abspath(args.root)
    print("scanning %s as the %s side%s"
          % (root, args.side, ", including files a .gitignore would exclude" if args.all_files else ""))

    secrets = scan(root, SECRET, not args.all_files, args.max_bytes)
    bad = report("secrets", secrets, args.limit)
    # Blocks either side, like a secret - a hardcoded language default is not expected on the rig
    # side any more than on the core one (rig-i18n-28) - but only over the files a model reads
    # (rig-audit-70: tree-wide, this rule scored 20 hits and no true positive).
    bad += report("hardcoded language directives",
                  scan(root, LANGDIR, not args.all_files, args.max_bytes, domain=prompt_facing),
                  args.limit)
    unscanned = unscanned_prompt_shapes(root, not args.all_files)
    if unscanned:
        print("=== prompt-shaped paths not scanned for language directives: %d (not counted - add them "
              "to PROMPT_PATHS, or record why they are not prompts)" % len(unscanned))
        for rel in unscanned[:args.limit]:
            print("  %-22s       %s" % ("", rel))
        if len(unscanned) > args.limit:
            print("  %-22s       … and %d more" % ("", len(unscanned) - args.limit))
    if args.side == "core":
        bad += report("private references", scan(root, PRIVATE, not args.all_files, args.max_bytes),
                      args.limit)
    else:
        private = scan(root, PRIVATE, not args.all_files, args.max_bytes)
        print("=== private references: %d (expected on the rig side, not counted against it)"
              % len(private))

    print("=== verdict: %s" % ("SAFE to publish" if bad == 0 else "%d findings block publication" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
