#!/usr/bin/env python3
"""pwselect - which Playwright projects of a node project's own config the rig runs, and how (the builtin:node runner's e2e, toolchain packs
design 2026-10-25 2.2 and D7). ONE reader for both runners: sk-run's component e2e (a room's tree) and proj-test's e2e suites (a slot).

    pwselect.py <tree> [<config path inside the tree>]

prints `cfg <path>` (the config, found when not given: the shallowest `playwright.config.*` within 4 levels, no node_modules), then `script`
(the root package.json's `test:e2e` ends in `playwright test`: the project's own script runs, the extra arguments land on that last step) or
`config` (`playwright test --config <path>`), then `project <name>` (desktop) / `skip <name>` (mobile) lines, or `implicit` (a config with no
`projects`); or `error <why>` and nothing after it. A project is MOBILE when its name says so (`mobile`, `phone`, `tablet` - the words
checkplan.is_mobile_name holds, a test pins them equal), when it sets `isMobile: true` or `hasTouch: true`, or when it uses a device
descriptor that is not a `Desktop ...` one. Stdlib only.
"""
import json
import os
import re
import sys

MOBILE_WORDS = re.compile(r"mobile|phone|tablet", re.I)
CONFIG = re.compile(r"^playwright\.config\..+$")
MAX_DEPTH = 4


def find_config(root):
    """The shallowest `playwright.config.*` of the tree (relative path, `/`), "" when there is none within MAX_DEPTH levels."""
    found = []
    for here, dirs, names in os.walk(root):
        rel = os.path.relpath(here, root)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = sorted(d for d in dirs if d != "node_modules" and depth < MAX_DEPTH - 1)
        for name in names:
            if CONFIG.match(name):
                path = name if rel == "." else os.path.join(rel, name).replace(os.sep, "/")
                found.append((path.count("/"), path))
    return sorted(found)[0][1] if found else ""


def strip(text):
    out, i, quote = [], 0, ""
    while i < len(text):
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == "\\":
                out.append(text[i + 1:i + 2])
                i += 1
            elif ch == quote:
                quote = ""
        elif ch in "'\"`":
            quote = ch
            out.append(ch)
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = len(text) if j < 0 else j - 1
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = len(text) if j < 0 else j + 1
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def objects(text, start):
    """The top-level {...} texts of the array that opens at text[start] == '['."""
    objs, depth, cur, quote, i = [], 0, None, "", start
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = ""
        elif ch in "'\"`":
            quote = ch
        elif ch in "[{(":
            depth += 1
            if ch == "{" and depth == 2:
                cur = i
        elif ch in "]})":
            if ch == "}" and depth == 2 and cur is not None:
                objs.append(text[cur:i + 1])
                cur = None
            depth -= 1
            if depth == 0:
                break
        i += 1
    return objs


def mobile_marks(text):
    if re.search(r"\b(?:isMobile|hasTouch)\s*:\s*true\b", text):
        return True
    return any(not d.startswith("Desktop") for _q, d in re.findall(r"devices\s*\[\s*(['\"])(.+?)\1\s*\]", text))


def select(root, cfg=""):
    """The lines described in the module's docstring."""
    cfg = cfg or find_config(root)
    if not cfg:
        return ["error the project has no Playwright config (playwright.config.* within %d directories of the tree's root), so there is no "
                "browser suite to run" % (MAX_DEPTH - 1)]
    try:
        with open(os.path.join(root, cfg), encoding="utf-8", errors="replace") as handle:
            text = strip(handle.read())
    except OSError as exc:
        return ["error cannot read %s: %s" % (cfg, exc)]
    out = ["cfg " + cfg]
    try:
        with open(os.path.join(root, "package.json"), encoding="utf-8") as handle:
            scripts = json.load(handle).get("scripts") or {}
    except (OSError, ValueError, AttributeError):
        scripts = {}
    last = re.split(r"&&|;", str(scripts.get("test:e2e", "")))[-1].strip()
    out.append("script" if re.match(r"(npx\s+)?playwright\s+test\b", last) else "config")
    found = re.search(r"\bprojects\s*:\s*\[", text)
    if not found:
        return out + (["error %s declares no projects and its settings are mobile ones" % cfg] if mobile_marks(text) else ["implicit"])
    picked = 0
    for obj in objects(text, found.end() - 1):
        name = re.search(r"\bname\s*:\s*(['\"`])([^'\"`]+)\1", obj)
        if not name:
            return out + ["error a project of %s has no literal name, so it cannot be selected" % cfg]
        name = name.group(2)
        if MOBILE_WORDS.search(name) or mobile_marks(obj):
            out.append("skip " + name)
        elif not re.match(r"^[A-Za-z0-9._-]+$", name):
            return out + ["error project name '%s' cannot be passed safely" % name[:40]]
        else:
            out.append("project " + name)
            picked += 1
    if not picked:
        out.append("error every project of %s is a mobile one (or none is declared): nothing desktop to run" % cfg)
    return out


def main(argv):
    if not argv or len(argv) > 2:
        print(__doc__, file=sys.stderr)
        return 2
    print("\n".join(select(argv[0], argv[1] if len(argv) > 1 else "")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
