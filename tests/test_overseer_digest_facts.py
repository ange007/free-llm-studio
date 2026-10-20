"""rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults.

Ten of twenty drafts triaged on 2026-10-18 came from four digest lines that read as a contradiction while being true:
lane-alias rows listed as deployments, fault counts labelled "today" / "in the window", "task files touched" read from
mtimes in one repo, and a shared lane probe printed as "not re-probed". The digest is built from fixture files here;
no host, no network."""
import json
import os
import subprocess
import time

import conftest
import overseer_facts as of

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-overseer")

GUARD = {"written": 1789494710,
         "lanes": {"code": {"verdict": "ok", "seconds": 71.7, "served": "nvidia_nim/z-ai/glm-5.3-flash", "detail": "3 live calls, 1 failed"},
                   "plan": {"verdict": "slow", "seconds": 70.6, "served": "nvidia_nim/z-ai/glm-5.3-flash", "detail": "tool call"},
                   "review": {"verdict": "slow", "seconds": 70.6, "served": "nvidia_nim/z-ai/glm-5.3-flash",
                              "answered_by": "plan",
                              "detail": "same head+params as plan - not re-probed: tool call"},
                   "reasoning": {"verdict": "dead", "seconds": 15.8, "served": "x/y", "detail": "closed"}},
         "floors": {"plan": 60, "code": 60, "review": 60, "reasoning": 60, "fast": 30, "bulk": 35},
         "usable_lanes": ["code", "plan"], "recommended_lane": "code", "paused_until": 0}
HEALTH = {"written": int(time.time()), "windows": {"fast_minutes": 30, "slow_hours": 24},
          "client_faults": {"day": 2, "window": 0, "reasons": {"Exception": 2}}}
SPEND = {"totals": {"requests": 900, "ok": 40, "failed": 860, "tokens": 5, "spend": 0.0},
         "models": {"reasoning": {"requests": 811, "failed": 811, "spend": 0.0},
                    "review": {"requests": 4, "failed": 4, "spend": 0.0},
                    "nvidia_nim/z-ai/glm-5.3-flash": {"requests": 80, "failed": 40, "spend": 0.0},
                    "gemini-2.5-flash": {"requests": 5, "failed": 5, "spend": 0.0}}}


def git(root, *args, env=None):
    full = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@l", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@l")
    full.update(env or {})
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, env=full)
    assert done.returncode == 0, done.stderr
    return done.stdout


def project(root, files, when=None):
    root.mkdir(parents=True, exist_ok=True)
    if not (root / ".git").is_dir():
        git(root, "init", "-q", "-b", "main")
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    stamp = {"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when} if when else {}
    git(root, "commit", "-q", "-m", "c", env=stamp)


def digest(tmp_path, monkeypatch, guard=GUARD, health=HEALTH, spend=SPEND):
    rig = tmp_path / "mega" / "free-llm"
    lit = rig / "devtools-stacks" / "litellm"
    lit.mkdir(parents=True, exist_ok=True)
    (lit / "guard.json").write_text(json.dumps(guard))
    (lit / "health.json").write_text(json.dumps(health))
    module = conftest._load_module_from_path(
        SCRIPT, "rig_overseer", {"LITELLM_URL": "http://127.0.0.1:9", "RIG_ROOT": str(rig), "PROJECTS_ROOT": str(tmp_path / "mega"),
                                 "PANEL_URL": "http://127.0.0.1:9"})
    monkeypatch.setattr(module, "panel", lambda path: None)
    monkeypatch.setattr(module, "spend_by_model", lambda now: (spend, ""))
    return module.build_digest(int(time.time()))[0], rig


def test_lane_alias_rows_are_one_line_and_never_ranked_as_deployments(tmp_path, monkeypatch):
    text, _rig = digest(tmp_path, monkeypatch)
    block = text.split("BLOCK B")[1].split("LANES")[0]
    ranked = [row for row in block.splitlines() if " req " in row]
    assert not [r for r in ranked if r.strip().startswith(("reasoning", "review"))], "an alias is not a deployment: %s" % ranked
    assert any("nvidia_nim/z-ai/glm-5.3-flash" in r for r in ranked) and any("gemini-2.5-flash" in r for r in ranked)
    assert "failed before a deployment answered: 815 (815 req filed under a lane alias: reasoning 811, review 4)" in block
    assert "attributed to NO deployment" not in block, "the aliases account for the gap, so no residual is claimed"


def test_the_fault_counts_name_the_windows_they_cover(tmp_path, monkeypatch):
    text, _rig = digest(tmp_path, monkeypatch)
    line = [row for row in text.splitlines() if row.startswith("FAULTS THAT NEVER LEFT THE PROXY")][0]
    assert "2 in the last 24 h" in line and "today" not in line and "in the window" not in line
    assert "0 in the fast window (its width is not in this health.json)" in line, "an older health.json cannot name the width, and says so"
    health = dict(HEALTH, client_faults=dict(HEALTH["client_faults"], window_minutes=360))
    text, _rig = digest(tmp_path, monkeypatch, health=health)
    assert "0 in the last 360 min" in text, "read from health.json when it is there"


def test_a_shared_probe_reads_as_probed_once_not_as_a_missing_probe(tmp_path, monkeypatch):
    text, _rig = digest(tmp_path, monkeypatch)
    lanes = text.split("LANES (model-guard")[1]
    assert "not re-probed" not in lanes
    assert "probed once for plan, review (same request): tool call" in lanes
    assert "answered by plan's probe (same request, asked once)" in lanes
    assert "3 live calls, 1 failed" in lanes, "a lane with its own probe keeps its own detail"


def test_the_guard_wording_of_an_inherited_row_without_a_mark_is_stripped():
    row = {"detail": "same head+params as plan - not re-probed this lap: timed out"}
    assert of.lane_tail("review", row, {}) == "timed out"


def test_task_files_are_counted_from_commits_in_every_repo_not_from_mtimes(tmp_path, monkeypatch):
    mega = tmp_path / "mega"
    old = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 5 * 86400))
    project(mega / "free-llm", {"docs/TASKS/proposed/old-draft.md": "x\n", "docs/TASKS/done/old.md": "x\n"}, when=old)
    project(mega / "free-llm", {"docs/TASKS/proposed/rig-overseer-new.md": "x\n"})
    project(mega / "vicus", {"docs/TASKS/vicus-e2e-60.md": "x\n"})
    (mega / "vicus" / "docs" / "TASKS" / "done").mkdir()
    git(mega / "vicus", "mv", "docs/TASKS/vicus-e2e-60.md", "docs/TASKS/done/vicus-e2e-60.md")
    git(mega / "vicus", "commit", "-q", "-m", "close")
    project(mega / "components" / "pie-js", {"docs/TASKS/pie-1.md": "x\n"}, when=old)
    project(mega / "no-tasks", {"README.md": "x\n"})
    # ten files whose mtime a checkout just rewrote, with no commit: the old line counted them all
    for n in range(10):
        (mega / "free-llm" / "docs" / "TASKS" / ("touched-%d.md" % n)).write_text("y\n")
    text, _rig = digest(tmp_path, monkeypatch)
    block = text.split("TASK FILE COMMITS")[1].split("NIGHTLY BENCH")[0].split("NOTIFIERS")[0]
    assert "at the HEAD of 3 repo(s)" in block, "the rig, the project, and the grouped project; not the repo with no docs/TASKS"
    assert "free-llm" in block and "1 drafted, 0 queued, 0 closed, 0 rejected" in block, "the 5-day-old commit is outside the window"
    assert "vicus" in block and "2 commit(s): 0 drafted, 1 queued, 1 closed, 0 rejected" in block, "a project's own tree is read"
    assert "pie-js" not in block and "touched-" not in block and "TASK FILES TOUCHED" not in text


def test_a_window_with_no_task_commit_says_none(tmp_path, monkeypatch):
    old = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 5 * 86400))
    project(tmp_path / "mega" / "free-llm", {"docs/TASKS/a.md": "x\n"}, when=old)
    text, _rig = digest(tmp_path, monkeypatch)
    assert "  none" in text.split("TASK FILE COMMITS")[1].split("\n\n")[0]
