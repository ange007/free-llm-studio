"""`rigcore.common.taskready` - the ONE check a task passes before it enters the queue (owner, 2026-10-23).

Tasks are written by strong reviewers and carried out by weaker free models in a room that sees the project's tree and nothing else. A task a room
can carry out on its own names a way to verify it, cites evidence the room can open, leans on nothing outside the project and fits one room. This
module decides that, once; every writer of a task and every road into the queue asks it and never keeps a copy of a rule:

    taskedit.apply (a move to the queue), panel.taskwrite.add_task_write (a new task), panel.improvefile (a reviewer's improvements),
    panel.proposed (the "not ready" mark), panel.taskfix (a "suggest a fix" draft is checked again before it is shown), the rig-ops MCP (task_check, task_propose), split.size_marker (the size rule, for the dispatcher) and the dispatcher's
    own pick of a task already in the queue (`eligibility.judge_task`, by the setting `QUEUE_SETTING`).

`check_ready(project_root, meta, body)` is a pure function of the task and the project's tree (it reads the tree, writes nothing, calls nothing else) and
answers a list of `{"code", "detail"}`. `detail` is a dict of named values for the words a person reads: the catalogue id is `panel.taskready.<code>`
(`rigcore/i18n/en.json`, `uk.json`), so this module carries no sentence a person reads. A code in `WARNINGS` is a note, not a refusal; every other
code refuses the move to the queue (`refusals(found)`).

The rules (`RULES` is the list, each with the code it answers):
  evidence_missing  an evidence path (`path`, `path:line`, in any evidence string) is not in the project's tree;
  files_missing     a `files:` entry (a plain path) is not in the tree, is not declared in `new_files:` and is not a test file (an absent test is a new one, judged for where it sits instead; a stage's own files: the
                    splitter's `validate_plan` asks the same `path_findings`, so it cannot write what the door would refuse);
  no_check          neither the acceptance nor the body nor a `check:` field names a check (a test file or name, a spec, a test command), and the acceptance
                    names no exact command a room runs and reads (`INSPECT_COMMANDS`: `grep -c x f` prints 0, written as code or after `run:`);
  check_on_base     the `check:` runs only test files that already exist in the tree, and the task does not say it is red there (`check_expect: red`):
                    green on the base before any work, the dispatcher's measurement would hold it (`measure.existing_on_base`);
  check_not_collected  the `check:` names a test file, or `new_files:` lists one, that the project's runner does not collect (`collected.collected_by_runner`; an e2e
                    spec outside every Playwright testDir included): it can never run;
  check_unmeasurable  the `check:` is a line the dispatcher cannot run (`measure.unmeasurable`: no runner for the command, a verb sk-run refuses for the project's kind, a mobile Playwright spec of a
                    component): the dispatcher holds such a task with the same words (`onbase.dispatch_verdict`), so the door refuses it first. `runner_absent` (the checkout lacks the runner) stays the dispatcher's alone;
  scratch          a scratch directory is named anywhere in the task: a room cannot see it;
  other_repo        evidence, acceptance or `files:` reaches into another repository (`../x`, another project's path such as `libs/php-foundation/src/x.php`, a path its writer
                    labels `[project X]`, the rig's own tree from another project) - said as that, not as `evidence_missing`;
  outside_project   evidence or acceptance names an absolute path on a host (`/opt/x`, `~/x`, `C:\\x`) that is not under the project;
  consumer_proof    the acceptance of a LIBRARY task asks for the suite of another project (a room runs its own project's suites only; a consumer's proof is the rig's);
  no_acceptance     the task has no `acceptance:` (a room would have no way to know it had finished; `queue_gaps`, which the dispatcher's own hold and the panel's move read too);
  bad_severity      `severity:` is none of `taskfile.SEVERITIES` or an alias (`queue_gaps`);
  too_long          the body is over the setting `tasks.max_words` words: a survey, not a unit of work (`too_long`, which the dispatcher's own hold reads too);
  needs_split       `estimate_h` is above the setting `tasks.split_above_h` - the scout splits it before a room starts (a WARNING).
"""
import os
import re
import subprocess

import rigcore.common.checkplan as _plan
import rigcore.common.collected as _collected
import rigcore.common.config as _config
import rigcore.common.measure as _measure
import rigcore.common.projectlist as _projectlist
import rigcore.common.taskfile as _taskfile

RULES = ("evidence_missing", "files_missing", "no_acceptance", "bad_severity", "no_check", "check_on_base", "check_not_collected", "check_unmeasurable", "scratch", "other_repo", "outside_project", "consumer_proof", "too_long", "needs_split")
WARNINGS = ("needs_split",)
SETTING = "tasks.split_above_h"                        # the settings registry owns the number and its default (`rigcore.common.settings`)
WORDS_SETTING = "tasks.max_words"                      # the registry owns the length past which a task is a survey, not a unit of work
QUEUE_SETTING = "tasks.queue_check"                    # off | shadow | on: whether the dispatcher asks this check of a task already in the queue (`eligibility.judge_task`)
SCRATCH = ".scratch"
CHECK_COMMANDS = ("proj-test", "slot-test", "sk-run", "pytest", "vitest", "phpunit", "jest", "playwright")      # a command that runs a project's tests (more: `npm test`, `go test`, `flutter test`...)
HOST_ROOTS = ("home", "opt", "root", "tmp", "var", "etc", "usr", "mnt", "srv", "proc", "run", "media", "Users")
# A bare file name (no directory) is read as a path when it carries a line (`view.ts:12`) or one of these extensions (`Node.js` is a name, `shot.png` a file).
BARE_EXTENSIONS = ("png", "jpg", "jpeg", "gif", "webp", "svg", "pdf", "log", "txt", "csv", "json", "md", "yml", "yaml", "toml", "html", "sql", "xml", "ini", "conf")
# A module named without its extension (`base-state/acl/ability`) is a path when the tree has it with one of these added.
SOURCE_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".py", ".php", ".go", ".rs", ".scss", ".css", ".json", ".md")
TREE_LIMIT = 200000                                    # files looked at when a path is not where it was written

_URL = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://\S+")
_SHA = re.compile(r"(?<![\w/.-])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,40}(?![\w/-]|\.\w)")
# A quoted error line (`'Failed to resolve import "x" from "../a/B.ts"'`): its paths are the tool's words, not the writer's citation. A quote opens after a
# non-word character and closes before one, so an apostrophe in `kontrl's` never starts one.
_ERROR_WORD = r"(?:error|failed|cannot|can't|not found|no such|enoent|exception|unresolved|undefined)"
_QUOTED_ERROR = re.compile(r"(?i)(?<![\w])(?:'[^'\n]{0,400}?" + _ERROR_WORD + r"[^'\n]{0,400}?'|\"[^\"\n]{0,400}?" + _ERROR_WORD + r"[^\"\n]{0,400}?\")(?![\w])")
_SPLIT = re.compile(r"[\s`'\"(),;<>\[\]{}|=]+")
_LINE = re.compile(r"(?::\d+(?:[-:]\d+)*|#L\d+(?:-L?\d+)?)$")
_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
_GLOB = re.compile(r"[*?$%\\^]")
_NAME = re.compile(r"^[A-Za-z0-9_@.+-]+$")
_EXT = re.compile(r"\.([A-Za-z][A-Za-z0-9]{0,7})$")
_SCRATCH = re.compile(r"(^|[/\\])" + re.escape(SCRATCH) + r"([/\\]|$)")
_CHECK_COMMAND = re.compile(r"(?i)(?<![\w-])(?:" + "|".join(re.escape(word) for word in CHECK_COMMANDS) + r"|npm\s+test\S*|(?:npm|pnpm|yarn)\s+run\s+[\w:.-]+|npx\s+[\w@][\w@/.-]*|"
                            r"go\s+(?:test|vet)|cargo\s+test|composer\s+(?:run\s+)?test|make\s+test|flutter\s+(?:test|analyze)|dart\s+(?:test|analyze))"
                            r"(?![\w-])")
# An exact command a room runs in its tree and reads the answer of (`grep -c x f` prints 0, `node tools/check.mjs` reports nothing): written as code (in backticks)
# or after `run:` / `check:`. Measured 2026-11-02: 7 of 10 drafts marked `no_check` named such a command (`npm run typecheck`, `git grep -n x app`, `node
# tools/check-consumers.mjs`) and the mark said they named none.
INSPECT_COMMANDS = ("grep", "rg", "git", "find", "node", "php", "python", "python3", "bash", "sh", "diff", "jq", "wc")
_INSPECT = re.compile(r"(?i)(?:`\s*|\b(?:run|check):\s*)(?:" + "|".join(INSPECT_COMMANDS) + r")\s+\S")
_CHECK_FILE = re.compile(r"(?i)(?<![\w-])(?:[\w.@-]+/)*(?:test_[\w.-]+\.\w+|[\w.-]+_test\.\w+|[\w.-]+\.(?:test|spec)\.\w+|(?-i:[A-Z]\w*Tests?\.\w+))(?![\w-])")
_CHECK_NAME = re.compile(r"(?<![\w-])test_[a-z0-9_]{3,}")
_SENTENCE = re.compile(r"(?<=[.;!?])\s+|\n+")
_LABELLED = re.compile(r"\[project\s+[^\]\s]+\]\s*`?([^\s`'\"()\[\]<>,;]+)")
_SUITE_WORD = re.compile(r"(?i)(?<![\w-])(?:e2e|end-to-end|playwright|suites?|proj-test|sk-run|run_(?:e2e|tests|suite))(?![\w-])")


def _ready_texts(value):
    """The strings of a front-matter value: a scalar is one, a list is each of its items."""
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if str(item).strip()]
    return [str(value)] if str(value or "").strip() else []


def _ready_tokens(text):
    """The tokens of `text` that may be a path, a URL and a commit sha taken out first; a trailing `.`, `:` or `,` is not part of one."""
    text = _SHA.sub(" ", _URL.sub(" ", _QUOTED_ERROR.sub(" ", str(text or ""))))
    return [token for token in (raw.strip().lstrip(":").rstrip(".,:;!?") for raw in _SPLIT.split(text)) if token]


def _ready_has_dir(tree, first):
    return tree is not None and first not in ("", ".", "..", "~") and tree.exists(first)


def _ready_path(token, tree=None):
    """The path `token` names (its `:line` or `#L12` dropped), or "" when it is not one: a token with a `/` that ends in a file extension or a `/`, or is absolute or goes up, or
    (no extension) is in the tree as written or with a source extension (`app/queue` in a sentence is not; `.../after/` is elided); a bare file name with a line or a known extension. A glob, a fraction and `and/or` are not."""
    cited = bool(_LINE.search(token))
    token = _LINE.sub("", token)
    if _DRIVE.match(token):
        return token
    if not token or _GLOB.search(token) or token.startswith("-"):
        return ""
    if "/" in token:
        probe = token.rstrip("/")
        if not probe.strip("./~") or token.startswith("..."):             # `...` / `.../after/`: a shortened path, not one
            return ""
        if _EXT.search(probe.rsplit("/", 1)[-1]) or token.endswith("/") or token.startswith(("/", "~/", "../")) or _DRIVE.match(token):
            return token
        # words joined by a slash (`app/queue`, `libs/@foundation` in a sentence) are a path only when the tree has them, as written or with a source extension
        if tree is not None and _ready_has_dir(tree, probe.split("/")[0]) and (tree.exists(probe) or any(tree.exists(probe + ext) for ext in SOURCE_EXTENSIONS)):
            return token
        return ""
    match = _EXT.search(token)
    if match and _NAME.match(token) and len(token) > len(match.group(0)) and (cited or match.group(1).lower() in BARE_EXTENSIONS):
        return token
    return ""


def named_paths(texts, tree=None):
    """The distinct paths the strings `texts` name, in the order they appear (`tree` lets a `dir/sub` with no extension count when `dir` exists)."""
    seen, out = set(), []
    for text in texts:
        for token in _ready_tokens(text):
            path = _ready_path(token, tree)
            if path and path not in seen:
                seen.add(path)
                out.append(path)
    return out


# ------------------------------------------------------------------------------------------------------- the project's tree


def _ready_files(root):
    """The tracked files of the tree as relative paths with `/` (`git ls-files` when it is a repository, else a walk that skips `node_modules` and dot directories)."""
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "ls-files"], capture_output=True, text=True, timeout=20)
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout.splitlines()[:TREE_LIMIT]
    except (OSError, subprocess.SubprocessError):
        pass
    out = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d != "node_modules" and not d.startswith(".")]
        out += [os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/") for name in names]
        if len(out) >= TREE_LIMIT:
            break
    return out


tracked_files = _ready_files            # the one reading of a tree's files the check uses (the "suggest a fix" facts read it too: `panel.taskfix`)


def is_test_file(path):
    """Whether the file name of `path` is one the check reads as a test file (`test_x.py`, `x_test.go`, `x.spec.ts`, `XTest.php`)."""
    return bool(_CHECK_FILE.fullmatch(str(path or "").rsplit("/", 1)[-1]))


class _ReadyTree:
    """The project's tree under `root`; the list of its files is read once, and only when a path is not where it was written."""

    def __init__(self, root):
        self.root, self._files = os.path.abspath(root), None

    def exists(self, rel):
        return os.path.exists(os.path.join(self.root, *[part for part in rel.strip("/").split("/") if part]))

    def inside(self, path):
        """The path relative to the root when `path` is an absolute path under it, else None."""
        full = os.path.abspath(path) if path.startswith("/") else ""
        return os.path.relpath(full, self.root).replace(os.sep, "/") if full.startswith(self.root + os.sep) else None

    def holds(self, rel):
        """Whether `rel` (a file or a directory) is in the tree, at its place or as the tail of a path (`rigcore/x.py` for `pkg/rigcore/x.py`)."""
        rel = rel.strip("/")
        if self.exists(rel):
            return True
        if self._files is None:
            self._files = _ready_files(self.root)
        tail = "/" + rel
        return any(("/" + name).endswith(tail) or (tail + "/") in ("/" + name) for name in self._files)

    def other_project(self, path, project=""):
        """Whether `path` starts at another project of the same host: a git repository one or two directories deep (`kontrl/app/x.php`,
        `libs/php-foundation/src/x.php`) beside the root or under the projects root (the root without `project`), whose first directory this tree has not."""
        parts = [part for part in path.strip("/").split("/") if part]
        if not parts or self.exists(parts[0]):
            return False
        bases = {os.path.dirname(self.root)}
        if project and self.root.endswith(os.sep + project.replace("/", os.sep)):
            bases.add(self.root[:-len(project) - 1])
        return any(os.path.normpath(os.path.join(base, *parts[:depth])) != self.root and os.path.isdir(os.path.join(base, *parts[:depth], ".git"))
                   for base in bases for depth in (1, 2) if len(parts) >= depth)


def _ready_reach(path, tree, project):
    """`other_repo`, `outside_project` or "" for a path as written: where it leads when it is not a path inside the project's tree."""
    if _SCRATCH.search(path):
        return "scratch"
    if path.startswith("../"):
        return "other_repo"
    if path.startswith("~/"):
        return "outside_project"
    if path.startswith("/") or _DRIVE.match(path):
        if tree.inside(path) is not None:
            return ""
        return "outside_project" if _DRIVE.match(path) or path.split("/")[1] in HOST_ROOTS else ""        # `/api/dash/x` is a route, not a host path
    first = path.split("/")[0]
    rig = _config.kit_dir()                                # the rig's own project (KIT_DIR): its tree is another repository for every other project
    if "/" in path and ((first == rig and project != rig and not tree.exists(first)) or tree.other_project(path, project)):
        return "other_repo"
    return ""


def labelled_elsewhere(texts):
    """The paths `texts` cite as another project's (`[project kontrl] app/x.php:12`, the review passes' way of citing a consumer), their lines dropped. What
    follows the label is a path only by the rule every other path is read by (`_ready_path`: no word, no glob)."""
    found = (_ready_path(match.group(1).rstrip(".,:;!?")) for text in texts for match in _LABELLED.finditer(text))
    return [path for path in found if path]


# ------------------------------------------------------------------------------------------------------- the size rule


def split_above_hours(setting=None):
    """The hours above which a task is split before a room starts: `setting` when given, else the registry's value of `SETTING` (its default when the
    store cannot be read)."""
    if setting is not None:
        return float(setting)
    import rigcore.common.settings as _settings          # at call time: a host script that only reads a task file needs no settings store
    try:
        return float(_settings.get(SETTING))
    except Exception:                                    # noqa: BLE001 - an unreadable store is the default, never a refusal
        return float(_settings.BY_KEY[SETTING].default)


def max_words(setting=None):
    """The words above which a task file is a survey, not a unit of work: `setting` when given, else the registry's value of `WORDS_SETTING`."""
    if setting is not None:
        return int(setting)
    import rigcore.common.settings as _settings
    try:
        return int(_settings.get(WORDS_SETTING))
    except Exception:                                    # noqa: BLE001 - an unreadable store is the default, never a refusal
        return int(_settings.BY_KEY[WORDS_SETTING].default)


def too_long(words, setting=None):
    """Whether a task of `words` words is over the length limit - the one place that decides it (`check_ready` and the dispatcher's `judge_task` read it)."""
    return int(words or 0) > max_words(setting)


def queue_gaps(meta):
    """The codes (`no_acceptance`, `bad_severity`) of what the front matter `meta` lacks for the queue, in that order: the one place that decides it (`check_ready`, the dispatcher's
    `judge_task` and the panel's move to the queue all ask it)."""
    meta = meta or {}
    out = []
    if not " ".join(_ready_texts(meta.get("acceptance"))).strip():
        out.append("no_acceptance")
    if not _taskfile.severity(meta.get("severity")):
        out.append("bad_severity")
    return out


def estimate_hours(value):
    """The hours an `estimate_h:` value says (`10`, `1.5`, `6 h`), or None when it says none."""
    found = re.match(r"^\s*(\d+(?:[.,]\d+)?)", str(value or ""))
    return float(found.group(1).replace(",", ".")) if found else None


def too_big_note(value, setting=None):
    """The note that an `estimate_h` value makes the task too big for one room, or "" - the one place that decides it (`split.size_marker` and `check_ready` read it)."""
    hours = estimate_hours(value)
    if hours is None:
        return ""
    above = split_above_hours(setting)
    return "estimate_h %g h, above %g h" % (hours, above) if hours > above else ""


# ------------------------------------------------------------------------------------------------------- the check


def names_a_check(meta, texts, acceptance=""):
    """Whether the task names how it is verified: a `check:` field, a test command, a test file, a spec or a test name in one of `texts`, or an exact command
    (`INSPECT_COMMANDS`, as code or after `run:`) in the `acceptance` - only there: a body quotes the commands of its measurements too."""
    if str((meta or {}).get("check") or "").strip():
        return True
    return bool(_INSPECT.search(acceptance)) or any(_CHECK_COMMAND.search(text) or _CHECK_FILE.search(text) or _CHECK_NAME.search(text) for text in texts)


def other_suite(project, meta, acceptance, tree):
    """The name of another project whose suite a LIBRARY task's `acceptance` asks for, or "" (a library room runs its own project's suites only: `consumer_proof`).
    The other projects are the directories beside this one under the projects root (`projectlist`), never a list of names; a sentence of the acceptance asks for
    a suite when it names one of them and a suite word (`e2e`, `playwright`, `suite`, `proj-test`, `run_tests`...)."""
    if not _plan.is_library_room(project, (meta or {}).get("tools")) or not tree.root.endswith(os.sep + project.replace("/", os.sep)):
        return ""
    root = tree.root
    for _part in project.split("/"):
        root = os.path.dirname(root)
    own = project.rsplit("/", 1)[-1]
    names = sorted({found.rsplit("/", 1)[-1] for found in _projectlist.list_projects(root, dirs_only=True)} - {own}, key=lambda name: (-len(name), name))
    if not names:
        return ""
    named = re.compile(r"(?<![\w@./-])(%s)(?![\w@/-])" % "|".join(re.escape(name) for name in names), re.I)
    for sentence in _SENTENCE.split(acceptance):
        found = named.search(sentence)
        if found and _SUITE_WORD.search(sentence):
            return found.group(1)
    return ""


def check_findings(meta, tree):
    """`[(code, detail)]` of the task's own `check:` line against the project's tree: `check_on_base` for each test file it runs that already exists
    (unless `check_expect:` says the check is red on the base), `check_not_collected` for a test file the runner never collects."""
    cmd = " ".join(_ready_texts((meta or {}).get("check"))).strip()
    files = _plan.file_list(" ".join(_ready_texts((meta or {}).get("files"))))
    new = _plan.file_list(" ".join(_ready_texts((meta or {}).get("new_files"))))
    out = path_findings(files, new, cmd, lambda path: tree.exists(path), tree.root)
    if not cmd:
        return out
    expect = "runs" if str((meta or {}).get("check_expect") or "").strip().lower() == "runs" else ""
    bad = _measure.unmeasurable(cmd, str((meta or {}).get("project") or "").strip().strip("\"'"), None, expect)      # the dispatcher's one rule, asked here too
    if bad:
        return out + [("check_unmeasurable", {"why": _measure.unmeasurable_text(bad)})]
    return [("check_on_base", {"path": spec}) for spec in _measure.existing_on_base(cmd, files, lambda path: tree.exists(path), (meta or {}).get("check_expect"),
                                                                      " ".join(_ready_texts((meta or {}).get("generated_by"))))] + out


def path_findings(files, new_files, check, exists, root):
    """`[(code, detail)]` for the paths of ONE task or stage - the one rule of where its files are, asked by `check_findings` (the queue's door) and by the splitter's
    `split.validate_plan` (for a stage before it is written), so the two cannot disagree: `files_missing` for each plain `files` path that `exists` denies, that
    `new_files` does not declare and that is not a test file (a room writes an absent test: `measure.base_class`; where it sits is judged instead); `check_not_collected` for each test file the check
    runs, and each absent test file `files`/`new_files` lists, that the runner does not collect (`collected.collected_by_runner`)."""
    files, new_files, check = list(files or []), list(new_files or []), str(check or "")
    steps = _plan.plan_check(check)[0] if check else []
    specs = _measure.specs_of(check, files + new_files) if steps else []
    playwright = {str(step["args"].get("spec") or "") for step in steps if step["tool"] == "run_e2e"}
    out = [("files_missing", {"path": path}) for path in files
           if path not in new_files and path not in specs and not is_test_file(path) and not _GLOB.search(path) and not path.endswith("/") and not exists(path)]
    for path in dict.fromkeys(specs + [path for path in new_files + files if is_test_file(path) and not exists(path)]):       # an absent test is a new one: where it sits is judged
        if path in playwright or "e2e" in path.split("/")[:-1]:               # an e2e spec is Playwright's: its testDir decides, never the unit runner's include
            why = _collected.e2e_why(root, path)
            verdict = False if why else None
        else:
            verdict, why = _collected.collected_by_runner(root, path)
        if verdict is False:
            out.append(("check_not_collected", {"path": path, "why": why}))
    return out


def project_tree(project_root, exists=None):
    """The project's tree as `check_ready` reads it. A caller that checks many tasks of one project (the Proposals list) makes it once and passes it as `tree`:
    the list of the tree's files is then read once, not once per task. `exists` (a path -> bool): the caller's own answer for "is this file there" (the splitter
    asks about a base that is not the checkout on disk); the rest of the tree is read from `project_root`."""
    tree = _ReadyTree(project_root or ".")
    if exists is not None:
        top = tree.root
        # a directory is asked of the disk: `exists` answers for files
        tree.exists = lambda rel: bool(exists(rel.strip("/"))) or os.path.isdir(os.path.join(top, *[part for part in rel.strip("/").split("/") if part]))
    return tree


def check_ready(project_root, meta, body, split_above_h=None, tree=None, max_words_setting=None):
    """`[{"code", "detail"}]`: every rule the task breaks, in the order of `RULES`; [] when it is ready. `meta` is the parsed front matter (`taskfile.parse`),
    `body` the text under it, `project_root` the project's tree; `split_above_h` and `max_words_setting` override the settings (a test, a caller that already read them); `tree` is
    `project_tree(project_root)` made earlier."""
    meta = meta or {}
    tree = tree or _ReadyTree(project_root or ".")
    project = str(meta.get("project") or "").strip().strip("\"'")
    evidence, acceptance, body = _ready_texts(meta.get("evidence")), " ".join(_ready_texts(meta.get("acceptance"))), str(body or "")
    found, said = [], set()

    def say(code, **detail):
        key = (code, tuple(sorted(detail.items())))
        if key not in said:
            said.add(key)
            found.append({"code": code, "detail": {name: str(value) for name, value in detail.items()}})

    for text in evidence + [acceptance, body] + _ready_texts(meta.get("check")):          # a scratch directory, anywhere: a room cannot see it
        for token in _ready_tokens(text):
            if _SCRATCH.search(token):
                say("scratch", path=_LINE.sub("", token))
    elsewhere = set(labelled_elsewhere([acceptance] + evidence))                   # `[project X] path`: another project's file, said so by its writer
    for path in sorted(elsewhere):
        say("other_repo", path=path)
    for text in [acceptance] + evidence + [" ".join(_ready_texts(meta.get("files")))]:       # a room reads these as given: no way out of the project in them (`files:` too)
        for path in named_paths([text], tree):
            reach = _ready_reach(path, tree, project)
            if reach and reach != "scratch" and _LINE.sub("", path) not in elsewhere:
                say(reach, path=path)
    for path in named_paths(evidence, tree):                                              # and what the evidence points at is there
        inside = tree.inside(path) if path.startswith("/") else None
        if _ready_reach(path, tree, project) or _LINE.sub("", path) in elsewhere or (path.startswith(("/", "~/")) and inside is None):
            continue
        target = inside if inside is not None else path
        if not tree.holds(target) and not (not _EXT.search(target.rstrip("/").rsplit("/", 1)[-1]) and any(tree.holds(target + ext) for ext in SOURCE_EXTENSIONS)):
            say("evidence_missing", path=path)
    for code in queue_gaps(meta):
        say(code, **({"values": ", ".join(_taskfile.SEVERITIES)} if code == "bad_severity" else {}))
    if not names_a_check(meta, [acceptance, body], acceptance):
        say("no_check")
    for code, detail in check_findings(meta, tree):
        say(code, **detail)
    other = other_suite(project, meta, acceptance, tree)
    if other:
        say("consumer_proof", project=other)
    if too_long(len(body.split()), max_words_setting):
        say("too_long", words=len(body.split()), above=max_words(max_words_setting))
    reason = too_big_note(meta.get("estimate_h"), split_above_h)
    if reason:
        say("needs_split", hours="%g" % estimate_hours(meta.get("estimate_h")), above="%g" % split_above_hours(split_above_h))
    return sorted(found, key=lambda item: RULES.index(item["code"]))


def refusals(found):
    """The findings that refuse a move to the queue: all but the notes (`WARNINGS`)."""
    return [item for item in found or [] if item["code"] not in WARNINGS]


def notes(found):
    return [item for item in found or [] if item["code"] in WARNINGS]


def check_ready_text(project_root, text, split_above_h=None, tree=None):
    """`check_ready` for the whole text of a task file (front matter and body)."""
    return check_ready(project_root, _taskfile.parse(text)[0], _taskfile.split(text)[1], split_above_h, tree)


def describe_findings(found, catalogue):
    """One sentence per finding from a message `catalogue` (`{"panel.taskready.<code>": "text with {names}"}`, the json of `rigcore/i18n`); a code the catalogue
    lacks is the bare code. For a caller that does not go through `rigcore.common.i18n` (the rig-ops MCP reads the json file)."""
    out = []
    for item in found or []:
        text = catalogue.get("panel.taskready." + item["code"]) or item["code"]
        try:
            out.append(text.format(**item["detail"]))
        except (KeyError, IndexError, ValueError):
            out.append(text)
    return out


__all__ = ["BARE_EXTENSIONS", "WORDS_SETTING", "max_words", "queue_gaps", "too_long", "CHECK_COMMANDS", "HOST_ROOTS", "INSPECT_COMMANDS", "QUEUE_SETTING", "RULES", "SCRATCH", "SETTING", "WARNINGS", "check_findings", "check_ready", "check_ready_text", "describe_findings",
           "estimate_hours", "is_test_file", "labelled_elsewhere", "named_paths", "names_a_check", "notes", "other_suite", "path_findings", "project_tree", "refusals",
           "split_above_hours", "too_big_note", "tracked_files"]
