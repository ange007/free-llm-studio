"""Where things are: one name and one reader per place (audit 2026-10-22, F11).

`rigcore.common.config` owns the places a rig names that differ between rigs: the goal-records directory (`RIG_GOAL_DIR`; six old names are read as aliases), the
projects root and the repository's own mirror (`PROJECTS_ROOT`, `KIT_DIR`, `LITELLM_MIRROR`), and the canvas's view of the tree (`CANVAS_PROJECT_ROOT`, its
`WORKTREE_ROOT`). These tests hold the readers, then walk the tree so a literal of one of them cannot come back outside the owner.
"""
import ast
import os
import re

import pytest

import conftest

import rigcore.common.config as config

ROOT = conftest.REPO_ROOT
STACKS = os.path.join(ROOT, "devtools-stacks")
RIGCORE = os.path.join(STACKS, "rig-core", "rigcore")
OLD_GOAL_NAMES = ("RUN_SNAP_DIR", "SNAP_DIR", "AUTODISPATCH_GOAL_DIR", "ROOM_AUDIT_GOALS", "ROOM_FAILURES_GOALS", "RIG_STALE_HOLDS_GOAL_DIR")
ROUTE_VERDICTS = os.path.join(STACKS, "host-scripts", "route-verdicts")          # a host script that reads the goal dir at import and loads nothing that needs the installed release


@pytest.fixture
def clean(monkeypatch, tmp_path):
    """No goal-dir / projects-root name in the environment, and a rig.conf of this test's own."""
    for name in (config.GOAL_DIR_NAME,) + OLD_GOAL_NAMES + ("PROJECTS_ROOT", "ROOM_AUDIT_PROJECTS", "KIT_DIR", "LITELLM_MIRROR"):
        monkeypatch.delenv(name, raising=False)
    import rigconf
    path = tmp_path / "rig.conf"
    monkeypatch.setattr(rigconf, "CONF", str(path))
    return path


# ------------------------------------------------------------------------------------------------ the goal-records directory

def test_the_goal_dir_has_one_name_and_every_old_name_is_still_read(clean, monkeypatch):
    assert config.goal_dir() == config.HOST_GOAL_DIR
    assert config.goal_dir("/data/run-snapshots") == "/data/run-snapshots"          # the bridge's own default
    for name in OLD_GOAL_NAMES:
        monkeypatch.setenv(name, "/old/" + name)
        assert config.goal_dir() == "/old/" + name, name
        monkeypatch.setenv(config.GOAL_DIR_NAME, "/new")
        assert config.goal_dir() == "/new", "the one name wins over %s" % name
        monkeypatch.delenv(config.GOAL_DIR_NAME)
        monkeypatch.delenv(name)


def test_an_old_name_in_rig_conf_is_read_and_the_environment_still_beats_the_file(clean, monkeypatch):
    clean.write_text("RUN_SNAP_DIR=/from/old/line\n", encoding="utf-8")
    assert config.goal_dir() == "/from/old/line"                                      # a rig.conf written before the rename keeps working
    clean.write_text("RUN_SNAP_DIR=/from/old/line\nRIG_GOAL_DIR=/from/new/line\n", encoding="utf-8")
    assert config.goal_dir() == "/from/new/line"
    monkeypatch.setenv("AUTODISPATCH_GOAL_DIR", "/from/env")
    assert config.goal_dir() == "/from/env", "an environment value of any of the names beats every line of the file"


def test_an_empty_value_is_unset(clean, monkeypatch):
    monkeypatch.setenv(config.GOAL_DIR_NAME, "")
    monkeypatch.setenv("RUN_SNAP_DIR", "/old")
    assert config.goal_dir() == "/old"


def test_a_script_that_names_its_folder_by_an_old_name_still_gets_it(tmp_path):
    folder = str(tmp_path / "goals")
    for old in ("ROOM_FAILURES_GOALS", "RUN_SNAP_DIR", "SNAP_DIR"):
        module = conftest._load_module_from_path(ROUTE_VERDICTS, "route_verdicts_alias", {config.GOAL_DIR_NAME: "", old: folder})
        assert module.GOAL_DIR == folder, old
    module = conftest._load_module_from_path(ROUTE_VERDICTS, "route_verdicts_alias", {config.GOAL_DIR_NAME: folder, "RUN_SNAP_DIR": "/elsewhere"})
    assert module.GOAL_DIR == folder


def test_the_old_names_are_read_in_one_place_only():
    """No file but the owner reads an old name of the goal directory (or the audit's name of the projects root) from the environment or rig.conf."""
    old = "|".join(OLD_GOAL_NAMES[:1] + OLD_GOAL_NAMES[2:] + ("ROOM_AUDIT_PROJECTS",))
    reads = re.compile(r"""(?:environ(?:\.get)?\s*[\[(]|rig_setting\(|rigconf\.get\(|_setting\(|_env\()\s*["'](?:%s)["']""" % old)
    snap = re.compile(r"""environ(?:\.get)?\s*[\[(]\s*["']SNAP_DIR["']""")
    found = []
    for base, names in (("devtools-stacks", None), ("rig", None)):
        for here, dirs, files in os.walk(os.path.join(ROOT, base)):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules", "notes", "applied", "app-stacks")]
            for name in files:
                path = os.path.join(here, name)
                rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
                if name.startswith(".") or rel.endswith(("rigcore/common/config.py", "rig/slot-test")) or name.endswith((".json", ".md", ".pyc", ".png")):
                    continue
                try:
                    text = open(path, encoding="utf-8").read()
                except (UnicodeDecodeError, OSError):
                    continue
                if reads.search(text) or snap.search(text):
                    found.append(rel)
    assert found == [], "read the goal directory through rigcore.common.config.goal_dir() (RIG_GOAL_DIR): %s" % found


# ------------------------------------------------------------------------------------------------ the projects root and the mirror

def test_the_projects_root_the_kit_and_the_mirror_are_asked_once(clean, monkeypatch):
    assert config.projects_root() == "/mnt/mega"
    assert config.kit_stacks("litellm", "guard.json") == "/mnt/mega/free-llm/devtools-stacks/litellm/guard.json"
    assert config.litellm_mirror() == "/mnt/mega/free-llm/devtools-stacks/litellm"
    clean.write_text("PROJECTS_ROOT=/srv/projects/\nKIT_DIR=my-rig\n", encoding="utf-8")
    assert config.projects_root() == "/srv/projects"
    assert config.kit_stacks("canvas-workspace", "outline.py") == "/srv/projects/my-rig/devtools-stacks/canvas-workspace/outline.py"
    monkeypatch.setenv("ROOM_AUDIT_PROJECTS", "/the/audit/copy")
    assert config.projects_root() == "/the/audit/copy", "the audit's own old name is an alias, the environment beats the file"
    monkeypatch.setenv("LITELLM_MIRROR", "/mirror")
    assert config.litellm_mirror() == "/mirror"


def test_the_readers_that_carried_the_kit_path_follow_the_rig_conf(tmp_path):
    """review/independence, scout, the dispatcher's knobs and the audit's config no longer spell `/mnt/mega/free-llm/devtools-stacks`.
    Run in a process of its own: importing rigcore modules under another rig.conf must not leave them behind for the tests that follow."""
    import subprocess
    import sys
    conf = tmp_path / "rig.conf"
    conf.write_text("PROJECTS_ROOT=/srv/projects\nKIT_DIR=my-rig\n", encoding="utf-8")
    code = "\n".join([
        "import sys",
        "sys.path[:0] = [%r, %r, %r]" % (os.path.join(STACKS, "host-scripts"), os.path.join(ROOT, "core", "lib"), os.path.dirname(RIGCORE)),
        "import rigcore.dispatcher.knobs as knobs, rigcore.audit.config as audit, rigcore.review.independence as ind",
        "print(knobs.USAGE_MIRROR, knobs.ROUTER_CONFIG, audit.GUARD, audit.PROJECTS)",
        "print('/srv/projects/my-rig/devtools-stacks/litellm/guard.json' in ind.GUARD_PATHS, "
        "'/srv/projects/my-rig/devtools-stacks/litellm/quality-index.json' in ind.QUALITY_INDEX_PATHS)",
    ])
    env = {k: v for k, v in os.environ.items() if k not in (config.GOAL_DIR_NAME, "PROJECTS_ROOT", "ROOM_AUDIT_PROJECTS", "KIT_DIR", "LITELLM_MIRROR")}
    env["RIG_CONF"] = str(conf)
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    lines = done.stdout.splitlines()
    assert len(lines) == 2, done.stderr
    base = "/srv/projects/my-rig/devtools-stacks/litellm"
    assert lines[0].split() == [base + "/usage.json", base + "/config.yaml", base + "/guard.json", "/srv/projects"], lines[0]
    assert lines[1] == "True True", lines[1]


# ------------------------------------------------------------------------------------------------ the canvas's view of the tree

def test_a_canvas_path_is_one_function_and_follows_the_canvas_root(monkeypatch):
    monkeypatch.setattr(config, "CANVAS_PROJECT_ROOT", "/canvas")
    assert config.canvas_project_path("vicus") == "/canvas/vicus"
    assert config.canvas_project_path("libs/@foundation") == "/canvas/libs/@foundation"
    assert config.canvas_project_path("") == "/canvas"
    assert config.canvas_to_host("/canvas/.worktrees/abc/vicus", "/mnt/mega/") == "/mnt/mega/.worktrees/abc/vicus"
    assert config.canvas_to_host("/canvas", "/mnt/mega") == "/mnt/mega"
    assert config.canvas_to_host("/canvasx/vicus", "/mnt/mega") == "/canvasx/vicus", "only the root itself or a path under it"
    assert config.canvas_to_host("/elsewhere/vicus", "/mnt/mega") == "/elsewhere/vicus"
    assert config.canvas_to_host("", "/mnt/mega") == ""
    assert config.canvas_tree_path("/canvas/.worktrees/abcd/vicus")
    assert not config.canvas_tree_path("/workspace/vicus") and not config.canvas_tree_path("/canvas") and not config.canvas_tree_path("/canvas/a b")
    assert not config.canvas_tree_path("/canvas/x; rm -rf /")


def test_the_worktree_root_and_the_brief_tool_follow_the_canvas_root(tmp_path):
    import subprocess
    import sys
    code = ("import sys; sys.path.insert(0, %r); import rigcore.common.config as c; print(c.WORKTREE_ROOT, c.BRIEF_TOOL)" % RIGCORE.rsplit(os.sep, 1)[0])
    env = {k: v for k, v in os.environ.items() if k not in ("WORKTREE_ROOT", "BRIEF_TOOL")}
    env["CANVAS_PROJECT_ROOT"] = "/canvas/"
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert done.stdout.split() == ["/canvas/.worktrees", "/canvas/.tools/project-brief"], done.stderr


# ------------------------------------------------------------------------------------------------ no literal outside the owner

LITERALS = ("/workspace", "/mnt/mega", "/opt/data/cloud/mega", "/opt/stacks/oh-telegram/data/run-snapshots")

# rigcore file -> (substring of the literal, why it stays). `common/config.py` is the owner and holds every default.
ALLOWED = {
    "common/config.py": (("",), "the owner: every default of a place is spelled here, once"),
    "records.py": (("/opt/data/cloud/mega/Domains/.worktrees",), "WORKTREE_ROOT_WAS: the name of the root an old record was written under (a historical value, matched as it was written)"),
    "git.py": (("/workspace", "/projects", "/opt/data/cloud/mega/Domains", "/mnt/mega"), "VIEW_ROOTS_DEFAULT: the rig's known SPELLINGS of the tree (a registration may carry any of them whatever this process is configured with), held equal to sk-worktree's and rig-worktree-gc's lists by test_rigcore_git_safe_prune"),
}


def _strings_outside_docstrings(tree):
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docs.add(id(first.value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            yield node.lineno, node.value


def test_no_place_literal_comes_back_into_rigcore():
    found = []
    for here, dirs, files in os.walk(RIGCORE):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(here, name)
            rel = os.path.relpath(path, RIGCORE).replace(os.sep, "/")
            tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
            allowed, _why = ALLOWED.get(rel, (None, ""))
            for line, text in _strings_outside_docstrings(tree):
                if any(lit in text for lit in LITERALS) and not (allowed is not None and any(a in text for a in allowed)):
                    found.append("%s:%d %s" % (rel, line, text[:80].replace("\n", " ")))
    assert found == [], ("a place is read through rigcore.common.config (canvas_project_path / canvas_to_host / projects_root / kit_stacks / goal_dir), "
                         "or it is allowed in ALLOWED with the reason: %s" % found)


def test_the_two_projects_roots_do_not_share_a_name():
    """`CANON_ROOT` is the application host's path (config); a host script's own root is PROJECTS_ROOT - rig-worktree-gc used the other meaning."""
    clash = []
    for here, dirs, files in os.walk(os.path.join(STACKS, "host-scripts")):
        for name in files:
            path = os.path.join(here, name)
            try:
                text = open(path, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError):
                continue
            if re.search(r"^CANON_ROOT\s*=", text, re.M) or re.search(r"""rigconf\.get\(["']PROJECTS_ROOT["'][^\n]*\n[^\n]*CANON_ROOT""", text):
                clash.append(name)
    assert clash == [], clash



def test_the_host_scripts_that_had_a_canvas_root_literal_read_the_one_owner():
    for name in ("room-superseded-close", "canvas-worker-profiles", "task-forge", "review-server"):
        text = open(os.path.join(STACKS, "host-scripts", name), encoding="utf-8").read()
        code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        assert not re.search(r"""["']/workspace[/"']""", code), name
