"""`rigcore.common.taskfile` is the one reader and writer of a task file's front matter and the one list of the
enums a task carries. These tests hold it to the real files in docs/TASKS, to a YAML reader's reading of what it
writes, and to the rule that the panel and the dispatcher cannot disagree about a severity."""
import glob
import os

import yaml

import conftest
from rigcore.common import taskfile as tf

TASKS = os.path.join(conftest.REPO_ROOT, "docs", "TASKS")


def _real_files():
    return sorted(glob.glob(os.path.join(TASKS, "*.md")) + glob.glob(os.path.join(TASKS, "*", "*.md")))


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def test_every_real_task_file_round_trips_through_render_and_parse():
    seen = 0
    for path in _real_files():
        text = _read(path)
        head, body = tf.split(text)
        if head is None:
            continue
        meta = {key: value for key, value in tf.parse_head(head).items() if value not in ("", [])}   # an empty field is no field
        again = tf.parse(tf.render_task(meta, body))[0]
        assert again == meta, path
        seen += 1
    assert seen > 50


def test_a_real_task_file_reads_the_same_as_a_yaml_reader_where_the_yaml_is_strict_enough():
    agreed = 0
    for path in _real_files():
        head, _body = tf.split(_read(path))
        if head is None:
            continue
        try:
            strict = yaml.safe_load(head) or {}
        except yaml.YAMLError:
            continue
        mine = tf.flat(tf.parse_head(head))
        for key in ("id", "severity", "project"):
            if key in strict and isinstance(strict[key], str):
                assert mine[key] == strict[key].strip(), (path, key)
        agreed += 1
    assert agreed > 50


def test_an_acceptance_with_colons_quotes_and_newlines_survives_and_is_valid_yaml():
    nasty = ['grep -c "a: b" file.txt returns 3', "it's done: the 'x' key reads \"y\"", "line one\nline two # not a comment",
             "- starts like a list", "@scope/pkg is built", "yes", "ends with a colon:", "50% of {them} [pass]", ""]
    for acceptance in nasty:
        text = tf.render_task([("id", "x-1"), ("severity", "major"), ("acceptance", acceptance)], "# t\n")
        assert tf.field(text, "acceptance") == acceptance.strip()
        strict = yaml.safe_load(tf.split(text)[0])
        assert strict.get("acceptance", "") == acceptance.strip()


def test_set_fields_replaces_adds_and_removes_without_touching_the_rest():
    text = "---\nid: x-1\nacceptance: >-\n  one\n  two\nseverity: minor   # raised later\nlast: z\n---\n\n# t\n"
    out = tf.set_fields(text, {"severity": "major", "blocked_on": "needs: a person", "last": None})
    meta, body = tf.parse(out)
    assert meta == {"id": "x-1", "acceptance": "one two", "severity": "major", "blocked_on": "needs: a person"}
    assert body == "# t\n"
    assert tf.set_fields(out, {"severity": "minor"}, overwrite=False) == out
    assert tf.set_fields("no front matter", {"a": "b"}) is None


def test_lists_in_every_shape_they_are_written():
    text = ("---\nevidence:\n  - 'one: it''s'\n  - \"two\n    folded\"\nfiles: [a.ts, \"b, c.ts\"]\nsteps:\n- x\n- y\n---\n")
    meta = tf.parse(text)[0]
    assert meta["evidence"] == ["one: it's", "two folded"]
    assert meta["files"] == ["a.ts", "b, c.ts"]
    assert meta["steps"] == ["x", "y"]


def test_the_panel_and_the_dispatcher_accept_the_same_severities():
    # every severity a real file carries is one the dispatcher can rank; none of them is refused
    for path in _real_files():
        value = tf.field(_read(path), "severity")
        if value:
            assert tf.severity(value) in tf.SEVERITIES, (path, value)
    for name in tf.SEVERITIES:
        assert tf.severity(name) == name
    assert tf.severity("important") == "major" and tf.severity("moderate") == "moderate"
    assert tf.severity("nonsense") == "" and tf.severity_rank("nonsense", 9) == 9
    assert tf.severity_rank("critical") < tf.severity_rank("major") < tf.severity_rank("moderate") < tf.severity_rank("minor")
    # neither script keeps a list of its own any more
    for script in (conftest.REVIEW_SERVER_PATH, conftest.AUTODISPATCH_PATH):
        source = _read(script)
        assert "TASK_SEVERITIES" not in source and "SEVERITY_RANK" not in source, script


def test_write_is_whole_or_nothing(tmp_path):
    target = tmp_path / "docs" / "TASKS" / "proposed" / "x.md"
    tf.write_task(str(target), "---\nid: x\n---\n")
    assert target.read_text(encoding="utf-8") == "---\nid: x\n---\n"
    assert [p.name for p in target.parent.iterdir()] == ["x.md"]


# Files that split a front matter of something that is not a task file and cannot import rigcore: a sub-agent definition (`oh-hooks-apply`,
# the canvas host's own stdlib script) and the sandbox hook (`skill-on-tool.py`, no rigcore in the sandbox).
FENCE_OWNERS = {"devtools-stacks/rig-core/rigcore/common/taskfile.py", "devtools-stacks/host-scripts/oh-hooks-apply",
                "devtools-stacks/canvas-workspace/skill-on-tool.py"}


def test_no_module_finds_a_front_matter_fence_by_hand():
    """Step 7 of rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point: `taskfile.split`/`fence` are the one rule for where a
    front matter ends; the panel's task editor, the brief's skill reader and the gate's title had their own copies."""
    import re
    hand = re.compile(r"""(find|split|index|partition)\((\"\n---\"|'\n---'|[\w.]*NEWLINE \+ \"---\")""")
    found = []
    for top in ("devtools-stacks", os.path.join("rig", "mcp")):
        for dirpath, _dirs, files in os.walk(os.path.join(conftest.REPO_ROOT, top)):
            for name in files:
                path = os.path.join(dirpath, name)
                rel = os.path.relpath(path, conftest.REPO_ROOT).replace(os.sep, "/")
                if rel in FENCE_OWNERS or ".bak" in name or "__pycache__" in rel or not (name.endswith(".py") or "host-scripts/" in rel):
                    continue
                try:
                    source = _read(path)
                except (UnicodeDecodeError, OSError):
                    continue
                found += ["%s:%d" % (rel, n) for n, line in enumerate(source.splitlines(), 1) if hand.search(line)]
    assert found == [], "split the front matter with rigcore.common.taskfile.split/fence: %s" % found


def test_fence_and_split_agree():
    text = "---\nid: x\n---\n\n# T\nbody\n---\nnot a fence\n"
    head, body = tf.fence(text)
    assert head == "---\nid: x\n---" and body == "\n\n# T\nbody\n---\nnot a fence\n"
    assert tf.split(text) == ("\nid: x", body.lstrip("\n"))
    assert tf.fence("# no front matter\n---\n") == ("", "# no front matter\n---\n")
    assert tf.fence("---\nnever closes\n") == ("", "---\nnever closes\n")
