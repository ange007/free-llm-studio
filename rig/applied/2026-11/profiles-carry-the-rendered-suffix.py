#!/usr/bin/env python3
"""`canvas-agent-profiles` copied the suffix *template* onto the profiles, placeholder and all.

`/etc/openhands/system-suffix.md` is not the text a room reads. It is a template: it carries
`{{DEFAULT_LANG_CLAUSE}}`, which `oh-suffix-patch.py` fills in from `DEFAULT_LANG` in `/etc/rig.conf`
on every push and then PATCHes into `/api/settings` (rig-i18n-28 — the clause is filled in fresh so a
value the panel changes later does not need a re-provision). Measured 2026-09-13: the disk file is
2 341 B with the marker still in it, `agent_settings.agent_context.system_message_suffix` is 2 615 B
with the marker replaced by the `uk` clause.

`canvas-agent-profiles` read the disk file. So the one run that exists to give a profile-started room
the language directive would have written `{{DEFAULT_LANG_CLAUSE}}` into all four profiles verbatim —
a literal placeholder in the system message of every GUI and panel conversation, and no default
language named at all.

Every other field in the same function is already copied from `/api/settings` — condenser,
verification, sub-agents, switch-llm, tool concurrency, disabled skills. This makes the suffix the
same: take the rendered value the settings layer holds, and keep the disk file as the fallback for
when settings has none, with the marker rendered rather than shipped. `oh-apply-config` runs
`oh-suffix-patch.py` (step 4b) before `canvas-agent-profiles` (step 4e), so on the ordinary path the
settings value is the freshly rendered one.

Idempotent: the new text is recognised and the file is left alone on a second run.
"""
import ast
import io
import os
import shutil
import sys

TARGET = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir,
                      "devtools-stacks", "host-scripts", "canvas-agent-profiles")
SLUG = "rendered-suffix"

OLD_CONST = '''BASE = "http://localhost:8000/api"
SUFFIX_FILE = "/etc/openhands/system-suffix.md"
'''

NEW_CONST = '''BASE = "http://localhost:8000/api"
SUFFIX_FILE = "/etc/openhands/system-suffix.md"
SUFFIX_PATCH = "/usr/local/lib/oh-suffix-patch.py"

# The disk file is a template, not the text a room reads: `{{DEFAULT_LANG_CLAUSE}}` is filled in from
# `DEFAULT_LANG` per push by `oh-suffix-patch.py` (rig-i18n-28). Writing the file onto a profile
# verbatim puts the literal placeholder into every GUI and panel conversation's system message.
SUFFIX_MARK = "{{DEFAULT_LANG_CLAUSE}}"


def render(text):
    """Fill in `SUFFIX_MARK` the way `oh-suffix-patch.py` does, by calling that renderer.

    Loaded rather than copied so the clause has one wording on this host. When the file is not there
    (a host provisioned before it, or a source checkout), the marker is *removed* — an empty
    `DEFAULT_LANG` erases the clause, which is that renderer's own documented default, and is in any
    case better than a placeholder reaching the model.
    """
    try:
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("_ohsuffix", SUFFIX_PATCH)
        spec = importlib.util.spec_from_loader("_ohsuffix", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module.render(text)
    except Exception:                                              # noqa: BLE001
        return text.replace(SUFFIX_MARK, "")
'''

OLD_READ = '''    try:
        suffix = open(SUFFIX_FILE, encoding="utf-8").read().strip()
    except OSError:
        suffix = ctx.get("system_message_suffix") or None
'''

NEW_READ = '''    # Settings first, disk second, and that is the opposite of what this read used to do. Every other
    # field below is copied from `/api/settings`; the suffix held there is the same text with
    # `{{DEFAULT_LANG_CLAUSE}}` already filled in, so reading the raw file instead was the one place
    # this tool wrote a template where a rendered value belonged.
    suffix = (ctx.get("system_message_suffix") or "").strip() or None
    if not suffix:
        try:
            suffix = render(open(SUFFIX_FILE, encoding="utf-8").read()).strip() or None
        except OSError:
            suffix = None
'''


def main():
    path = os.path.normpath(TARGET)
    if not os.path.isfile(path):
        print("  [!!] not here: %s" % path)
        return 1
    text = io.open(path, encoding="utf-8").read()

    if SLUG_MARK in text:
        print("  [ok] canvas-agent-profiles already renders the suffix - left alone")
        return 0
    missing = [name for name, chunk in (("const", OLD_CONST), ("read", OLD_READ)) if chunk not in text]
    if missing:
        print("  [!!] the file does not look like the one this patch was written for (%s not found)"
              % ", ".join(missing))
        return 1

    new = text.replace(OLD_CONST, NEW_CONST).replace(OLD_READ, NEW_READ)
    try:
        ast.parse(new)
    except SyntaxError as error:
        print("  [!!] the patched file does not parse: %s" % error)
        return 1

    mode = os.stat(path).st_mode                                   # review-server lost its +x this way
    backup = path + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    tmp = path + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(new)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode & 0o7777)
    os.replace(tmp, path)
    print("  [->] canvas-agent-profiles now renders {{DEFAULT_LANG_CLAUSE}} and prefers the settings"
          " value (%d -> %d B, mode %o kept)" % (len(text), len(new), mode & 0o7777))
    return 0


# The sentinel that makes a second run a no-op. Named after the comment the patch inserts rather than
# after the patch, so a hand edit that keeps the behaviour also keeps the tool quiet.
SLUG_MARK = "Settings first, disk second"


if __name__ == "__main__":
    sys.exit(main())
