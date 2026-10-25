"""The sync-unit registry, the global ignore list and its translators (design 2026-10-25 project sources and sync, 3.1, 3.3, 3.4; s4).

`rigcore.common.projectsource` is the one reader. These tests hold: the list's format (shapes, normalisation, refusals), the MEGAcmd and rclone
translations, the comparison BY MEANING that the migration check uses (BOM, CRLF, duplicates, nested files), the seed of the registry (today's
MEGAcmd pairs, kontrl-mobile included) and that a unit imported from its own .megaignore regenerates to the same meaning: no write.
"""
import os

import pytest

import rigcore.common.projectlist as projectlist
import rigcore.common.projectsource as ps


def test_the_global_list_parses_without_a_refusal_and_carries_no_secret_shape():
    rules, refused = ps.parse_list(ps.global_lines(), includes=False)
    assert refused == [] and len(rules) > 150
    patterns = {r[2] for r in rules}
    for carried in (".env", "*.key", "*.pem", "keys.md", "composer.lock", "package-lock.json"):   # 3.3: secrets and locks are carried
        assert carried not in patterns, carried
    when = {(r[3][1], r[2]) for r in rules if r[3][0] == "when"}
    assert {("pubspec.yaml", ".dart_tool"), ("pubspec.yaml", "build"), ("composer.json", "vendor"), ("artisan", "storage/framework"),
            ("artisan", "storage/logs"), ("artisan", "bootstrap/cache")} <= when


@pytest.mark.parametrize("line, rule", [
    ("node_modules/", ("-", "dir", "node_modules")), ("*.log", ("-", "name", "*.log")), ("storage/logs/", ("-", "dirpath", "storage/logs")),
    ("a/b", ("-", "path", "a/b")), ("/tmp/", ("-", "dirpath", "tmp")), ("/hot", ("-", "path", "hot")), ("**/x", ("-", "name", "x")),
    ("x/**", ("-", "dir", "x")), ("!keep.me", ("+", "name", "keep.me")), ("mega:-fsG:odd", ("-", "mega", "-fsG:odd")),
])
def test_each_line_shape(line, rule):
    assert ps.parse_line(line)[:3] == rule
    assert ps.parse_line(ps.format_rule(ps.parse_line(line))) == ps.parse_line(line)      # format is parse's inverse


@pytest.mark.parametrize("line", ["a/**/b", "[Dd]esktop.ini", "\\#*\\#", "/"])
def test_a_shape_no_engine_reads_alike_is_refused(line):
    with pytest.raises(ps.SourceRefused):
        ps.parse_line(line)


def test_the_global_list_refuses_a_re_include():
    assert ps.parse_list(["x/", "!x/keep"], includes=False)[1] and not ps.parse_list(["x/", "!x/keep"])[1]


def test_megaignore_is_compared_by_meaning_bom_crlf_duplicates_and_aliases():
    text = "\ufeff-:Thumbs.db\r\n# a comment\r\n-dnG:node_modules\r\n-anG:Thumbs.db\r\n-dpG:storage/logs\r\n-dnG:node_modules\r\n-fnG:*.log\r\n"
    rules, widened = ps.parse_mega(text, dir_exists=lambda name: False)
    assert ps.meaning(rules) == ps.meaning([("-", "name", "Thumbs.db", ("", "")), ("-", "dir", "node_modules", ("", "")),
                                            ("-", "dirpath", "storage/logs", ("", "")), ("-", "name", "*.log", ("", ""))])
    assert widened == ["-fnG:*.log"]
    regenerated = ps.render_megaignore(rules)[""]
    assert ps.meaning(ps.parse_mega(regenerated)[0]) == ps.meaning(rules) and regenerated.startswith("# Generated")


def test_a_file_only_rule_stays_mega_only_when_a_directory_of_that_name_exists():
    rules, widened = ps.parse_mega("-fnG:cache\n", dir_exists=lambda name: name == "cache")
    assert rules == [("-", "mega", "-fnG:cache", ("", ""))] and widened == []
    assert ps.render_rclone(rules) == "\n"                                     # MEGA only: no rclone line


def test_rclone_filter_is_reversed_and_spells_each_shape():
    rules = ps.parse_list(["node_modules/", "*.log", "storage/logs/", "/hot", "!keep.log", "[in sub]", "cache/"])[0]
    lines = ps.render_rclone(rules).splitlines()
    assert lines[:2] == ["- /sub/cache/**", "- /sub/**/cache/**"]                # the last rule first: rclone takes the first match
    assert "+ keep.log" in lines and lines.index("+ keep.log") < lines.index("- *.log")
    assert {"- node_modules/**", "- *.log", "- *.log/**", "- /storage/logs/**", "- /hot", "- /hot/**"} <= set(lines)


def _tree(tmp_path, files):
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")
    return str(tmp_path)


def test_a_unit_imported_from_its_files_regenerates_them_by_meaning(tmp_path):
    root = _tree(tmp_path, {
        "libs/.megaignore": "\ufeff-:Thumbs.db\r\n-dnG:node_modules\r\n-fnG:*.log\r\n-dpG:.claude/worktrees\r\n",
        "libs/@foundation/.megaignore": "-dnG:cache\n-fnG:.env\n-dnG:cache\n",
        "libs/@foundation/src/app.js": "", "libs/node_modules/x/cache/y": "",
    })
    lines, widened, _ = ps.import_unit("libs", root)
    assert "[in @foundation]" in lines and lines.count("cache/") == 1
    assert widened == ["-fnG:*.log", "@foundation/-fnG:.env"]
    unit = {"kind": "megacmd", "path": "/Domains/libs", "inherit": False, "ignore_add": lines, "ignore_remove": []}
    verdicts = {label: verdict for label, verdict, _detail in ps.check_unit("libs", unit, root)}
    assert verdicts == {"libs/.megaignore": "EQUAL", "libs/@foundation/.megaignore": "EQUAL", "libs": "HARD-PENDING"}


def test_a_changed_file_is_a_difference_and_a_when_section_is_anchored_per_child(tmp_path):
    root = _tree(tmp_path, {"components/.megaignore": "-dnG:node_modules\n-dnG:.git\n", "components/app/artisan": "",
                            "components/lib/package.json": "{}"})
    unit = {"kind": "megacmd", "inherit": False, "ignore_add": ["node_modules/", "[when artisan]", "storage/logs/"], "ignore_remove": []}
    rules = ps.effective("components", unit, root, with_hard=False)
    assert ("-", "dirpath", "app/storage/logs", ("", "")) in rules and not any("lib/storage" in r[2] for r in rules)
    verdicts = [v for _label, v, _d in ps.check_unit("components", unit, root)]
    assert "DIFFERS" in verdicts                                                 # .git/ on disk, not in the list: never silently equal


def test_the_seed_is_todays_megacmd_pairs():
    reg = ps.registry(store=os.devnull)
    pairs = {key: unit["path"] for key, unit in reg["units"].items() if unit["kind"] == "megacmd"}
    assert pairs == {"components": "/Domains/components", "vicus": "/Domains/vicus", "kontrl": "/Domains/kontrl", "free-llm-studio": "/Domains/free-llm-studio",
                     ".shadow-git": "/Domains/.shadow-git", "libs": "/Domains/libs", "auctia": "/Domains/auctia",
                     "piaro-online": "/Domains/piaro-online", ".rig-backup-offsite": "/rig-backup-offsite",
                     "kontrl-mobile": "/Develop/Flatter/kontrl"}
    assert {key for key, unit in reg["units"].items() if unit["rig_owned"]} == {".rig-backup-offsite", ".shadow-git", ".stacks-devtools", "free-llm-studio"}
    assert all(unit["inherit"] is False for unit in reg["units"].values())        # imported: today's file is the unit's own list
    assert "-dnG:.dart_tool" not in str(reg) and ".dart_tool/" in reg["units"]["kontrl-mobile"]["ignore_add"]   # the hand step (3) is data
    assert reg["projects"]["kontrl-mobile"] == {"unit": "kontrl-mobile", "source": {"kind": "git", "from": "mirror", "branch": "main"}}
    for unit in reg["units"].values():
        assert ps.parse_list(unit["ignore_add"])[1] == []


def test_the_containers_are_projectlists():
    assert ps.CONTAINERS == projectlist.CONTAINERS


def test_the_rigcore_installer_lays_the_sync_data_where_projectsource_reads_it(tmp_path, monkeypatch):
    import shutil
    import conftest
    install = conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "install"), "rigcore_install_sync", {})
    shutil.copytree(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "sync"), str(tmp_path / "devtools-stacks" / "sync"))
    rigcore_dir = tmp_path / "rigcore"
    (rigcore_dir / "common").mkdir(parents=True)
    assert install.add_sync_data(str(tmp_path), str(rigcore_dir)) == ["ignore.default", "units.json"]
    shutil.copy(ps.__file__, str(rigcore_dir / "common" / "projectsource.py"))
    monkeypatch.delenv("RIG_SYNC_DATA", raising=False)
    released = conftest._load_module_from_path(str(rigcore_dir / "common" / "projectsource.py"), "projectsource_released", {})
    assert released.data_dir() == os.path.normpath(str(rigcore_dir / "sync"))
    assert install.add_sync_data(str(tmp_path / "nothing"), str(rigcore_dir)) == []
