"""Checks against litter in the projects area (audit 2026-11-25): the junk set (rule 3), the report-only main-checkout finding (rule 2), the root sweep
(rule 5) and the default sync ignore lines (rule 6). Tier 1, no network, nothing outside tmp_path."""
import os
import subprocess
import time

import conftest  # noqa: F401
import rigcore.common.projectsource as projectsource
import rigcore.common.rootsweep as rootsweep
import rigcore.gate.hygiene as hygiene
import rigcore.git as git

DAY = 86400.0


# ----------------------------------------------------------------------------------------------------------------- rule 3: the junk set

def test_the_junk_set_names_backups_scratch_and_logs_at_any_depth():
    lines = list(git.HYGIENE_JUNK_DEFAULT)
    for path in (".env.bak-ssr", "a/b/.env.bak", "x.bak", "x.bak2", "m.orig", "m.rej", "run.log", "a/b/c.log"):
        assert hygiene.path_is_junk(path, lines), path


def test_ordinary_files_are_not_junk():
    lines = list(git.HYGIENE_JUNK_DEFAULT)
    for path in ("src/main.py", "docs/plans/plan.md", "README.md", ".env.example", "tmp.py", "templates/template.txt", "tmp-notes.md", "src/game/scratch-card.ts", "docs/scratchpad.md"):
        assert not hygiene.path_is_junk(path, lines), path


# ------------------------------------------------------------------------------------------ rule 2: new files in the main checkout (report only)

def test_main_litter_lists_only_root_files_newer_than_the_room_and_not_declared_or_config():
    since = 1000
    text = "\n".join(["1500\tPLAN-x.md", "1500\tOPEN_WORK.md", "999\told-notes.md", "1000\tat-start.md", "2000\tdocs/deep.md",
                      "2000\tpackage.json", "2000\tdeclared.json", "abc\tbad.md", "nonsense"])
    assert hygiene.main_litter_parse(text, since, {"declared.json"}) == ["OPEN_WORK.md", "PLAN-x.md", "at-start.md"]


def test_main_litter_is_advisory_and_deletes_nothing(monkeypatch):
    assert "main_litter" in hygiene.ADVISORY_KINDS
    row = {"created": "2026-11-25T10:00:00.000Z"}
    seen = []
    since = hygiene.created_epoch(row["created"])
    assert since > 0 and hygiene.created_epoch("") == 0 and hygiene.created_epoch("garbage") == 0
    monkeypatch.setattr(hygiene, "task_own_files", lambda cid: [])
    monkeypatch.setattr(hygiene._canvas, "oh_post", lambda path, body: seen.append(body["command"]) or {"stdout": "%d\tPLAN-a.md\n%d\tstale.md\n" % (since + 5, since - 5)})
    found = hygiene.main_litter_findings("cid", row, ["proj"])
    assert [(f["project"], f["path"], f["kind"]) for f in found] == [("proj", "PLAN-a.md", "main_litter")]
    assert hygiene.split_findings(found) == ([], found)                         # never blocks, never handed back to the room
    assert hygiene.main_litter_findings("cid", {}, ["proj"]) == []              # no start time: nobody is blamed
    assert len(seen) == 1 and "ls-files --others" in seen[0] and " rm " not in seen[0] and "git rm" not in seen[0]


def test_the_command_reads_untracked_root_files_of_a_real_checkout(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "PLAN-new.md").write_text("x")
    (repo / "sub").mkdir()
    (repo / "sub" / "deep.md").write_text("x")
    out = subprocess.run(["bash", "-c", hygiene.MAIN_LITTER_CMD % str(repo)], capture_output=True, text=True).stdout
    assert [l.split("\t")[1] for l in out.splitlines()] == ["PLAN-new.md"]
    assert hygiene.main_litter_parse(out, 0) == ["PLAN-new.md"]


# ----------------------------------------------------------------------------------------------------------------- rule 5: the root sweep

def _make_root(tmp_path):
    root = tmp_path / "projects"
    now = time.time()
    for rel, age in ((".agent-trees/old-shot", 30), (".agent-trees/fresh-shot", 1), (".salvage/old-save", 20)):
        d = root / rel
        (d / "node_modules").mkdir(parents=True)                                # an install only: no work in it (`treekeep.INSTALL_ONLY`)
        (d / "node_modules" / "f.txt").write_text("x")
        for p in (d / "node_modules" / "f.txt", d / "node_modules", d):
            os.utime(p, (now - age * DAY, now - age * DAY))
    (root / "real-project" / ".git").mkdir(parents=True)
    (root / "libs" / "inner").mkdir(parents=True)
    (root / "project").mkdir()
    (root / "test_setup").mkdir()
    (root / "stray.txt").write_text("x")
    (root / ".worktrees").mkdir()
    return root, now


def test_the_sweep_lists_stale_scratch_and_unknown_items_with_age(tmp_path):
    root, now = _make_root(tmp_path)
    got = {item["path"]: item for item in rootsweep.sweep_root(str(root), 7, now)}
    assert sorted(got) == [".agent-trees/old-shot", ".salvage/old-save", "stray.txt", "test_setup"]
    assert got[".agent-trees/old-shot"]["kind"] == "scratch" and 29.9 < got[".agent-trees/old-shot"]["age_days"] < 30.1
    assert got["test_setup"]["kind"] == got["stray.txt"]["kind"] == "unknown"
    assert rootsweep.sweep_root(str(root), 7, now)[0]["age_days"] >= rootsweep.sweep_root(str(root), 7, now)[-1]["age_days"]


def test_the_sweep_deletes_nothing_unless_the_setting_is_on_and_never_an_unknown_item(tmp_path):
    root, now = _make_root(tmp_path)
    entries = rootsweep.sweep_root(str(root), 7, now)
    removed, kept = rootsweep.remove_stale(str(root), entries, False)
    assert removed == [] and len(kept) == 4 and (root / ".agent-trees" / "old-shot").exists()
    removed, kept = rootsweep.remove_stale(str(root), entries, True)
    assert sorted(removed) == [".agent-trees/old-shot", ".salvage/old-save"]
    assert not (root / ".agent-trees" / "old-shot").exists() and (root / ".agent-trees" / "fresh-shot").exists()
    assert (root / "test_setup").exists() and (root / "stray.txt").exists()


def test_a_scratch_tree_holding_work_is_kept(tmp_path):
    root, now = _make_root(tmp_path)
    tree = root / ".agent-trees" / "old-shot"
    subprocess.run(["git", "init", "-q", str(tree)], check=True)
    (tree / "work.py").write_text("print(1)")                                   # untracked, not generated: work
    later = now + 60 * DAY                                                     # the files git just wrote are old by then
    removed, kept = rootsweep.remove_stale(str(root), rootsweep.sweep_root(str(root), 7, later), True)
    assert ".agent-trees/old-shot" not in removed and any(path == ".agent-trees/old-shot" and "git tree" in why for path, why in kept)


def test_a_plain_file_in_salvage_is_never_deleted(tmp_path):
    root, now = _make_root(tmp_path)
    saved = root / ".salvage" / "room.tgz"
    saved.write_text("x")
    os.utime(saved, (now - 30 * DAY, now - 30 * DAY))
    removed, kept = rootsweep.remove_stale(str(root), rootsweep.sweep_root(str(root), 7, now), True)
    assert ".salvage/room.tgz" not in removed and saved.exists()


def test_the_sweep_settings_default_to_report_only(monkeypatch):
    reg = conftest.registry()
    assert reg.BY_KEY["projects.litter_delete"].default is False
    assert reg.BY_KEY["projects.litter_min_age_days"].default == 7


# ----------------------------------------------------------------------------------------------------------------- rule 6: the sync ignore default

def test_the_default_sync_ignore_carries_the_litter_names():
    lines = projectsource.default_lines()
    for line in ("*.bak*", ".env.bak*", "*.orig", "*.rej", "*.log", ".agent-trees/", ".salvage/", "node_modules/"):
        assert line in lines, line
    assert projectsource.parse_list(lines, includes=False)[1] == []             # the reader refuses none of them


def test_an_owners_own_list_is_not_overridden(tmp_path):
    store = tmp_path / "settings.json"
    store.write_text('{"sync_ignore": ["only-this"]}')
    assert projectsource.global_lines(str(store)) == ["only-this"]
