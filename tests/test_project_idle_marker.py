import os

from conftest import load_symbols_from_script


ROOT = os.path.dirname(os.path.dirname(__file__))
SCRIPT = os.path.join(ROOT, "devtools-stacks", "host-scripts", "project-shapes")


def _shape_of():
    names = ["RIG_DIRS", "RIG_DIR", "DEMO_FILE", "DEPLOY_KINDS", "E2E_MARKERS",
             "TOOLCHAIN_IMPLIES", "IDLE_MANAGED_FILE", "IDLE_MANAGED_KIND",
             "declaration", "toolchain_kinds", "idle_managed", "shape_of"]
    return load_symbols_from_script(SCRIPT, names, {"os": os})["shape_of"]


def test_only_the_project_owned_marker_adds_idle_management_kind(tmp_path):
    shape = _shape_of()
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    assert shape(str(tmp_path)) == ["js"]
    marker = tmp_path / ".freellm" / "idle-managed"
    marker.parent.mkdir()
    marker.write_text("", encoding="utf-8")
    assert shape(str(tmp_path)) == ["js", "idle-managed"]


def test_legacy_rig_marker_is_read_until_project_migration(tmp_path):
    marker = tmp_path / ".rig" / "idle-managed"
    marker.parent.mkdir()
    marker.touch()
    assert "idle-managed" in _shape_of()(str(tmp_path))
