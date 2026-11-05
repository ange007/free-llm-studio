"""Room 0431df9c (efi-code-dead-files-and-stubs-s8), 2026-11-05 03:07: validate called `tests/.../pack-smoke.spec.ts` red with TS2307 "Cannot find module
'../../../../src/components/inputs'" (and consoleNoise.spec.ts the same for src/composables/useMultiLang) although both resolve on the base and the room
had only reformatted the imports; in the same run `src/composables/useMultiLang.ts` was REFUSED "no such file in the tree": the room's tree was
incomplete (every file under src/ was re-written at 03:52, after the run). Re-run on the repaired tree the helper resolves the import - so the helper's
program is not at fault; the classification is: a relative import whose target the tree's own HEAD tracks and the canonical checkout holds, but the
tree does not hold on disk, is the environment's (`sk_wsprep.tree_lacks_import`), exactly as a workspace package's missing build output is. A target the
room's own commit deleted stays the room's error."""
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conftest  # noqa: E402

sys.path.insert(0, conftest.REPO_ROOT + "/devtools-stacks/app-host-scripts")
import sk_wsprep  # noqa: E402

MSG = "TS2307: Cannot find module '../../../../src/components/inputs' or its corresponding type declarations."


def _git(repo, *args):
    got = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(repo)] + list(args), capture_output=True, text=True)
    assert got.returncode == 0, "git %s: %s" % (" ".join(args), got.stderr)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def trees(tmp_path):
    canon = tmp_path / "canon"
    canon.mkdir()
    _git(canon, "init", "-q", "-b", "main")
    _write(canon / "src/components/inputs/index.ts", "export const INPUT_TYPES = []\n")
    _write(canon / "src/gone.ts", "export const g = 1\n")
    _write(canon / "tests/vitest/unit/build/pack.spec.ts", "import { INPUT_TYPES } from '../../../../src/components/inputs'\n")
    _git(canon, "add", "-A")
    _git(canon, "commit", "-q", "-m", "init")
    room = tmp_path / "room"
    _git(canon, "worktree", "add", "-q", "-b", "task/room", str(room))
    return str(canon), str(room), str(room / "tests/vitest/unit/build/pack.spec.ts")


def test_an_intact_tree_resolves_so_nothing_is_environment(trees):
    canon, room, spec = trees
    assert sk_wsprep.tree_lacks_import(MSG, spec, room, canon) is False


def test_a_tree_that_lost_a_tracked_source_directory_is_the_environments(trees):
    canon, room, spec = trees
    shutil.rmtree(room + "/src")
    assert sk_wsprep.tree_lacks_import(MSG, spec, room, canon) is True
    assert sk_wsprep.tree_lacks_import(MSG.replace("components/inputs", "gone"), spec, room, canon) is True


def test_a_file_the_rooms_own_commit_deleted_is_the_rooms_error(trees):
    canon, room, spec = trees
    _git(room, "rm", "-q", "-r", "src/components/inputs")
    _git(room, "commit", "-q", "-m", "the room deletes the module")
    assert sk_wsprep.tree_lacks_import(MSG, spec, room, canon) is False


def test_a_module_the_base_does_not_have_either_is_the_rooms_error(trees):
    canon, room, spec = trees
    assert sk_wsprep.tree_lacks_import(MSG.replace("components/inputs", "nowhere"), spec, room, canon) is False


def test_only_a_relative_cannot_find_module_counts(trees):
    canon, room, spec = trees
    shutil.rmtree(room + "/src")
    assert sk_wsprep.tree_lacks_import("TS2322: Type 'string' is not assignable to type 'number'.", spec, room, canon) is False
    assert sk_wsprep.tree_lacks_import("TS2307: Cannot find module 'left-pad' or its corresponding type declarations.", spec, room, canon) is False
    assert sk_wsprep.tree_lacks_import(MSG, "/elsewhere/a.ts", room, canon) is False


def test_the_validate_script_asks_it_of_every_line_it_would_call_a_fail():
    text = open(conftest.REPO_ROOT + "/devtools-stacks/app-host-scripts/sk-validate.py", encoding="utf-8").read()
    assert "sk_wsprep.tree_lacks_import(e[2], f, root, canon)" in text
