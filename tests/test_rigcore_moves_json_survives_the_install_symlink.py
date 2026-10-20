"""rig-core-2026-09-29-step-04: bridge.py's `_rigcore_load_moves()` (design section 4.1's forwarding
shim) missed `moves.json` whenever `rigcore` resolved through the installer's own layout - found
running tier 1-3 directly on 109 (`devtools-stacks/rig-core/install`'s own target host, which - unlike
a container or Windows - has a real release already installed at `/usr/local/lib/free-llm/rigcore`),
not on Windows and not inside a container.

`/usr/local/lib/free-llm/rigcore` is a *symlink* to `.rigcore-releases/<sha12>/rigcore`
(`devtools-stacks/rig-core/install`, section 5.2's "swap" step), and `moves.json` sits beside the
release's `rigcore/` directory - inside `.rigcore-releases/<sha12>/`, not inside
`/usr/local/lib/free-llm/` itself. The old code built the candidate path with `os.path.abspath()`
alone, which normalises a trailing `..` at the *string* level without ever following a symlink, so
`.../rigcore/../moves.json` resolved to a path one directory too shallow (the file does not exist
there) and `_rigcore_load_moves()` silently returned `{}`.

An empty `_RIGCORE_MOVES` has no effect on real production behaviour (nothing sets an attribute on
the loaded bridge module object at runtime outside a test), but it silently disables the
`module.foo = stub` -> rigcore forwarding mechanism every rigcore-move step's own test suite relies
on (design section 4.1's "Forwarding" bullet) - proven live: with the bug still in place, running
tier 1 directly on 109 (whose own sys.path a host-script test loads /usr/local/lib/free-llm onto,
ahead of this checkout's own rigcore) turned 6 otherwise-passing merge tests red, on stubs the tests
set through exactly this path.
"""
import os
import sys
import types

import pytest


@pytest.mark.skipif(sys.platform == "win32",
                     reason="a real symlink needs elevated privilege on Windows (rig-change skill's "
                            "own rule: a Linux-only semantic gets skipif, never a silent pass)")
def test_rigcore_load_moves_finds_moves_json_through_the_installed_release_symlink(bridge, tmp_path):
    release_root = tmp_path / "fake-free-llm"
    release_dir = release_root / ".rigcore-releases" / "deadbeef1234"
    release_dir.mkdir(parents=True)
    (release_dir / "moves.json").write_text('{"probe_name": "probe.module"}', encoding="utf-8")
    (release_dir / "rigcore").mkdir()
    (release_dir / "rigcore" / "_legacy.py").write_text("", encoding="utf-8")
    symlinked_rigcore = release_root / "rigcore"
    os.symlink(str(release_dir / "rigcore"), str(symlinked_rigcore), target_is_directory=True)

    # `_rigcore_load_moves()` only ever reads `_rigcore_legacy.__file__` - swap in a stand-in with the
    # installed layout's own symlinked path, rather than needing a real /usr/local/lib/free-llm.
    fake_legacy_file = str(symlinked_rigcore / "_legacy.py")
    bridge.module._rigcore_legacy = types.SimpleNamespace(__file__=fake_legacy_file)

    moves = bridge.module._rigcore_load_moves()
    assert moves == {"probe_name": "probe.module"}, (
        "moves.json sits beside the release's rigcore/ dir behind the symlink - abspath() alone "
        "misses it; the fix must follow the symlink (realpath) to find it")


def test_rigcore_load_moves_still_finds_moves_json_from_a_plain_checkout(bridge):
    """The repo-checkout shape (no symlink at all: `devtools-stacks/rig-core/rigcore/`, `moves.json`
    beside it) must keep working exactly as before - this is what every test here already exercises
    via the ordinary `bridge` fixture, so a non-empty result here is the regression guard for that."""
    moves = bridge.module._rigcore_load_moves()
    assert isinstance(moves, dict) and moves, (
        "the real devtools-stacks/rig-core/moves.json has entries from steps 02-04 - an empty dict "
        "here means the plain-checkout candidate broke")
    assert moves.get("merge_allowed") == "merge.policy"
