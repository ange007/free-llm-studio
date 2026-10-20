"""rig-core-2026-09-29-step-07: found running tier 1 directly on 109 (never on Windows, where nothing
real sits at `/usr/local/lib/free-llm`). A host script's own top-level `sys.path.insert(0,
"/usr/local/lib/free-llm")` line - `review-server`, `rig-autodispatch`, `room-outcome-audit`,
`canvas-lane-follow`, `model-outcomes` all carry one - actually runs when `conftest._load_module_
from_path` execs the script's source, and it lands ahead of `conftest.RIGCORE_PKG_ROOT` (conftest's
own insert, made once at import time): `insert(0, ...)` always wins position 0 for whoever calls it
last. On 109, which already has a real rigcore release at that path, a later `import rigcore.<x>`
then silently resolves against the *installed* package instead of this checkout's own. This stayed a
silent staleness bug until step 07 added `rigcore.common.hooks`, a submodule the last installed
release (step 06) does not have at all - the first test in a pytest session to load a host script and
then load the bridge got `ImportError: cannot import name 'hooks' from 'rigcore.common'`.

Reproduced here without a real host install: a fake 'installed' rigcore (older than this checkout's
own - no `common/hooks.py`) inserted onto `sys.path` the same way a host script's own line does.
"""
import sys

import conftest


def test_a_host_scripts_own_sys_path_insert_does_not_shadow_this_checkouts_rigcore(tmp_path):
    fake_lib = tmp_path / "fake-free-llm"
    fake_common = fake_lib / "rigcore" / "common"
    fake_common.mkdir(parents=True)
    (fake_lib / "rigcore" / "__init__.py").write_text(
        "LAYERS = {}\nHOST_SAFE = frozenset()\n__version__ = '0'\n", encoding="utf-8")
    (fake_common / "__init__.py").write_text("", encoding="utf-8")  # the old shape: no hooks.py

    fake_script = tmp_path / "fake-host-script"
    fake_script.write_text(
        "import sys\n"
        "sys.path.insert(0, %r)\n" % str(fake_lib),
        encoding="utf-8",
    )

    try:
        conftest._load_module_from_path(str(fake_script), "fake_host_script", {})

        assert str(fake_lib) in sys.path, "the fixture itself did not insert as expected"
        assert sys.path.index(conftest.RIGCORE_PKG_ROOT) < sys.path.index(str(fake_lib)), (
            "this checkout's own rigcore path is still shadowed by the fake host script's insert "
            "after _load_module_from_path returned - _reassert_rigcore_path_priority() did not run "
            "or did not win")

        conftest._purge_rigcore()
        import rigcore.common.hooks  # must resolve from this checkout, not the fake older install
        assert "fake-free-llm" not in (rigcore.common.hooks.__file__ or "")
    finally:
        # Plain sys.path surgery, not conftest._reassert_rigcore_path_priority() - that is the
        # function under test, and a pre-fix conftest (no such attribute yet) must fail on this
        # test's own assertion above, never on cleanup.
        while str(fake_lib) in sys.path:
            sys.path.remove(str(fake_lib))
        if conftest.RIGCORE_PKG_ROOT in sys.path:
            sys.path.remove(conftest.RIGCORE_PKG_ROOT)
        sys.path.insert(0, conftest.RIGCORE_PKG_ROOT)
        conftest._purge_rigcore()
