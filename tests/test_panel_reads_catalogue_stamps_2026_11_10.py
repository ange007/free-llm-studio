"""Identity cutover R4/R5 (docs/TASKS/proposed/free-llm-2026-10-27-finish-the-identity-cutover-c6-to-c8c.md): the panel host carries no gateway module, so
who a model is and what it costs are stamped on every catalogue row by the core (`catalogue_stamp`: `identity`, `price_class`) and the panel reads the
stamps. `modelident` and the panel's own price rule are gone. The pinned core's stamp script proves what is written."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, "core")
PANEL = os.path.join(ROOT, "devtools-stacks", "rig-core", "rigcore", "panel")


def test_the_pinned_cores_catalogue_stamp_script_passes():
    done = subprocess.run([sys.executable, os.path.join(CORE, "tests", "catalogue-stamp.py")], capture_output=True, text=True, timeout=300, cwd=CORE)
    assert done.returncode == 0, (done.stdout + done.stderr)[-4000:]


def test_modelident_is_gone_and_no_panel_module_names_a_model_by_its_id_again():
    assert not os.path.exists(os.path.join(PANEL, "modelident.py"))
    for name in sorted(os.listdir(PANEL)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(PANEL, name), encoding="utf-8") as handle:
            text = handle.read()
        assert "modelident" not in text.replace("`modelident`", ""), name
        assert "QUANT_VARIANT_SUFFIXES" not in text and "def normalized(" not in text, name


def test_the_panels_price_and_merge_key_are_the_stamps_and_nothing_the_row_says_itself():
    import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
    from rigcore.panel import allmodels, models
    row = {"id": "v/x-fp8:free", "free": True, "price_in": 0, "included": True, "identity": {"family": "x", "name": "x-fp8"}, "price_class": {"class": "priced", "source": "price"}}
    assert models.settled_free(row) == (False, "price"), "a free flag beside a priced stamp: the stamp wins"
    assert allmodels.ident_of(row, row["id"])["k"] == "x" and allmodels.ident_of(row, row["id"])["name"] == "x-fp8"
    bare = {"id": "v/x-fp8:free", "free": True, "price_in": 0}
    assert models.settled_free(bare) == (None, None) and allmodels.ident_of(bare, bare["id"])["k"] == "v/x-fp8:free"
