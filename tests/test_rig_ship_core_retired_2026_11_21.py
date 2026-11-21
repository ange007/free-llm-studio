# -*- coding: utf-8 -*-
"""rig/rig-ship honours the core's list of retired install paths (core/install/retired.tsv).

Measured 2026-11-21: the core moved budget_gate.py, prune_guard.py, rating_match.py and tool_probe.py from lib/ to litellm/; rig-ship deploys file by
file (it never runs the core's install.sh), so the old copies in /usr/local/lib/free-llm stayed on the gateway until someone removed them by hand.
rig-ship now reads the core's own list from the pinned core/ of the commit it ships (the rig keeps no list of its own) and, on 104, backs each listed
path that exists up under /var/backups/free-llm-retired/<date>/ and removes it. Only exact listed paths; a path outside the manifest's roots, a `..`,
a glob, a path the core's manifest still installs or one the ship itself writes is refused. The dry run shows each retirement and changes nothing.

No host, no ssh: git and the transport are fakes; the host script itself is run for real against a temporary directory.
"""
import os
import shutil
import subprocess

import pytest

from test_rig_ship import BASE_SHA, CORE_COMMIT, CORE_TREE, DS, NEW_SHA, PIN_TEXT, RECORD_OK, FakeGit, rs
from test_rig_ship_hardening import ScriptedTr, ShipGit, journal_of, ship

needs_posix = pytest.mark.skipif(shutil.which("bash") is None or os.name == "nt", reason="needs bash and a POSIX file system")
TAB = "\t"
FOUR = ("budget_gate", "prune_guard", "rating_match", "tool_probe")
OLD_TOOL, CORE_TOOL = DS + "litellm/litellm-reload", "core/litellm/litellm-reload"
TOOL_LIVE = "/usr/local/bin/litellm-reload"
LIST = ("# retired\n\n" + "".join("{lib}/%s.py%smoved to {etc}\n" % (n, TAB) for n in FOUR)).encode()
MANIFEST = ("# manifest\n" + "".join("litellm/%s.py%s{etc}/%s.py%s644%smodule%s-\n" % (n, TAB, n, TAB, TAB, TAB) for n in FOUR)
            + "litellm/litellm-reload%s{prefix}/bin/litellm-reload%s755%stool%s-\n" % (TAB, TAB, TAB, TAB)).encode()
STALE = {"/usr/local/lib/free-llm/%s.py" % n for n in FOUR}


# ---- the list ------------------------------------------------------------------------------------------------------

def test_the_four_moved_modules_resolve_to_their_old_live_paths_on_104():
    good, bad = rs.core_retired(LIST.decode(), MANIFEST.decode())
    assert bad == [] and {p for p, _r in good} == STALE and all(r == "moved to {etc}" for _p, r in good)


def test_the_real_pinned_core_list_when_it_has_one_is_well_formed():
    # The pin lags the core: until core.pin moves onto the commit that adds install/retired.tsv the file is absent and nothing is retired.
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(here, "core", "install", "retired.tsv")
    if not os.path.exists(path):
        pytest.skip("the pinned core has no install/retired.tsv yet")
    with open(path, encoding="utf-8") as fh, open(os.path.join(here, "core", "install", "manifest.tsv"), encoding="utf-8") as mf:
        good, bad = rs.core_retired(fh.read(), mf.read())
    assert bad == [] and good


@pytest.mark.parametrize("raw", ["/usr/bin/passwd", "/etc/litellm/x.py", "{etc}/../shadow", "{etc}/a/../../x", "{prefix}/sbin/x", "{prefix}/lib/x",
                                 "{etc}/*.py", "{lib}/a?.py", "{lib}/[ab].py", "{lib}/", "{etc}/", "{etc}//x.py", "{lib}/a b.py", "{lib}/dir/", "x.py", ""])
def test_a_path_outside_the_roots_or_not_exact_is_refused(raw):
    good, bad = rs.core_retired("%s%swhy\n" % (raw, TAB), MANIFEST.decode())
    assert good == [] and [r for r, _w in bad] == [raw]


def test_a_path_the_core_manifest_still_installs_is_refused_and_a_repeat_is_listed_once():
    good, bad = rs.core_retired("{etc}/budget_gate.py%sx\n{lib}/a.py%sx\n{lib}/a.py%sagain\n" % (TAB, TAB, TAB), MANIFEST.decode())
    assert bad == [("{etc}/budget_gate.py", "the core's manifest still installs it")] and good == [("/usr/local/lib/free-llm/a.py", "x")]


def test_no_list_means_nothing_to_retire():
    assert rs.core_retired("", "") == ([], []) and rs.core_retired(None, None) == ([], [])


# ---- the host script, run for real against a temporary directory ---------------------------------------------------

@needs_posix
def test_the_script_backs_a_listed_file_up_mirrored_and_removes_it_and_touches_nothing_else(tmp_path):
    lib = tmp_path / "usr" / "local" / "lib" / "free-llm"
    lib.mkdir(parents=True)
    (lib / "gone.py").write_text("old gate\n")
    (lib / "unlisted.py").write_text("stale but unlisted\n")
    (lib / "adir").mkdir()
    (lib / "adir" / "f").write_text("inside\n")
    backup = tmp_path / "backups"
    paths = [str(lib / "gone.py"), str(lib / "never-existed.py"), str(lib / "adir")]
    proc = subprocess.run(["bash", "-c", rs.script_retire(paths, backup_dir=str(backup))], capture_output=True, text=True)
    out = proc.stdout
    assert proc.returncode == 1 and "KEPT %s (a directory)" % (lib / "adir") in out        # a directory is never removed: the exit says so
    assert not (lib / "gone.py").exists() and "GONE %s" % (lib / "never-existed.py") in out
    saved = [p for p in backup.rglob("*") if p.is_file()]
    assert len(saved) == 1 and saved[0].read_text() == "old gate\n"
    assert str(saved[0]).endswith(str(lib / "gone.py")) and saved[0].relative_to(backup).parts[0].count("-") == 2     # <date>/<the path mirrored>
    assert (lib / "unlisted.py").read_text() == "stale but unlisted\n" and (lib / "adir" / "f").exists()
    # the same file back the same day: a second backup beside the first, never an overwrite
    (lib / "gone.py").write_text("again\n")
    proc = subprocess.run(["bash", "-c", rs.script_retire([str(lib / "gone.py")], backup_dir=str(backup))], capture_output=True, text=True)
    assert proc.returncode == 0 and len([p for p in backup.rglob("*") if p.is_file()]) == 2


def test_the_script_has_no_glob_no_find_and_removes_only_what_it_was_handed():
    script = rs.script_retire(["/usr/local/lib/free-llm/a b.py"])
    assert "'/usr/local/lib/free-llm/a b.py'" in script and "find " not in script and "rm -rf" not in script and " -r " not in script


# ---- the plan and the ship -----------------------------------------------------------------------------------------

def retire_git(list_blob=LIST, manifest_blob=MANIFEST, pin=True):
    blobs = {(BASE_SHA, OLD_TOOL): b"old\n", (NEW_SHA, CORE_TOOL): b"new\n", (NEW_SHA, "core/install/retired.tsv"): list_blob,
             (NEW_SHA, "core/install/manifest.tsv"): manifest_blob}
    trees = {}
    if pin:
        blobs[(NEW_SHA, "core.pin")] = PIN_TEXT
        trees[(NEW_SHA, "core")] = CORE_TREE
    changes = [("A", CORE_TOOL), ("D", OLD_TOOL), ("A", "core/install/retired.tsv"), ("A", "core/install/manifest.tsv")]
    return ShipGit(changes, blobs, trees=trees)


class Live:
    """live_md5s: the tool is old before the ship and new after; a retired path is there (some md5) unless `gone` names it."""

    def __init__(self, gone=()):
        self.gone, self.calls, self.asked = set(gone), 0, []

    def __call__(self, tr, items, tolerant=False):
        self.calls += 1
        out = {}
        for it in items:
            if it.path == rs.CORE_RETIRED_LIST:
                self.asked.append(it.live)
                out[(it.host, it.live)] = None if it.live in self.gone else rs.md5_of(b"stale\n")
            else:
                out[(it.host, it.live)] = rs.md5_of(b"old\n" if self.calls == 1 else b"new\n")
        return out


class RetireTr(ScriptedTr):
    def run(self, host, script, stdin=None, timeout=0):
        if script.startswith("backup="):
            self.ran.append((host, script))
            return self.fail.get("retire", 0), "".join("RETIRED %s -> /var/backups/x\n" % p for p in STALE)
        rc, out = super().run(host, script, stdin=stdin, timeout=timeout)
        if "GATEWAY-HTTP" in script:
            out += "CORE_PIN %s\n" % CORE_COMMIT
        return rc, out


def run_ship(monkeypatch, tmp_path, argv, live, git=None, tr=None):
    tr = tr or RetireTr()
    rc, tr = ship(monkeypatch, tmp_path, tr=tr, live=live, argv=argv, git=git or retire_git(), pin_live=lambda t, tolerant=False: None)
    return rc, tr


def test_a_dry_run_lists_every_retirement_and_changes_nothing(monkeypatch, capsys, tmp_path):
    live = Live(gone=["/usr/local/lib/free-llm/tool_probe.py"])
    rc, tr = run_ship(monkeypatch, tmp_path, ["NEW", "--dry-run"], live)
    out = capsys.readouterr().out
    assert rc == 0, out
    for n in FOUR[:3]:
        assert any(("/usr/local/lib/free-llm/%s.py" % n) in ln and "retire: backup under /var/backups/free-llm-retired/<date>" in ln for ln in out.splitlines()), out
    assert any("tool_probe.py" in ln and "already gone" in ln for ln in out.splitlines())
    assert sorted(live.asked) == sorted(STALE)
    assert not tr.scripts("backup=") and not tr.scripts("rm -f") and not tr.scripts("cp -a")           # nothing was removed, copied or written


def test_a_ship_retires_the_listed_paths_after_the_writes_and_records_it(monkeypatch, capsys, tmp_path):
    rc, tr = run_ship(monkeypatch, tmp_path, ["NEW", "--yes"], Live(gone=["/usr/local/lib/free-llm/tool_probe.py"]))
    out = capsys.readouterr().out
    assert rc == 0, out
    mine = [(h, s) for h, s in tr.ran if s.startswith("backup=")]
    assert len(mine) == 1 and mine[0][0] == "104"
    script = mine[0][1]
    for n in FOUR[:3]:
        assert "/usr/local/lib/free-llm/%s.py" % n in script
    assert "tool_probe.py" not in script and "backup=/var/backups/free-llm-retired" in script        # a path already gone is not handed to the host
    order = [i for i, (_h, s) in enumerate(tr.ran) if "w() {" in s or s.startswith("backup=")]
    assert len(order) == 2 and "w() {" in tr.ran[order[0]][1]                                          # the file writes come first
    assert [e for e in journal_of(tmp_path) if e["event"] == "retire"][0]["paths"] == sorted(STALE - {"/usr/local/lib/free-llm/tool_probe.py"})
    assert "retired install path(s)" in out


def test_a_failing_retirement_fails_the_ship_and_leaves_installed_alone(monkeypatch, capsys, tmp_path):
    recorded = []
    rc, tr = ship(monkeypatch, tmp_path, tr=RetireTr(retire=1), live=Live(), argv=["NEW", "--yes"], git=retire_git(),
                  pin_live=lambda t, tolerant=False: None, record=lambda *a, **k: recorded.append(a) or dict(RECORD_OK))
    assert rc == rs.jr().WRITE_FAILED and recorded == [] and "SHIP FAILED" in capsys.readouterr().out


def test_a_ship_without_a_list_or_without_core_retires_nothing(monkeypatch, capsys, tmp_path):
    live = Live()
    rc, tr = run_ship(monkeypatch, tmp_path, ["NEW", "--dry-run"], live, git=retire_git(list_blob=b"", manifest_blob=b""))
    out = capsys.readouterr().out
    assert rc == 0 and "retire:" not in out and live.asked == [] and not tr.scripts("backup=")
    git = ShipGit([("M", DS + "host-scripts/review-server")], {(BASE_SHA, DS + "host-scripts/review-server"): b"old\n",
                                                                (NEW_SHA, DS + "host-scripts/review-server"): b"new\n",
                                                                (NEW_SHA, "core/install/retired.tsv"): LIST})
    live = Live()
    rc, tr = run_ship(monkeypatch, tmp_path, ["NEW", "--dry-run"], live, git=git)
    assert rc == 0 and live.asked == []                                                                # no core change in this ship: the list is not read


def test_a_bad_row_a_manifest_overlap_or_a_path_the_ship_writes_refuses_the_ship_before_any_host_is_read(monkeypatch, capsys, tmp_path):
    for bad in ("/usr/bin/passwd", "{etc}/../x", "{lib}/*.py", "{prefix}/bin/litellm-reload"):
        live = Live()
        git = retire_git(list_blob=("%s%swhy\n" % (bad, TAB)).encode())
        rc, tr = run_ship(monkeypatch, tmp_path, ["NEW", "--dry-run"], live, git=git, tr=RetireTr())
        out = capsys.readouterr().out
        assert rc == 2 and "REFUSED" in out and "core/install/retired.tsv" in out and bad in out and live.calls == 0, (bad, out)
