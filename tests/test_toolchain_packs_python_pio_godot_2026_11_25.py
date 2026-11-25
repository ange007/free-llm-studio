"""The python310/312/313, platformio6 and godot4 packs (owner request 2026-11-25): what each detects, which version of a family a project
resolves to, that every pack lints clean and carries both fixtures, and the generic pieces they needed (detect.any_of, a list of
version sources, `~=` / `!=` constraints, the family's other pack when the default is excluded, the build parser's new file types)."""
import os

import conftest
import pytest
import rigcore.actions.parsers.build as build
import rigcore.common.packspec as packspec

PACKS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "toolchains")
NEW = ("python310", "python312", "python313", "platformio6", "godot4")


@pytest.fixture(autouse=True)
def _packs(monkeypatch):
    monkeypatch.setenv("RIG_TOOLCHAINS", PACKS)


def _tree(tmp_path, **files):
    for name, text in files.items():
        (tmp_path / name.replace("__", "/")).write_text(text)
    return str(tmp_path)


def _resolved(tree):
    return [name for name, _dir in packspec.resolve_project(tree)[0]]


def test_the_new_packs_lint_clean_carry_both_fixtures_and_one_default_per_family():
    packs = packspec.installed()
    assert set(packs) >= set(NEW)
    for name in NEW:
        assert packspec.lint(packs[name]) == [], name
        for fixture in ("fixture", "fixture-red"):
            assert os.path.isdir(os.path.join(PACKS, name, fixture)), (name, fixture)
    assert [n for n in NEW if packs[n]["default"]] == ["python313", "platformio6", "godot4"], "python313 is the newest, so the family's default"
    assert {packs[n]["family"] for n in NEW} == {"python", "platformio", "godot"}
    assert {n: packs[n]["version"] for n in NEW} == {"python310": "3.10", "python312": "3.12", "python313": "3.13", "platformio6": "6.2.0", "godot4": "4.7.2"}


def test_the_python_dockerfiles_pin_a_digest_and_the_godot_download_is_checked():
    for name in ("python310", "python312", "python313", "platformio6", "godot4"):
        text = open(os.path.join(PACKS, name, "Dockerfile"), encoding="utf-8").read()
        assert "@sha256:" in text, name
    godot = packspec.pack_named("godot4")
    assert len(godot["image"]["args"]["GODOT_SHA256"]) == 64 and "sha256sum -c" in open(os.path.join(PACKS, "godot4", "Dockerfile"), encoding="utf-8").read()


def test_a_python_project_is_detected_by_pyproject_setup_py_or_any_requirements_file(tmp_path):
    assert _resolved(_tree(tmp_path)) == []
    for name in ("pyproject.toml", "setup.py", "requirements.txt", "requirements-dev.txt"):
        tree = tmp_path / name.replace(".", "_")
        tree.mkdir()
        (tree / name).write_text("")
        assert _resolved(str(tree)) == ["python313"], name


@pytest.mark.parametrize("says,file,want", [
    ('requires-python = ">=3.10"', "pyproject.toml", "python313"),
    ('requires-python = ">=3.9,<3.13"', "pyproject.toml", "python312"),
    ("requires-python = '>=3.8,<3.11'", "pyproject.toml", "python310"),
    ('requires-python = "~=3.11"', "pyproject.toml", "python313"),
    ('requires-python = ">=3.10,!=3.13.*"', "pyproject.toml", "python312"),
    ("3.12.4\n", ".python-version", "python312"),
    ("cpython-3.10.14\n", ".python-version", "python310"),
    ("3.13\n", ".python-version", "python313"),
])
def test_a_python_project_resolves_to_the_pack_its_version_allows_newest_first(tmp_path, says, file, want):
    tree = _tree(tmp_path, **{"requirements.txt": ""})
    (tmp_path / file).write_text(says)
    assert _resolved(tree) == [want]


def test_a_python_project_no_pack_can_run_is_refused_with_the_reason(tmp_path):
    tree = _tree(tmp_path, **{"pyproject.toml": 'requires-python = "<3.10"\n'})
    resolved, refused = packspec.resolve_project(tree)
    assert resolved == [] and refused and refused[0][0] == "python313" and "excludes 3.13" in refused[0][1]
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    assert _resolved(tree) == ["python313"], "no constraint said: the default"


def test_pyproject_wins_over_python_version_and_a_declaration_still_picks_any_pack(tmp_path):
    tree = _tree(tmp_path, **{"pyproject.toml": 'requires-python = ">=3.10"\n', ".python-version": "3.10\n"})
    assert _resolved(tree) == ["python313"], "the first source that says a version is the one read"
    (tmp_path / ".freellm").mkdir()
    (tmp_path / ".freellm" / "toolchain").write_text("python310\n")
    assert _resolved(tree) == ["python310"]


def test_constraints_the_python_world_writes_are_read():
    assert packspec.allows("~=3.11", "3.13") and not packspec.allows("~=3.11", "3.10") and not packspec.allows("~=3.11", "4.0")
    assert packspec.allows(">=3.10,!=3.11.*", "3.12") and not packspec.allows(">=3.10,!=3.13.*", "3.13")
    assert packspec.allows(">=3.10,<3.13", "3.12") and not packspec.allows(">=3.10,<3.13", "3.13")


def test_a_platformio_project_is_detected_by_platformio_ini_and_a_bare_sketch_is_not(tmp_path):
    assert _resolved(_tree(tmp_path, **{"blink.ino": "void setup() {}\nvoid loop() {}\n"})) == []
    (tmp_path / "platformio.ini").write_text("[env:esp32dev]\nplatform = espressif32\n")
    assert _resolved(str(tmp_path)) == ["platformio6"]


def test_a_godot_project_is_detected_by_config_version_5_and_its_engine_version(tmp_path):
    godot = 'config_version=5\n\n[application]\nconfig/features=PackedStringArray("%s", "Forward Plus")\n'
    assert _resolved(_tree(tmp_path, **{"project.godot": godot % "4.3"})) == ["godot4"]
    (tmp_path / "project.godot").write_text(godot % "4.7")
    assert _resolved(str(tmp_path)) == ["godot4"]
    (tmp_path / "project.godot").write_text(godot % "5.0")
    resolved, refused = packspec.resolve_project(str(tmp_path))
    assert resolved == [] and refused[0][0] == "godot4" and "above 4.7" in refused[0][1]
    (tmp_path / "project.godot").write_text("config_version=4\n")
    resolved, refused = packspec.resolve_project(str(tmp_path))
    assert resolved == [] and "config_version=5" in refused[0][1], "a Godot 3 project is refused, and says why"


def test_a_pack_with_no_root_file_to_detect_by_is_still_refused_by_lint(tmp_path):
    pack = packspec.pack_named("python313")
    assert packspec.lint(dict(pack, detect={"version": pack["detect"]["version"]})) != []
    assert packspec.lint(dict(pack, detect={"any_of": ["sub/dir.txt"]})) != []


def test_the_build_parser_reads_ruff_mypy_and_godot_lines_and_knows_an_unconfigured_suite():
    text = "src/a.py:3:8: F401 `os` imported but unused\nsrc/b.py:9: error: Incompatible return value type\nscripts/c.gd:5: error: Parse Error: x\n"
    found = build.failing(text)[0]
    assert [d["file"] for d in found] == ["src/a.py", "src/b.py", "scripts/c.gd"]
    assert build.missing("rig: not configured: no ruff settings\n") == "rig: not configured: no ruff settings"
    assert build.missing("All checks passed!\n") == ""


def test_the_python_suites_say_when_the_project_does_not_configure_them():
    for name in ("python310", "python312", "python313"):
        suites = packspec.pack_named(name)["suite"]
        assert set(suites) == {"deps", "unit", "lint", "typecheck"}
        assert suites["deps"]["network"] == "bridge" and all(suites[s]["network"] == "" for s in ("unit", "lint", "typecheck"))
        assert "rig: not configured" in suites["lint"]["cmd"] and "rig: not configured" in suites["typecheck"]["cmd"]
    pio = packspec.pack_named("platformio6")["suite"]
    assert set(pio) == {"deps", "build", "unit"} and "pio pkg install" in pio["deps"]["cmd"] and "env:native" in pio["unit"]["cmd"]
    godot = packspec.pack_named("godot4")["suite"]
    assert set(godot) == {"prepare", "analyze", "unit"} and "--import" in godot["prepare"]["cmd"] and godot["prepare"]["writes"] is True
