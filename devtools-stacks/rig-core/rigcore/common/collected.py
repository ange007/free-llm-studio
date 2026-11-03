"""`rigcore.common.collected` - the test path a project's runner WILL collect: ONE rule for every place the rig invents a test file.

Measured 2026-10-15: pie-js's vitest config includes `packages/*/src/**/*.test.ts`, and the scout's stage 0 (pie-js-30, pie-js-32) and
the splitter named `packages/core/src/__tests__/<name>.spec.ts`. The runner answered `No test files found`, so the rooms wrote tests that
never ran. The convention is derived from the project, never fixed:

  1. the runner's own config, when it has one: vitest `test.include` / `exclude`, jest `testMatch`, phpunit `<testsuite>` directories and
     suffix (`runner_rule`);
  2. else the dominant naming of the project's existing tests, in the package of the file the test is for (`convention_of`): the suffix
     (`.test` or `.spec`), the place (beside the source, `__tests__`, `tests`) and the extension.

The tree is read through `root`, the project's checkout on this host - the access `scout` and `split` already use. A listing is cached per
project head (`git rev-parse HEAD`). Host-safe: no network, nothing is written.
"""
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET

import rigcore.common.checkplan as _plan
import rigcore.common.packspec as _packspec

JS_EXTS = ("ts", "tsx", "js", "jsx", "mjs", "cjs", "mts", "cts")
TS_EXTS = ("ts", "tsx", "mts", "cts", "vue")
_TEST_FILE = re.compile(r"^(?P<stem>.+)\.(?P<kind>test|spec)\.(?P<ext>[cm]?[jt]sx?)$")
_TEST_DIRS = ("__tests__", "tests", "test")
_SKIP_DIRS = {"node_modules", "vendor", ".git", "dist", "build", "coverage", ".next", ".nuxt", ".svelte-kit", "storage", "docs"}
_MIN_EVIDENCE = 3                      # tests of one style that must exist, none of the other, before a path is called not collected
_WALK_CAP = 40000
_VITEST_DEFAULT = ["**/*.{test,spec}.{js,ts,jsx,tsx,mjs,cjs,mts,cts}"]
_JEST_DEFAULT = ["**/__tests__/**/*.{js,jsx,ts,tsx}", "**/*.{spec,test}.{js,jsx,ts,tsx}"]
_VITEST_CONFIGS = _packspec.VITEST_CONFIGS          # the one list (packspec: also what says a node project runs vitest)
_VITE_CONFIGS = tuple("vite.config." + e for e in ("ts", "mts", "js", "mjs", "cts", "cjs"))
_JEST_CONFIGS = tuple("jest.config." + e for e in ("ts", "js", "mjs", "cjs", "json"))
_PW_CONFIG = re.compile(r"(?:^|/)playwright\.config\.[cm]?[jt]s$")
_PW_SPEC = re.compile(r"\.(?:spec|test)\.[cm]?[jt]sx?$")        # Playwright's default testMatch
_MEMO = {}                             # (root, head) -> {"files": [...], other memo keys}; the head moves, the entry is dropped


# ------------------------------------------------------------------------------------------------------ reading the project


def _head(root):
    try:
        out = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root), "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=20)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _walk(root):
    found = []
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
        rel = os.path.relpath(base, root).replace(os.sep, "/")
        found.extend(names if rel == "." else ["%s/%s" % (rel, n) for n in names])
        if len(found) > _WALK_CAP:
            break
    return found


def _listing_at_head(root):
    """The cache entry of `root` at its head: its tracked files. Without a head (no git) the entry is not kept."""
    head = _head(root)
    key = (str(root), head)
    if head and key in _MEMO:
        return _MEMO[key]
    files = []
    if head:
        try:
            out = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root), "ls-files"],
                                 capture_output=True, text=True, timeout=60)
            files = out.stdout.splitlines() if out.returncode == 0 else []
        except (OSError, subprocess.SubprocessError):
            files = []
    entry = {"files": files or _walk(root)}
    if head:
        for stale in [k for k in _MEMO if k[0] == str(root)]:
            del _MEMO[stale]
        _MEMO[key] = entry
    return entry


def forget():
    """Drop every cached listing (a test's tree is rewritten under the same head)."""
    _MEMO.clear()


def _read_text(path, limit=300000):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return None


# ------------------------------------------------------------------------------------------------------ globs


def _alts(text):
    """`a,b{c,d},e` split at the commas outside braces."""
    parts, depth, cur = [], 0, ""
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    return parts + [cur]


def _close(text, start, opener, closer):
    depth = 0
    for i in range(start, len(text)):
        depth += text[i] == opener
        depth -= text[i] == closer
        if depth == 0:
            return i
    return -1


def _regex_of(pattern):
    out, i = [], 0
    while i < len(pattern):
        ch = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif ch in "?*+@!" and pattern[i + 1:i + 2] == "(" and _close(pattern, i + 1, "(", ")") > 0:
            end = _close(pattern, i + 1, "(", ")")
            body = "(?:%s)" % "|".join(_regex_of(a) for a in pattern[i + 2:end].split("|"))
            out.append(body + {"?": "?", "*": "*", "+": "+"}.get(ch, ""))
            i = end + 1
        elif ch == "*":
            out.append("[^/]*")
            i += 1
        elif ch == "?":
            out.append("[^/]")
            i += 1
        elif ch == "{" and _close(pattern, i, "{", "}") > 0:
            end = _close(pattern, i, "{", "}")
            out.append("(?:%s)" % "|".join(_regex_of(a) for a in _alts(pattern[i + 1:end])))
            i = end + 1
        elif ch == "[" and pattern.find("]", i + 1) > 0:
            end = pattern.find("]", i + 1)
            out.append(pattern[i:end + 1].replace("[!", "[^"))
            i = end + 1
        else:
            out.append(re.escape(ch))
            i += 1
    return "".join(out)


def glob_match(pattern, path):
    """Whether the glob `pattern` (`**`, `*`, `?`, `{a,b}`, `[abc]`, `?(x)`/`+(x|y)` groups) matches the relative `path`."""
    pattern = str(pattern).replace("\\", "/")
    while pattern.startswith("./"):
        pattern = pattern[2:]
    return re.match("^" + _regex_of(pattern) + "$", str(path)) is not None


# ------------------------------------------------------------------------------------------------------ the runner's own rule


def _uncommented(text):
    """`text` without its `//` and `/* */` comments - outside string literals: `'packages/*/src/**/*.test.ts'` holds a `/*` and a `*/`."""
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
            i = text.find("\n", i)
            i = len(text) if i < 0 else i - 1
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = len(text) if end < 0 else end + 1
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _block(text, key):
    """The text inside the `{...}` that follows `key:` (the first one), or None."""
    found = re.search(r"\b%s\s*:\s*\{" % key, text)
    if not found:
        return None
    end = _close(text, found.end() - 1, "{", "}")
    return text[found.end():end] if end > 0 else text[found.end():]


def _without(text, keys):
    for key in keys:
        found = re.search(r"\b%s\s*:\s*\{" % key, text)
        if found:
            end = _close(text, found.end() - 1, "{", "}")
            text = text[:found.start()] + (text[end + 1:] if end > 0 else "")
    return text


def _list(text, key):
    """The string literals of `key: [ ... ]` in `text`, or None when it is not there."""
    found = re.search(r"\b%s\s*:\s*\[(.*?)\]" % key, text, re.S)
    if not found:
        return None
    return [m[1] for m in re.findall(r"""(['"`])(.*?)\1""", found.group(1))]          # `.` stops at a line end: one literal per line


def _vitest_rule(name, text):
    body = _block(_uncommented(text), "test")
    if body is None:
        return None if name in _VITE_CONFIGS else {"kind": "vitest", "include": list(_VITEST_DEFAULT), "exclude": [], "declared": False}
    body = _without(body, ("coverage", "typecheck", "browser", "benchmark", "poolOptions", "server", "projects", "workspace"))
    include, exclude = _list(body, "include"), _list(body, "exclude")
    return {"kind": "vitest", "include": include if include is not None else list(_VITEST_DEFAULT),
            "exclude": exclude or [], "declared": include is not None}


_REEXPORT = re.compile(r"""\bexport\s*\{\s*default\s*\}\s*from\s*['"](\.{1,2}/[^'"]+)['"]""")
_ROOT_DIRNAME = re.compile(r"""\broot\s*:\s*(?:path\.)?(?:resolve|join)\(\s*__dirname\s*(?:,\s*['"]([^'"]*)['"]\s*)?\)|\broot\s*:\s*__dirname\b""")
_ROOT_TEXT = re.compile(r"""\broot\s*:\s*['"]([^'"]+)['"]""")


def _followed(root, here, name, text):
    """`(dir, name, text)` of the config a vitest config re-exports whole (`export { default } from './tests/vitest/vitest.config.vue3'`, one hop,
    inside the project), else of the config itself: the rule is in the file it names (efi-validation-errors-on-mount, 2026-10-26)."""
    found = _REEXPORT.search(_uncommented(text))
    if not found:
        return here, name, text
    rel = os.path.normpath(os.path.join(here, found.group(1))).replace(os.sep, "/")
    if rel.startswith(".."):
        return here, name, text
    for cand in [rel] + ["%s.%s" % (rel, ext) for ext in ("ts", "mts", "js", "mjs", "cts", "cjs")]:
        path = os.path.join(root, *cand.split("/"))
        got = _read_text(path) if os.path.isfile(path) else None
        if got is not None:
            folder = os.path.dirname(cand)
            return ("" if folder == "." else folder), os.path.basename(cand), got
    return here, name, text


def _vitest_root(text, here, cfg_dir):
    """The directory (project-relative) vitest resolves `include` against: the config's `root:` - `path.resolve(__dirname[, 'x'])` is the config's own
    directory (and `x` under it), a plain string is under the directory the runner starts in (`here`) - else `here`."""
    body = _uncommented(text)
    found = _ROOT_DIRNAME.search(body)
    if found:
        sub = found.group(1) or ""
        out = os.path.normpath(os.path.join(cfg_dir, sub)).replace(os.sep, "/") if (cfg_dir or sub) else ""
        return "" if out == "." else out
    found = _ROOT_TEXT.search(body)
    if found:
        out = os.path.normpath(os.path.join(here, found.group(1))).replace(os.sep, "/")
        return "" if out == "." else out
    return here


def _jest_rule(text, data=None):
    if data is not None:
        match, regex = data.get("testMatch"), data.get("testRegex")
    else:
        text = _uncommented(text)
        match, regex = _list(text, "testMatch"), re.search(r"\btestRegex\s*:", text)
    if regex:
        return {"kind": "jest", "unknown": True, "include": [], "exclude": [], "declared": True}
    return {"kind": "jest", "include": [str(g) for g in match] if match else list(_JEST_DEFAULT), "exclude": [],
            "declared": bool(match)}


def _package_rule(path):
    text = _read_text(path)
    try:
        data = json.loads(text or "")
    except ValueError:
        return None
    if isinstance(data.get("jest"), dict):
        return _jest_rule("", data["jest"])
    scripts = json.dumps(data.get("scripts") or {})
    blob = json.dumps({k: data.get(k) or {} for k in ("dependencies", "devDependencies")})
    if "vitest" in blob + scripts:
        return None                                  # vitest without its own config: its defaults, read below when no config is found
    if "jest" in blob + scripts:
        return _jest_rule("", {})
    return None


def _js_rule(root, rel_dir):
    """The nearest runner config at or above `rel_dir`: `{"kind", "dir", "source", "include", "exclude", "declared"[, "unknown"]}`, or None."""
    parts = [p for p in str(rel_dir).split("/") if p]
    for depth in range(len(parts), -1, -1):
        here = "/".join(parts[:depth])
        folder = os.path.join(root, *parts[:depth]) if depth else str(root)
        for name in _VITEST_CONFIGS + _VITE_CONFIGS + _JEST_CONFIGS:
            path = os.path.join(folder, name)
            text = _read_text(path) if os.path.isfile(path) else None
            if text is None:
                continue
            if name in _JEST_CONFIGS:
                try:
                    rule = _jest_rule("", json.loads(text)) if name.endswith(".json") else _jest_rule(text)
                except ValueError:
                    rule = None
            else:
                cfg_dir, cfg_name, text = _followed(root, here, name, text)
                rule = _vitest_rule(cfg_name, text)
                if rule:
                    return dict(rule, dir=_vitest_root(text, here, cfg_dir), source=(cfg_dir + "/" if cfg_dir else "") + cfg_name)
                continue
            if rule:
                return dict(rule, dir=here, source=(here + "/" if here else "") + name)
        path = os.path.join(folder, "package.json")
        rule = _package_rule(path) if os.path.isfile(path) else None
        if rule:
            return dict(rule, dir=here, source=(here + "/" if here else "") + "package.json")
    return None


def _php_rule(root, rel_dir):
    """The nearest phpunit.xml(.dist) at or above `rel_dir`: `{"kind": "phpunit", "dir", "source", "dirs": [(dir, suffix)], "files": [...]}`."""
    parts = [p for p in str(rel_dir).split("/") if p]
    for depth in range(len(parts), -1, -1):
        here = "/".join(parts[:depth])
        for name in ("phpunit.xml", "phpunit.xml.dist"):
            path = os.path.join(root, *parts[:depth], name) if depth else os.path.join(root, name)
            text = _read_text(path) if os.path.isfile(path) else None
            if text is None:
                continue
            dirs, files = [], []
            try:
                tree = ET.fromstring(text)
                nodes = [(n.tag, n.attrib, (n.text or "").strip()) for suite in tree.iter("testsuite") for n in suite.iter()
                         if n.tag in ("directory", "file")]
            except ET.ParseError:
                nodes = [("directory", {"suffix": (re.search(r'suffix="([^"]*)"', a) or [None, "Test.php"])[1]}, b)
                         for a, b in re.findall(r"<directory([^>]*)>([^<]+)</directory>", text)]
            for tag, attrs, value in nodes:
                value = os.path.normpath(value).replace(os.sep, "/")
                value = (here + "/" + value) if here else value
                if tag == "directory":
                    dirs.append((value.strip("/"), attrs.get("suffix", "Test.php")))
                else:
                    files.append(value)
            return {"kind": "phpunit", "dir": here, "source": (here + "/" if here else "") + name, "dirs": dirs, "files": files}
    return None


def runner_rule(root, near):
    """The rule the project's own runner config gives for tests near the file `near`, or None: `{"kind", "source", "include", "exclude"}` for
    vitest and jest, `{"kind": "phpunit", "dirs", "files"}` for phpunit."""
    folder = os.path.dirname(str(near).replace("\\", "/"))
    if str(near).endswith(".php"):
        return _php_rule(root, folder)
    return _js_rule(root, folder)


def _rule_says(rule, path):
    """True, False or None (the rule cannot tell) for `path` under `rule`."""
    if rule.get("unknown"):
        return None
    if rule["kind"] == "phpunit":
        if path in rule["files"]:
            return True
        return any(path.startswith(d + "/") and path.endswith(sfx) for d, sfx in rule["dirs"]) if rule["dirs"] or rule["files"] else None
    inside = path[len(rule["dir"]) + 1:] if rule["dir"] and path.startswith(rule["dir"] + "/") else path
    includes = [g for g in rule["include"] if not g.startswith("!")]
    excludes = rule["exclude"] + [g[1:] for g in rule["include"] if g.startswith("!")] + ["**/node_modules/**"]
    return any(glob_match(g, inside) for g in includes) and not any(glob_match(g, inside) for g in excludes)


def _rule_words(rule):
    if rule["kind"] == "phpunit":
        return "phpunit runs %s" % ", ".join("%s/*%s" % (d, s) for d, s in rule["dirs"][:4])
    return "%s %s%s" % (rule["kind"], "includes " if rule["kind"] == "vitest" else "matches ", " and ".join(rule["include"][:3]))


# ------------------------------------------------------------------------------------------------------ the dominant naming


def _package_of(root, near, files):
    """The directory of the nearest `package.json` / `composer.json` above `near` ("" = the project root)."""
    folder = os.path.dirname(str(near))
    marks = {os.path.dirname(f) for f in files if os.path.basename(f) in ("package.json", "composer.json") and f.count("/") <= 4}
    while folder and folder not in marks:
        folder = os.path.dirname(folder)
    return folder


def _style_of(path):
    """`(suffix, place, family)` of one JS test file: `test`|`spec`, `__tests__`|`tests`|`test`|`sibling`, `ts`|`js`."""
    found = _TEST_FILE.match(os.path.basename(path))
    if not found:
        return None
    parent = os.path.basename(os.path.dirname(path))
    return found.group("kind"), parent if parent in _TEST_DIRS else "sibling", "ts" if found.group("ext") in TS_EXTS else "js"


def _js_tests(files):
    return [f for f in files if _TEST_FILE.match(os.path.basename(f)) and not _skipped(f)]


def _skipped(path):
    return any(part in _SKIP_DIRS or part in ("e2e", "cypress") for part in path.split("/")[:-1])


def _top(counter, default):
    return max(sorted(counter), key=lambda k: counter[k]) if counter else default


def convention_of(root, near, rule=None):
    """The dominant style of the project's existing (collected) JS tests in the package of `near`, else in the whole project:
    `{"suffix", "place", "family", "count", "suffixes": {suffix: n}}`, or {} when the project has no test yet."""
    files = _listing_at_head(root)["files"]
    tests = _js_tests(files)
    pack = _package_of(root, near, files)
    mine = [t for t in tests if pack and t.startswith(pack + "/")] or tests
    if rule:
        mine = [t for t in mine if _rule_says(rule, t) is not False] or mine
    kinds = {"suffix": {}, "place": {}, "family": {}}
    suffixes, folders = {}, {}
    for path in mine:
        style = _style_of(path)
        home = os.path.dirname(path)
        home = os.path.dirname(home) if os.path.basename(home) in _TEST_DIRS else home
        folders[home] = folders.get(home, 0) + 1
        for key, value in zip(("suffix", "place", "family"), style):
            kinds[key][value] = kinds[key].get(value, 0) + 1
        suffixes[style[0]] = suffixes.get(style[0], 0) + 1
    if not mine:
        return {}
    return {"suffix": _top(kinds["suffix"], "spec"), "place": _top(kinds["place"], "__tests__"), "family": _top(kinds["family"], "ts"),
            "count": len(mine), "suffixes": suffixes, "package": pack, "folder": _top(folders, "")}


def _stem_of_test(path):
    base = os.path.basename(str(path))
    found = _TEST_FILE.match(base)
    if found:
        return found.group("stem")
    return re.sub(r"(Test)?\.php$", "", base) if base.endswith(".php") else os.path.splitext(base)[0]


# ------------------------------------------------------------------------------------------------------ the answers


def playwright_config_for(root, path):
    """The `playwright.config.*` (relative to `root`) whose `testDir` holds the spec `path`, or "". A `__tests__` folder is vitest's
    (Playwright loading one aborts the run), so it is never claimed. The nearest config wins; no `testDir` means the config's own folder."""
    path = str(path or "").replace("\\", "/")
    if not _PW_SPEC.search(path) or "__tests__" in path.split("/")[:-1]:
        return ""
    best = ("", -1)
    for cfg, folder in playwright_dirs(root):
        if (not folder or path.startswith(folder + "/")) and len(folder) > best[1]:
            best = (cfg, len(folder))
    return best[0]


def playwright_dirs(root):
    """`[(config, testDir folder)]` of every `playwright.config.*` of the tree, the folder relative to `root` ("" when the config's testDir is the root)."""
    out = []
    for cfg in (f for f in _listing_at_head(root)["files"] if _PW_CONFIG.search(f)):
        text = _read_text(os.path.join(str(root), cfg))
        found = re.search(r"\btestDir\s*:\s*(['\"])(.*?)\1", _uncommented(text or ""))
        folder = os.path.normpath(os.path.join(os.path.dirname(cfg), found.group(2) if found else ".")).replace(os.sep, "/")
        out.append((cfg, "" if folder == "." else folder))
    return out


def e2e_home(root, path):
    """The path an e2e spec `path` must have to be collected, or "" when it is not an e2e spec that falls outside every Playwright testDir of a project that
    has one (a spec in an `e2e` folder, collected by no config: it names a directory the runner never reads). The place: the testDir that shares the
    longest leading path with it, the file name kept."""
    path = str(path or "").replace("\\", "/")
    if not _PW_SPEC.search(path) or "e2e" not in path.split("/")[:-1] or "__tests__" in path.split("/")[:-1] or playwright_config_for(root, path):
        return ""
    dirs = [folder for _cfg, folder in playwright_dirs(root) if folder]
    if not dirs:
        return ""
    shared = lambda folder: len(os.path.commonprefix([folder.split("/"), path.split("/")]))      # noqa: E731
    return "%s/%s" % (max(dirs, key=lambda folder: (shared(folder), -len(folder))), os.path.basename(path))


def e2e_why(root, path):
    """The sentence saying an e2e spec `path` sits outside every Playwright testDir of the project (`e2e_home`), or "". The one judgement of an e2e spec's place:
    a spec run by Playwright is judged by this and never by the unit runner's include (`taskready.path_findings`)."""
    if not e2e_home(root, path):
        return ""
    return "no Playwright config's testDir holds it (%s)" % ", ".join(sorted({f for _c, f in playwright_dirs(root) if f})[:3])


def collected_by_runner(root, path):
    """`(verdict, why)`: True when the project's runner collects the test file `path`, False when it does not, None when the project says
    nothing either way (no config and no evidence). `why` names the rule - the config's globs, or the dominant naming it has."""
    path = str(path or "").replace("\\", "/")
    if not root or not os.path.isdir(str(root)) or not path:
        return None, ""
    ext = path.rsplit(".", 1)[-1]
    if ext != "php" and ext not in JS_EXTS:
        return None, ""
    cfg = playwright_config_for(root, path)
    if cfg:
        return True, "playwright collects it (%s)" % cfg            # its own runner, not vitest's globs: an e2e spec is no unit test
    why = e2e_why(root, path)
    if why:
        return False, why
    rule = runner_rule(root, path)
    if rule:
        verdict = _rule_says(rule, path)
        return verdict, "%s (%s)" % (_rule_words(rule), rule["source"]) if verdict is False else ""
    if ext == "php":
        tests = [f for f in _listing_at_head(root)["files"] if f.endswith("Test.php") and f.startswith("tests/")]
        if len(tests) >= _MIN_EVIDENCE and not path.endswith("Test.php"):
            return False, "the project's %d existing tests all end in Test.php" % len(tests)
        return None, ""
    style = _style_of(path)
    if not style:
        return None, ""
    seen = convention_of(root, path)
    others = sum(n for k, n in (seen.get("suffixes") or {}).items() if k != style[0])
    if seen and style[0] not in seen["suffixes"] and others >= _MIN_EVIDENCE:
        return False, "the project's %d existing tests are all named *.%s.*" % (others, "/".join(sorted(seen["suffixes"])))
    return None, ""


def _names_for(seen):
    """Candidate (suffix, place) pairs, most likely first: the dominant naming, then every other the runner could be told."""
    suffixes = [seen["suffix"]] if seen.get("suffix") else []
    suffixes += [s for s in ("spec", "test") if s not in suffixes]
    places = [seen["place"]] if seen.get("place") else []
    places += [p for p in ("__tests__", "sibling", "tests", "test") if p not in places]
    return [(s, p) for p in places for s in suffixes]


def _default_js(project, near, name, ext):
    folder = os.path.dirname(str(near))
    return "/".join(p for p in (folder, "" if folder.endswith("__tests__") else "__tests__", "%s.spec.%s" % (name, ext)) if p)


def _default_php(project, name):
    return "tests/%s/%sTest.php" % ("Unit" if _plan.is_library(project) else "Feature", name)


def collected_spec_path(project, near_file, name, root="", kind="", ext=""):
    """A test path for `name` (a stem: `pie-js-32-x`, or the class stem `PosterGen`) that the runner of `project` WILL collect, for the
    source file `near_file` (or a spec already named, whose folder says where; "" for none). `root`: the project's checkout.
    `kind` ("js"|"php") and `ext` ("ts"|"js") say what to make when `near_file` does not. With no `root` (or a project that has no config and
    no test) it is the rig's own convention: `__tests__/<name>.spec.<ext>`, `tests/Unit|Feature/<Name>Test.php`."""
    near = str(near_file or "").replace("\\", "/")
    php = (kind == "php") if kind else near.endswith(".php")        # the caller who knows the kind says it; else the file does
    if php:
        return _collected_php(project, near, name, root)
    fixed = near.rsplit(".", 1)[-1] if near else ""
    if not root or not os.path.isdir(str(root)):
        return _default_js(project, near, name, ext or ("js" if fixed and fixed not in TS_EXTS else "ts"))
    rule = runner_rule(root, near or "x")
    seen = convention_of(root, near or "x", rule)
    tail = "ts" if (ext or ("ts" if fixed in TS_EXTS else "js" if fixed else seen.get("family") or "ts")) == "ts" else "js"
    if rule is None and not seen:
        return _default_js(project, near, name, tail)              # no config and no test to learn from: the rig's own convention
    folder = os.path.dirname(near) if near else seen.get("folder", "")       # no source named: where most of the project's tests live
    if near and os.path.basename(folder) in _TEST_DIRS:
        folder = os.path.dirname(folder)                      # a spec's own folder: the test sits beside the source it tests
    pack = seen.get("package") or _package_of(root, near, _listing_at_head(root)["files"])
    first = ""
    for suffix, place in _names_for(seen):
        where = {"sibling": folder, "__tests__": "%s/__tests__" % folder if folder else "__tests__",
                 "tests": "%s/tests" % pack if pack else "tests", "test": "%s/test" % pack if pack else "test"}[place]
        candidate = "%s/%s.%s.%s" % (where, name, suffix, tail) if where else "%s.%s.%s" % (name, suffix, tail)
        first = first or candidate
        if rule is not None and _rule_says(rule, candidate) is not False:
            return candidate                                   # the runner's own globs take it (or cannot say)
    return first                                               # no config: the dominant naming, the first candidate


def _collected_php(project, near, name, root):
    if not root or not os.path.isdir(str(root)):
        return _default_php(project, name)
    rule = _php_rule(root, "")
    want = "Feature" if os.path.isfile(os.path.join(str(root), "artisan")) else "Unit"
    default = "tests/%s/%sTest.php" % (want, name)
    suffix = "Test.php"
    if rule and rule["dirs"]:
        pick = next((d for d in rule["dirs"] if os.path.basename(d[0]) == want), rule["dirs"][0])
        suffix = pick[1] or suffix
        return "%s/%s%s" % (pick[0], name, suffix)
    tops = {}
    for f in _listing_at_head(root)["files"]:
        if f.endswith("Test.php") and f.startswith("tests/") and f.count("/") >= 2:
            top = "/".join(f.split("/")[:2])
            tops[top] = tops.get(top, 0) + 1
    if tops:
        pick = next((t for t in sorted(tops) if os.path.basename(t) == want), _top(tops, ""))
        return "%s/%sTest.php" % (pick, name)
    return default


def spec_problem(project, path, root):
    """"" when the runner would collect the test file `path` (or the project does not say), else the sentence for a validator:
    the rule that excludes it and the path the rig would name instead."""
    verdict, why = collected_by_runner(root, path)
    if verdict is not False:
        return ""
    better = e2e_home(root, path) or collected_spec_path(project, path, _stem_of_test(path), root)
    return "the project's test runner does not collect %s (%s)%s" % (path, why, "; name it %s" % better if better and better != path else "")


def rename_to_collected(project, path, root):
    """`path` when the runner collects it (or cannot say), else the path it would collect: same test, same stem, collected name."""
    if collected_by_runner(root, path)[0] is not False:
        return path
    return e2e_home(root, path) or collected_spec_path(project, path, _stem_of_test(path), root) or path


__all__ = ["JS_EXTS", "collected_by_runner", "e2e_home", "e2e_why", "playwright_config_for", "playwright_dirs", "collected_spec_path", "convention_of", "forget", "glob_match", "rename_to_collected",
           "runner_rule", "spec_problem"]
