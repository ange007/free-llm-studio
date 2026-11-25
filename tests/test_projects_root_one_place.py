"""Where the projects are is read in one place per host (design 2026-10-25 project sources and sync, s2; absorbs
rig-host-2026-10-22-canvas-and-projects-root-literals-kept-by-hosts-without-rigcore).

`rigconf` (every host: 109, 104, 105 and, since s2, the hypervisor) owns the alias list and the defaults; `rigcore.common.config` spells the
same block for the bridge container (no rigconf there) and the canvas hooks' `canvasroots` holds the alias list (no rig.conf there). The root
rename then changes /etc/rig.conf, not code: these tests hold the three blocks equal and grep every other live file for an old spelling.
"""
import ast
import os
import re

import conftest

import rigconf
import rigcore.common.config as config

ROOT = conftest.REPO_ROOT
STACKS = os.path.join(ROOT, "devtools-stacks")
CANVASROOTS = os.path.join(STACKS, "canvas-workspace", "canvasroots.py")

# Every spelling the tree had before the rename, and the hypervisor's mount of it.
OLD = ("/mnt/mega", "/opt/data/cloud/mega", "/mnt/pve/mega-domains")

# The only files that may spell one, and why. A path relative to the repository -> the reason.
ALLOWED = {
    "devtools-stacks/host-scripts/rigconf.py": "the owner: the alias list and today's defaults (rig.conf overrides them)",
    "devtools-stacks/rig-core/rigcore/common/config.py": "the same block for the bridge container, which has no rigconf (held equal below)",
    "devtools-stacks/canvas-workspace/canvasroots.py": "the alias list for the canvas hooks, which have no rig.conf (held equal below)",
    "devtools-stacks/host-scripts/rig-vhost-nfs-guard": "a mountinfo line recorded on serv1 (its self-test's sample data, not a path it reads)",
    # hand-shipped today (rig-ship refuses compose stacks and these units): they keep the literal path until the rename window recreates them
    "devtools-stacks/agent-canvas/compose.yaml": "window", "devtools-stacks/studio-bridge/compose.yaml": "window",
    "devtools-stacks/app-stacks/kontrl/docker-compose.yml": "window", "devtools-stacks/app-stacks/kontrl/docker-compose.worktree.yml": "window",
    "devtools-stacks/app-stacks/vicus/docker-compose.yml": "window", "devtools-stacks/app-stacks/vicus/docker-compose.worktree.yml": "window",
    "devtools-stacks/systemd/openhands-serve.service": "window",
}
# Files that are configuration or a record, not code: the rename edits them as data (rig-layout) or they are history.
NOT_CODE = (".md", ".example", ".json", ".jsonl", ".txt", ".html", ".css", ".js", ".png", ".lock")
NOT_CODE_NAMES = ("rig.conf", "rig.conf.example", "mirror-sync.conf", "hooks.env")      # per-host configuration files
NOT_CODE_DIRS = ("studio-bridge/data", "openhands/skills", "openhands-canvas/skills", "rig-backup.d", "oh-skills", "__pycache__", "node_modules")
SCAN = [STACKS, os.path.join(ROOT, "rig", "rig-ship"), os.path.join(ROOT, "rig", "rig-layout"), os.path.join(ROOT, "rig", "mcp")]


def _is_python(path, text):
    return path.endswith(".py") or text.split("\n", 1)[0].startswith("#!") and "python" in text.split("\n", 1)[0]


def _python_strings(text, path):
    """The string constants of a python file outside its docstrings (comments are not tokens of the tree)."""
    tree = ast.parse(text, filename=path)
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docs.add(id(first.value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            yield node.lineno, node.value


def _other_lines(text):
    """The lines of a shell script, a unit or a compose file that are not comments (a trailing ` # ...` is cut too)."""
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        yield number, re.split(r"\s#\s", line, maxsplit=1)[0]


def _files():
    for base in SCAN:
        if os.path.isfile(base):
            yield base
            continue
        for here, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules", ".git")]
            for name in files:
                yield os.path.join(here, name)


def test_no_old_root_spelling_outside_the_alias_list():
    found = []
    for path in _files():
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        name = os.path.basename(path)
        if rel in ALLOWED or name.endswith(NOT_CODE) or name in NOT_CODE_NAMES or ".bak" in name \
                or any("/%s/" % d in "/%s/" % rel for d in NOT_CODE_DIRS):
            continue
        try:
            text = open(path, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        if not any(old in text for old in OLD):
            continue
        pieces = _python_strings(text, path) if _is_python(path, text) else _other_lines(text)
        for number, piece in pieces:
            if any(old in piece for old in OLD):
                found.append("%s:%d %s" % (rel, number, piece.strip()[:90]))
    assert found == [], ("read the root through rigconf (projects_root / app_host_projects_root / canvas_root / view_roots / projects_mount, "
                         "or `python3 /usr/local/lib/rigconf.py root|app-root|view-roots|mount` from a shell): %s" % found)


def _canvasroots():
    return conftest._load_module_from_path(CANVASROOTS, "canvasroots_under_test", {})


def test_the_three_owners_hold_one_alias_list_and_the_same_defaults():
    assert rigconf.ROOT_ALIASES == config.ROOT_ALIASES == _canvasroots().ROOT_ALIASES
    for name in ("PROJECTS_ROOT_DEFAULT", "APP_HOST_PROJECTS_ROOT_DEFAULT", "CANVAS_ROOT_DEFAULT", "CANVAS_VIEWS"):
        assert getattr(rigconf, name) == getattr(config, name), name
    assert rigconf.PROJECTS_ROOT_DEFAULT in rigconf.ROOT_ALIASES and rigconf.APP_HOST_PROJECTS_ROOT_DEFAULT in rigconf.ROOT_ALIASES
    assert _canvasroots().FALLBACK == (rigconf.CANVAS_ROOT_DEFAULT,) + rigconf.CANVAS_VIEWS + rigconf.ROOT_ALIASES


def test_rig_conf_moves_every_reader(monkeypatch, tmp_path):
    for name in ("PROJECTS_ROOT", "ROOM_AUDIT_PROJECTS", "APP_HOST_PROJECTS_ROOT", "SK_CANON", "CANON_ROOT", "CANVAS_PROJECT_ROOT",
                 "SHARED_ROOTS", "PROJECTS_MOUNT"):
        monkeypatch.delenv(name, raising=False)
    conf = tmp_path / "rig.conf"
    monkeypatch.setattr(rigconf, "CONF", str(conf))
    assert rigconf.projects_root() == rigconf.PROJECTS_ROOT_DEFAULT
    assert rigconf.app_host_projects_root() == rigconf.APP_HOST_PROJECTS_ROOT_DEFAULT
    assert rigconf.projects_mount() == rigconf.PROJECTS_MOUNT_DEFAULT
    conf.write_text("PROJECTS_ROOT=/opt/data/projects/\nAPP_HOST_PROJECTS_ROOT=/opt/data/projects\nPROJECTS_MOUNT=/mnt/pve/projects\n",
                    encoding="utf-8")
    assert rigconf.projects_root() == rigconf.app_host_projects_root() == "/opt/data/projects"
    assert rigconf.projects_mount() == "/mnt/pve/projects"
    roots = rigconf.view_roots()
    assert roots[:3] == ("/workspace", "/projects", "/opt/data/projects") and set(rigconf.ROOT_ALIASES) <= set(roots)
    assert len(roots) == len(set(roots))
    monkeypatch.setenv("SK_CANON", "/srv/canon")
    assert rigconf.app_host_projects_root() == "/opt/data/projects", "the current name beats its older one"
    monkeypatch.setenv("SHARED_ROOTS", "/a:/b/")
    assert rigconf.view_roots() == ("/a", "/b")


def test_the_mount_unit_name_is_systemd_escape():
    assert rigconf.mount_unit("/mnt/pve/mega-domains") == "mnt-pve-mega\\x2ddomains.mount"
    assert rigconf.mount_unit("/mnt/pve/projects") == "mnt-pve-projects.mount"
    assert rigconf.mount_unit("/opt/data/cloud/mega/Domains") == "opt-data-cloud-mega-Domains.mount"


def test_the_canvas_hooks_never_fall_back_to_nothing(monkeypatch):
    monkeypatch.delenv("SHARED_ROOTS", raising=False)
    monkeypatch.delenv("GIT_GUARD_ROOTS", raising=False)
    mod = _canvasroots()
    assert mod.shared_roots() == mod.FALLBACK and mod.shared_roots("GIT_GUARD_ROOTS") == mod.FALLBACK
    monkeypatch.setenv("SHARED_ROOTS", "/workspace:/opt/data/projects")
    assert mod.shared_roots("GIT_GUARD_ROOTS") == ("/workspace", "/opt/data/projects")
    monkeypatch.setenv("GIT_GUARD_ROOTS", "/x")
    assert mod.shared_roots("GIT_GUARD_ROOTS") == ("/x",)
    for hook in ("deny-canonical-tree-writes.py", "deny-npm-install.py", "deny-project-root-ops.py", "deny-projects-root-writes.py", "deny-shared-checkout-writes.py",
                 "deny-test-runner.py", "git-guard.py", "hooks-dispatch.py", "record-dirt.py"):
        text = open(os.path.join(STACKS, "canvas-workspace", hook), encoding="utf-8").read()
        assert "canvasroots.shared_roots(" in text and "/workspace:/projects" not in text, hook
