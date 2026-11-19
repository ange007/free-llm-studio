"""`rigcore.common.projectfacts` - the `context.project` facts of the shared task taxonomy (free-llm core `docs/contract.md` 1d), computed by script.

Counts and enums only, never a file name or content: `files_total`, `files_affected`, `languages` (at most 8 ids), `test_harness` (at most 8 ids,
[] = none detected), `commits_recent` (the last 30 days), `repo_size_kb`, `has_ci`. One function, `project_facts(root, ...)`, reads them from the
project's checkout with a few `git` calls under a time cap (`FACTS_DEADLINE_S`); a fact that cannot be read is OMITTED (the door reads an absent one as
unknown). The answer is cached per base commit, so an unchanged project costs nothing on the next task. The scout lays it on its prompt as a short block
(`facts_block`) and the assessment request carries it as `context.project`.
"""
import os
import subprocess
import time

import rigcore.common.packspec as _packspec

FACTS_DEADLINE_S = 20          # all the git calls of one reading together; a fact the cap cut off is omitted
MAX_IDS = 8
CACHE_MAX = 32
ENUMS = ("languages", "test_harness")
COUNTS = ("files_total", "files_affected", "commits_recent", "repo_size_kb")

LANGUAGES = {".py": "python", ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".ts": "typescript",
             ".tsx": "typescript", ".php": "php", ".go": "go", ".rs": "rust", ".java": "java", ".kt": "kotlin", ".rb": "ruby", ".cs": "csharp",
             ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp", ".swift": "swift", ".vue": "vue", ".sh": "shell", ".css": "css", ".scss": "css",
             ".html": "html", ".sql": "sql"}
CI_FILES = (".gitlab-ci.yml",)
CI_DIRS = (".github/workflows",)

_cache = {}


def _git_call(root, deadline, *args):
    """`(ok, stdout)` of one git call that must end before `deadline` (a monotonic time)."""
    left = deadline - time.monotonic()
    if left <= 0:
        return False, ""
    try:
        out = subprocess.run(("git", "-C", root) + args, capture_output=True, text=True, timeout=left)
    except (OSError, subprocess.SubprocessError):
        return False, ""
    return out.returncode == 0, out.stdout or ""


def languages_of(paths):
    """The language ids of `paths` by extension, the most files first, at most `MAX_IDS`."""
    count = {}
    for path in paths:
        name = LANGUAGES.get(os.path.splitext(path)[1].lower())
        if name:
            count[name] = count.get(name, 0) + 1
    return [name for name, _n in sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))][:MAX_IDS]


def harness_of(root):
    """The test harness ids the checkout names: the built-in runners its packs resolve to (`node`, `php`) and, for a node project, the unit runner
    its files name (`vitest`, `jest`). [] when none is detected."""
    out = []
    try:
        out += sorted(r.split(":", 1)[-1] for r in _packspec.runners_of(root))
        runner = _packspec.test_runner(root)
        if runner:
            out.append(runner)
    except Exception:                                              # noqa: BLE001 - a fact that cannot be read is no fact
        return []
    return list(dict.fromkeys(out))[:MAX_IDS]


def has_ci(root):
    """True when the checkout names a CI file or a non-empty CI directory; a directory that cannot be listed is no CI (never an error)."""
    if any(os.path.isfile(os.path.join(root, name)) for name in CI_FILES):
        return True
    for d in CI_DIRS:
        path = os.path.join(root, *d.split("/"))
        try:
            if os.path.isdir(path) and bool(os.listdir(path)):
                return True
        except OSError:
            continue
    return False


def _size_kb(text):
    """KiB of the repository from `git count-objects -v` (loose + packed)."""
    sizes = {}
    for line in str(text).splitlines():
        key, _sep, value = line.partition(":")
        if key.strip() in ("size", "size-pack") and value.strip().isdigit():
            sizes[key.strip()] = int(value.strip())
    return sum(sizes.values()) if sizes else None


def project_facts(root, base="", files_affected=None, now=None, budget_s=None):
    """The `context.project` facts of the checkout `root` as a dict, an unreadable fact left out. `base`: the base commit the answer is cached under
    (empty: not cached); `files_affected` (the files the task names or the plan touches) is the caller's and is never cached; `budget_s` bounds the reading by what is left of the caller's step (never past `FACTS_DEADLINE_S`)."""
    key = (str(root), str(base)) if base else None
    if key and key in _cache:
        facts = dict(_cache[key])
    else:
        deadline = (now if now is not None else time.monotonic()) + (FACTS_DEADLINE_S if budget_s is None else max(0.0, min(FACTS_DEADLINE_S, float(budget_s))))
        facts = {}
        ok, listing = _git_call(root, deadline, "ls-files")
        if ok:
            paths = [p for p in listing.splitlines() if p.strip()]
            facts["files_total"] = len(paths)
            facts["languages"] = languages_of(paths)
        ok, text = _git_call(root, deadline, "rev-list", "--count", "--since=30.days", "HEAD")
        if ok and text.strip().isdigit():
            facts["commits_recent"] = int(text.strip())
        ok, text = _git_call(root, deadline, "count-objects", "-v")
        size = _size_kb(text) if ok else None
        if size is not None:
            facts["repo_size_kb"] = size
        facts["test_harness"] = harness_of(root)
        facts["has_ci"] = has_ci(root)
        if key and (budget_s is None or float(budget_s) >= FACTS_DEADLINE_S):          # a reading cut short by a small budget is not kept
            if len(_cache) >= CACHE_MAX:
                _cache.pop(next(iter(_cache)))
            _cache[key] = dict(facts)
    if files_affected is not None and int(files_affected) >= 0:
        facts["files_affected"] = int(files_affected)
    return facts


def facts_block(facts):
    """The short block a prompt carries: `PROJECT FACTS (measured by script): files_total 312; ...`. "" for no facts."""
    rows = []
    for name in ("files_total", "files_affected", "commits_recent", "repo_size_kb"):
        if name in (facts or {}):
            rows.append("%s %s" % (name, facts[name]))
    for name in ENUMS:
        if name in (facts or {}):
            rows.append("%s %s" % (name, ", ".join(facts[name]) or "none detected"))
    if "has_ci" in (facts or {}):
        rows.append("has_ci %s" % ("yes" if facts["has_ci"] else "no"))
    return ("PROJECT FACTS (measured by script, counts and ids only): " + "; ".join(rows)) if rows else ""


__all__ = ["CI_DIRS", "CI_FILES", "FACTS_DEADLINE_S", "LANGUAGES", "MAX_IDS", "facts_block", "harness_of", "has_ci", "languages_of", "project_facts"]
