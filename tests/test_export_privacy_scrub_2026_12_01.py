"""The export's own project names are neutralised by data, and a survivor refuses the build (2026-12-01).

The 2026-12-01 build measured the hole this suite closes: two JavaScript files by their module
extensions (`.cjs`, `.mjs`) carried this installation's own names, and the rewrite skipped them -
only the check's refusal showed it, and the export that called itself ready had not been allowed.
The names are data in `docs/rig/export-private.json` (the private half of the export seam: read at
build time, never copied into the tree), the rewrite is deterministic (longest name first), and what
the rewrite cannot touch is refused rather than published.
"""
# slot-test: runs rig/make-rig.sh against a throwaway export source
import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_BASE = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}

# A project of the fixture rig's own, and the neutral example it becomes in the export.
NAME = "fixture-project"
NEUTRAL = "example-fixture"
INVENTORY = {"names": [{"name": NAME, "neutral": NEUTRAL}]}

MANIFEST = {
    "version": 1,
    "half": "integration",
    "include": [],
    "exclude_paths": [],
    "skills": [],
    "host_scripts": [],
    "units": [],
    "litellm_tools": [],
    "litellm_left_behind": [],
    "defaults": [],
    "readme": None,
    "exclude_notes": [],
    "unresolved": {"claimed_by_both": [], "claimed_by_neither": []},
}


def _repo(tmp_path, files, inventory=INVENTORY):
    """A minimal private repository the build may copy from, with the gate's own tools beside it."""
    repo = tmp_path / "src"
    (repo / "rig").mkdir(parents=True)
    for name in ("make-rig.sh", "publish-audit.py", "key-shapes.pcre", "export-privacy.py"):
        shutil.copy(os.path.join(ROOT, "rig", name), str(repo / "rig" / name))
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    docs = repo / "docs" / "rig"
    docs.mkdir(parents=True, exist_ok=True)
    with open(docs / "manifest.json", "w", encoding="utf-8") as handle:
        json.dump(dict(MANIFEST, include=[{"path": rel, "why": "the fixture's file"} for rel in files]),
                  handle)
    # The private half of the seam beside the manifest: read at build time, never copied out.
    with open(docs / "export-private.json", "w", encoding="utf-8") as handle:
        json.dump(inventory, handle)
    return repo


def _build(tmp_path, out_name="out"):
    out = tmp_path / out_name
    done = subprocess.run(["bash", str(tmp_path / "src" / "rig" / "make-rig.sh"), "--out", str(out)],
                          capture_output=True, text=True, env=dict(os.environ, **ENV_BASE))
    return done, out


def test_a_private_name_is_neutralised_in_prose_and_in_module_extension_comments(tmp_path):
    """The 2026-12-01 build measured the hole this catches: the rewrite skipped the module
    extensions, and a name in a `.cjs` comment travelled to the built tree. Every text form a comment
    can take must come back neutral, and the inventory itself never travels."""
    files = {
        "devtools-stacks/host-scripts/notes.md": "measured 2026-12-01 on %s\n" % NAME,
        "devtools-stacks/app-host-scripts/validate.cjs": "// tuned against %s (TS)\n" % NAME,
        "devtools-stacks/app-host-scripts/lint.mjs": "// %s-41: the project's own typecheck\n" % NAME,
    }
    _repo(tmp_path, files)
    done, out = _build(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    for rel in files:
        body = (out / rel).read_text(encoding="utf-8")
        assert NAME not in body, "%s still names the fixture's own project" % rel
        assert NEUTRAL in body, "%s lost the neutral example the inventory names" % rel
    assert not list(out.rglob("export-private.json")), "the private half of the seam travelled"


def test_a_survivor_the_rewrite_cannot_reach_refuses_the_build(tmp_path):
    """The check reads every file the scrub's text list skips: a name the rewrite cannot reach is a
    refusal, not a publication. This is the gate whose refusal measured the 2026-12-01 hole."""
    _repo(tmp_path, {
        "devtools-stacks/host-scripts/data.dat": "measured on %s\n" % NAME,
    })
    done, out = _build(tmp_path)
    assert done.returncode == 1
    assert "PRIVATE NAME IN THE BUILT TREE" in done.stdout
    assert NAME in (out / "devtools-stacks/host-scripts/data.dat").read_text(encoding="utf-8")


def test_a_private_name_in_a_file_name_refuses_the_build(tmp_path):
    """The check also reads the shape of the tree: a name in a file's name publishes as loudly as one
    in its text, and the rewrite touches text, not names."""
    _repo(tmp_path, {
        "devtools-stacks/host-scripts/%s-notes.md" % NAME: "a neutral body\n",
    })
    done, out = _build(tmp_path)
    assert done.returncode == 1
    assert "1 path(s), 0 file(s), 0 occurrence(s)" in done.stdout


def test_an_empty_inventory_says_so_instead_of_pretending_the_question_was_asked(tmp_path):
    """A rig with no project of its own carries an empty list: both commands then say so rather than
    skipping the question, and the build is still ready."""
    _repo(tmp_path, {
        "devtools-stacks/host-scripts/notes.md": "a rig with no project of its own\n",
    }, inventory={"names": []})
    done, out = _build(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "nothing to neutralise and nothing to look for" in done.stdout


def test_an_alias_that_contains_its_own_name_is_refused(tmp_path):
    """A self-alias passes the cross-entry check (there is no other entry) but is not idempotent: the
    second build would rewrite its own output, so the map is refused when it is read."""
    _repo(tmp_path, {
        "devtools-stacks/host-scripts/notes.md": "alpha\n",
    }, inventory={"names": [{"name": "alpha", "neutral": "alpha-two"}]})
    done, out = _build(tmp_path)
    assert done.returncode == 1
    assert "an alias contains its own name" in (done.stdout + done.stderr)


@pytest.mark.parametrize("inventory, message", [
    # one name twice, with two aliases: the rewrite would have to choose one, and a choice the build
    # makes on its own is not a rule
    ({"names": [{"name": "alpha", "neutral": "one"}, {"name": "alpha", "neutral": "two"}]},
     "maps one name twice"),
    # the alias spells another entry's name: a file the first build rewrote is not done - the second
    # build finds a name inside its own output and rewrites it again
    ({"names": [{"name": "alpha", "neutral": "one"}, {"name": "beta", "neutral": "one-alpha"}]},
     "an alias contains another entry's name"),
    # the name spells another entry's alias: the first build's output carries another entry's alias,
    # and the second build would rewrite its own output
    ({"names": [{"name": "alpha", "neutral": "one"}, {"name": "two-one", "neutral": "two"}]},
     "a name contains another entry's alias"),
])
def test_a_map_that_would_change_again_is_refused_when_it_is_read(tmp_path, inventory, message):
    """The three cross-entry collisions the self-alias test cannot reach: a map whose second application
    would differ from its first is not deterministic, so the build is refused when the map is read."""
    _repo(tmp_path, {
        "devtools-stacks/host-scripts/notes.md": "alpha\n",
    }, inventory=inventory)
    done, out = _build(tmp_path)
    assert done.returncode == 1
    assert message in (done.stdout + done.stderr)


def test_a_shorter_name_never_eats_part_of_a_longer_one(tmp_path):
    """Longest first is what keeps a short word from eating the head of a long one: in the wrong order
    the same text yields a hybrid no alias names - a file that reads as neutral and is not. And a map
    that answers differently by row order is not a map, so the two orders must give the same bytes."""
    inventory_short_first = {"names": [{"name": "fix-a", "neutral": "ex-a"},
                                        {"name": "fix-a-b", "neutral": "ex-b"}]}
    inventory_long_first = {"names": [{"name": "fix-a-b", "neutral": "ex-b"},
                                       {"name": "fix-a", "neutral": "ex-a"}]}
    files = {"devtools-stacks/host-scripts/notes.md": "the fix-a-b line and the fix-a line\n"}
    _repo(tmp_path / "one", files, inventory=inventory_short_first)
    done, out = _build(tmp_path / "one")
    assert done.returncode == 0, done.stdout + done.stderr
    body = (out / "devtools-stacks/host-scripts/notes.md").read_text(encoding="utf-8")
    assert body == "the ex-b line and the ex-a line\n", body
    _repo(tmp_path / "two", files, inventory=inventory_long_first)
    done = _build(tmp_path / "two")[0]
    assert done.returncode == 0, done.stdout + done.stderr
    assert (tmp_path / "two" / "out" / "devtools-stacks/host-scripts/notes.md").read_text(encoding="utf-8") == body


def test_a_skip_directory_the_copy_brought_in_refuses_the_check(tmp_path):
    """The check is the backstop behind the copy step's own skip list: a directory the rewrite and the
    check both skip must refuse the build when it holds a file, so a copy change that stops skipping it
    cannot reopen the hole silently."""
    tree = tmp_path / "tree"
    (tree / "devtools-stacks" / "host-scripts" / "node_modules" / "dep").mkdir(parents=True)
    (tree / "devtools-stacks" / "host-scripts" / "node_modules" / "dep" / "index.js").write_text(
        "// tuned against %s\n" % NAME, encoding="utf-8")
    inventory = tmp_path / "inv.json"
    with open(inventory, "w", encoding="utf-8") as handle:
        json.dump(INVENTORY, handle)
    done = subprocess.run(["python3", os.path.join(ROOT, "rig", "export-privacy.py"), "check",
                           str(tree), "--inventory", str(inventory)],
                          capture_output=True, text=True)
    assert done.returncode == 1
    assert "BUILD DEBRIS THIS CHECK DOES NOT READ" in done.stdout
    assert "devtools-stacks/host-scripts/node_modules" in done.stdout
