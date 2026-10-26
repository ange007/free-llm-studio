"""Secret copies in MEGA's local trash (task rig-host-2026-10-25-secret-shaped-files-in-project-trees-are-world-readable): `.debris` holds a
copy of every file a sync replaced or deleted, so a `hooks.env` or an `oauth-private.key` outlives its file. rig-apphost-gc (VM 105, hourly)
deletes the secret-shaped ones - the shapes `secretmask` and shared-perms-guard know - once they are older than the registry's
`sync.debris_secret_keep_days`; nothing else of the trash. Fixture trees only: nothing here reads a host.
"""
import os
import sys
import time
from collections import namedtuple

import pytest

import conftest

APP_HOST = conftest.REPO_ROOT + "/devtools-stacks/app-host-scripts"
sys.path.insert(0, APP_HOST)
sys.path.insert(0, conftest.REPO_ROOT + "/devtools-stacks/host-scripts")
sys.path.insert(0, conftest.REPO_ROOT + "/devtools-stacks/rig-core/rigcore/common")      # `secretmask` by bare name, as beside the scripts on the host

SECRET = "TOP-SECRET-VALUE-0123456789"
DAY = 86400
St = namedtuple("St", "st_mtime st_ctime")


def _gc():
    return conftest._load_module_from_path(APP_HOST + "/rig-apphost-gc", "rig_apphost_gc_debris", {})


def put(path, text="x"):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w") as handle:
        handle.write(text)
    return str(path)


@pytest.fixture()
def projects(tmp_path):
    root = tmp_path / "Domains"
    put(root / "free-llm-studio/.debris/2026-10-18/hooks.env", SECRET)
    put(root / "free-llm-studio/.debris/2026-10-21/hooks.env", SECRET)
    put(root / "free-llm-studio/.debris/2026-10-21/notes.md", "keep me")
    put(root / "kontrl/.debris/2026-10-18/oauth-private.key", SECRET)
    put(root / "kontrl/.debris/2026-10-18/.env.example", "A=1")                 # an example holds nothing secret
    put(root / "kontrl/.debris/2026-10-18/deep/dir/id_ed25519", SECRET)
    put(root / "libs/php-foundation/.debris/2026-10-18/staging.env", SECRET)    # a project inside a container has its own trash
    put(root / "kontrl/.env", SECRET)                                           # the live file is not the trash's business
    put(root / "kontrl/storage/.debris/x.env", SECRET)                          # a `.debris` that is not a unit's root is not MEGA's
    put(root / "elsewhere/outside.env", SECRET)
    os.symlink(str(root / "elsewhere"), str(root / "kontrl/.debris/linked"))     # a link out of the trash is never followed
    os.symlink(str(root / "elsewhere/outside.env"), str(root / "kontrl/.debris/2026-10-18/link.env"))
    return root


def names(plan, root):
    return sorted(os.path.relpath(path, str(root)).replace(os.sep, "/") for path, _days in plan)


def test_only_secret_shaped_regular_files_of_a_units_trash_older_than_the_retention_are_planned(projects):
    gc = _gc()
    later = time.time() + 10 * DAY
    assert names(gc.plan_debris(str(projects), 7, later), projects) == [
        "free-llm-studio/.debris/2026-10-18/hooks.env", "free-llm-studio/.debris/2026-10-21/hooks.env",
        "kontrl/.debris/2026-10-18/deep/dir/id_ed25519", "kontrl/.debris/2026-10-18/oauth-private.key",
        "libs/php-foundation/.debris/2026-10-18/staging.env"]
    assert gc.plan_debris(str(projects), 7, time.time()) == []                    # nothing is a week old yet


def test_a_copy_is_never_judged_older_than_its_newest_evidence():
    gc = _gc()
    now = 1_800_000_000.0
    assert gc.debris_age_days(St(now - 20 * DAY, now - 20 * DAY), now) == 20
    assert gc.debris_age_days(St(now - 20 * DAY, now - 1 * DAY), now) == 1          # MEGA moved it in yesterday: ctime
    assert gc.debris_age_days(St(now - 20 * DAY, now - 20 * DAY), now, now - 2 * DAY) == 2   # the date folder says later


def test_a_dry_run_lists_names_and_removes_nothing_and_prints_no_content(projects, capsys):
    gc = _gc()
    assert gc.gc_debris(dry_run=True, now=time.time() + 10 * DAY, root=str(projects), keep_days=7) is False
    out = capsys.readouterr().out
    assert "would remove secret copy kontrl/.debris/2026-10-18/oauth-private.key" in out and "5 secret copies would go" in out
    assert SECRET not in out and "notes.md" not in out and ".env.example" not in out
    assert os.path.isfile(str(projects / "kontrl/.debris/2026-10-18/oauth-private.key"))


def test_a_real_run_removes_only_those_journals_names_and_tidies_empty_date_folders(projects, tmp_path, capsys, monkeypatch):
    gc = _gc()
    journal = tmp_path / "journal.log"
    monkeypatch.setattr(gc, "DEBRIS_JOURNAL", str(journal))
    assert gc.gc_debris(now=time.time() + 10 * DAY, root=str(projects), keep_days=7) is False
    out = capsys.readouterr().out
    assert SECRET not in out
    left = sorted(os.path.relpath(os.path.join(b, f), str(projects)).replace(os.sep, "/") for b, _d, fs in os.walk(str(projects)) for f in fs)
    assert left == ["elsewhere/outside.env", "free-llm-studio/.debris/2026-10-21/notes.md", "kontrl/.debris/2026-10-18/.env.example",
                    "kontrl/.debris/2026-10-18/link.env", "kontrl/.env", "kontrl/storage/.debris/x.env"]
    assert not os.path.exists(str(projects / "libs/php-foundation/.debris/2026-10-18")) and os.path.isdir(str(projects / "libs/php-foundation/.debris"))
    text = journal.read_text()
    assert text.count("removed ") == 5 and "kontrl/.debris/2026-10-18/oauth-private.key" in text and SECRET not in text
    assert open(str(projects / "elsewhere/outside.env")).read() == SECRET            # the link's target is untouched


def test_the_debris_flag_runs_only_this_step(projects, capsys, monkeypatch):
    gc = _gc()
    monkeypatch.setattr(gc, "projects_root", lambda: str(projects))
    monkeypatch.setattr(gc, "debris_keep_days", lambda: 1e-9)                      # everything the fixture made counts as old
    monkeypatch.setattr(gc, "gc_slots", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no other step runs")))
    assert gc.main(["--debris", "--dry-run"]) == 0
    assert "would remove secret copy" in capsys.readouterr().out


def test_the_retention_is_a_registry_setting_with_a_rig_conf_name_for_a_host_without_one():
    import rigcore.common.settings as settings
    import slotenv
    gc = _gc()
    item = settings.BY_KEY["sync.debris_secret_keep_days"]
    assert item.default == gc.DEFAULT_DEBRIS_DAYS == 7 and (item.min, item.max) == (1, 365) and item.uk and item.hint_uk
    assert slotenv._RIG_CONF_KEYS["sync.debris_secret_keep_days"] == "DEBRIS_SECRET_KEEP_DAYS"
    assert "DEBRIS_SECRET_KEEP_DAYS" in open(conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig.conf.example", encoding="utf-8").read()
