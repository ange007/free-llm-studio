#!/usr/bin/env python3
"""Give `rig/publish-audit.py` a rule for a hardcoded natural-language directive in a prompt-facing file.

`rig-i18n-28` found three real instances of this exact class before this rule existed, and none of them
would have tripped `publish-audit.py`'s `SECRET` or `PRIVATE` patterns because neither is about prose:
`bridge.py`'s old `nudge_language()` injecting `"Далі пиши їх українською: ..."` into a live conversation
(fixed 2026-09-12), `system-suffix.md`'s pre-fix baked `**uk**` literal (fixed 2026-09-13), and
`language-consistency/SKILL.md`'s "currently Ukrainian" claim (fixed 2026-09-12). The tool that is
supposed to keep this boundary — "would this be safe to publish" — had no pattern for "this file tells a
model what language to answer in, unconditionally."

This patch adds a third finding class, `LANGDIR`, next to `SECRET` and `PRIVATE`:

* Narrow by design. It matches an instruction *verb* ("answer in", "respond in", "пиши", "відповідай",
  and a short list of synonyms) followed — within a couple of words, to allow for a pronoun the way
  `bridge.py`'s old text had one ("пиши **їх** українською") — by a specific language name. It does not
  match every sentence that names a language: `litellm/model-advise`'s "Answer in the language of this
  prompt, briefly" does not match, because the word after "in" is "the", not a language name, and no
  language name appears in the next couple of words either.
* Counted like `SECRET`, not like `PRIVATE`: it blocks a commit on both `--side core` and `--side rig`,
  because a hardcoded language default is exactly as wrong on the rig side as on the core side — that is
  the whole finding `rig-i18n-28` was filed over. `PRIVATE` is expected on the rig side; this is not.

Three edits to `rig/publish-audit.py`, all anchored on exact text:

1. The module docstring: "two classes" becomes "three", with a paragraph for the new one.
2. A new `LANGDIR` list, same shape as `SECRET`/`PRIVATE`, placed after `PRIVATE`.
3. `main()` gains an unconditional `report("hardcoded language directives", ...)` alongside `secrets`.

`ast.parse` validates the patched file before it replaces the original. `.bak-<slug>` sits beside the
changed file, and the write is `os.replace` after `fsync`.

    python3 rig/publish-audit-language-directive-rule.py [publish-audit.py-path]

Defaults to `rig/publish-audit.py` at the repository root (this file's own directory).

Verification (not part of this script — see the companion note in the task file): the new rule was run
against a reconstructed fixture of `bridge.py`'s pre-fix `nudge_language()` injection text and fired, and
against the current, fixed `nudge_language()` injection text (`bridge.py:5000-5002`, "arriving in a
different language from the one I write to you in" — no directive verb next to a language name) and did
not fire. The fixture is a `.scratch/` string, not a reverted copy of the real file.
"""
import ast
import io
import os
import sys

SLUG = "publish-audit-langdir"

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PATH = os.path.join(HERE, "publish-audit.py")

# --------------------------------------------------------------------------- 1. module docstring

DOC_OLD = '''Two classes of finding, and they are not the same kind of problem:

* **secret** - a value that grants access. One of these blocks a commit, whatever the repository. The
  patterns are the shapes our providers actually issue (`sk-`, `nvapi-`, `gsk_`, `AIza`, `hf_`, a Telegram
  bot token's `digits:base64`), plus anything that looks like a private key block.
* **private** - true but nobody else's business: this network's addresses, container ids, hypervisor
  paths, chat ids, room uuids, the operator's mail. These are expected in the rig repository and must be
  absent from the core one, so the scan takes the side as an argument rather than judging on its own.

It prints every hit with a file, a line number and a *masked* excerpt - the point is to locate a leak, not
to reproduce it, and this output goes into a task file.
"""'''
DOC_NEW = '''Three classes of finding, and they are not the same kind of problem:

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
  reference, this is not expected or acceptable on the rig side either.

It prints every hit with a file, a line number and a *masked* excerpt - the point is to locate a leak, not
to reproduce it, and this output goes into a task file.
"""'''
DOC_MARK = "**language directive**"

# --------------------------------------------------------------------------- 2. the LANGDIR list

LANGDIR_ANCHOR = (
    "]\n"
    "\n"
    'SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "dist", "build", ".pytest_cache"}'
)

LANGDIR_BLOCK = '''
# An instruction that tells a model what language to answer in, named outright rather than derived
# from `DEFAULT_LANG` or the request itself - the shape of `bridge.py`'s old `nudge_language()`
# ("Далі пиши їх українською"), `system-suffix.md`'s pre-fix baked `**uk**`, and `language-consistency/
# SKILL.md`'s "currently Ukrainian" claim (rig-i18n-28). Deliberately narrow: an instruction verb
# followed, within a word or two (to allow a pronoun in between, as in the example above), by a
# specific language name - not every sentence that mentions one. "Answer in the language of this
# prompt, briefly" (litellm/model-advise, correct and neutral) does not match: the token after "in"
# is "the", not a language name, and none of the following two tokens is either.
LANGDIR = [
    ("hardcoded answer-language", re.compile(
        r"(?i)\\b(?:answer\\s+in|respond\\s+in|reply\\s+in|write\\s+in|speak\\s+in|translate\\s+to|"
        r"пиши|пишіть|відповідай|відповідайте|перекажи|перекажіть|скажи|скажіть|говори|говоріть)\\b"
        r"(?:\\s+\\S+){0,2}?\\s+\\b(?:ukrainian|english|russian|german|french|spanish|polish|italian|"
        r"portuguese|dutch|chinese|japanese|korean|swedish|"
        r"українською|англійською|російською|німецькою|французькою|іспанською|польською|італійською)\\b"
    )),
]
'''

LANGDIR_NEW = (
    "]\n"
    + LANGDIR_BLOCK +
    "\n"
    'SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "dist", "build", ".pytest_cache"}'
)
LANGDIR_MARK = "LANGDIR = ["

# --------------------------------------------------------------------------- 3. main()

MAIN_OLD = (
    "    secrets = scan(root, SECRET, not args.all_files, args.max_bytes)\n"
    '    bad = report("secrets", secrets, args.limit)\n'
    '    if args.side == "core":'
)
MAIN_NEW = (
    "    secrets = scan(root, SECRET, not args.all_files, args.max_bytes)\n"
    '    bad = report("secrets", secrets, args.limit)\n'
    "    # Blocks either side, like a secret - a hardcoded language default is not expected on the rig\n"
    "    # side any more than on the core one (rig-i18n-28).\n"
    '    bad += report("hardcoded language directives",\n'
    "                  scan(root, LANGDIR, not args.all_files, args.max_bytes), args.limit)\n"
    '    if args.side == "core":'
)
MAIN_MARK = "hardcoded language directives"


def validate_py(body):
    try:
        ast.parse(body)
    except SyntaxError as error:
        return "would not parse - %s" % error
    return ""


def install_text(path, old, new, mark, validate=None):
    """One anchored replacement in a text file. `mark` present already means "nothing to do"."""
    try:
        body = io.open(path, encoding="utf-8").read()
    except OSError as error:
        print("  [!!] %s: %s" % (path, error))
        return False
    if mark in body:
        print("  [ok] %s: already installed (%s)" % (path, mark.splitlines()[0][:50]))
        return True
    found = body.count(old)
    if found != 1:
        print("  [!!] %s: %d places matching the anchor, wanted exactly 1" % (path, found))
        print("       anchor: %s" % old.splitlines()[0][:80])
        return False
    new_body = body.replace(old, new, 1)
    if validate:
        problem = validate(new_body)
        if problem:
            print("  [!!] %s: refused - %s" % (path, problem))
            return False
    keep = path + ".bak-" + SLUG
    if not os.path.exists(keep):
        with io.open(keep, "w", encoding="utf-8", newline="") as handle:
            handle.write(body)
    temporary = path + ".tmp-" + SLUG
    with io.open(temporary, "w", encoding="utf-8", newline="") as handle:
        handle.write(new_body)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        mode = os.stat(path).st_mode & 0o7777
    except OSError:
        mode = None
    os.replace(temporary, path)
    if mode is not None:
        try:
            os.chmod(path, mode)
        except OSError:
            pass
    print("  [->] %s: patched, backup at %s" % (path, keep))
    return True


def patch(path):
    ok1 = install_text(path, DOC_OLD, DOC_NEW, DOC_MARK, validate=validate_py)
    ok2 = install_text(path, LANGDIR_ANCHOR, LANGDIR_NEW, LANGDIR_MARK, validate=validate_py)
    ok3 = install_text(path, MAIN_OLD, MAIN_NEW, MAIN_MARK, validate=validate_py)
    return ok1 and ok2 and ok3


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PATH
    print("publish-audit.py: %s" % path)
    ok = patch(path)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
