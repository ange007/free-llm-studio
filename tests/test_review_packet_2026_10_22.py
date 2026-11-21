"""rig-review-2026-10-22-an-efficient-agent-reviewer: the review packet (`rigcore.review.packet`) and the brief that sends a reviewer to it.

Measured over the reviewer rooms of 14 days (spend rows by room key, 47 rooms): the median review made 13 model calls, a quarter made 39-112, and two live
second reviews of a 4-file diff made 58 and 44 and needed the budget nudges. The rig knows the diff, the files, the check's result and the findings before the
reviewer starts, so it reads them once into one text, and the brief says: read it, then at most `TOOL_BUDGET` calls for doubts you can name, then submit.

* the packet holds the task, the check and its result ON THIS HEAD, the task's files, the earlier findings, the diff and each changed file (whole when short,
  hunks with context and an outline when long), numbered, and nothing a secret guard would stop;
* it is inline in the brief when small and a file beside the reviewed tree when not, never beyond the size one tool call can return;
* the brief states the reading rules, the budget and what to do about the check; a task with no packet keeps the old brief.
Real git and real bash for what is read; stubs where a canvas would answer.
"""
import os

import conftest  # noqa: F401
import pytest

from test_review_reads_the_branch import _bash, _commit, _git, _repo


def _mods():
    import rigcore.review.brief as B
    import rigcore.review.packet as P
    return B, P


def _info(path, text=None, lines=0, hunks="", outline=()):
    return {"path": path, "lines": lines or len((text or "").splitlines()), "full": text, "hunks": hunks, "outline": list(outline),
            "binary": False, "withheld": False}


def _facts(parts, **over):
    facts = {"branch": "task/x", "base": "main", "head": "0123456789abcdef", "done": "`pytest -q` passes, and: the discount is applied",
             "check_text": "`pytest -q` is green on this head.", "files": ["src/cart.py", "tests/test_cart.py"], "prior": "", "regenerated": [],
             "parts": parts}
    facts.update(over)
    return facts


# ------------------------------------------------------------------------------------------------- 1. what the packet holds

def test_a_packet_holds_the_task_the_check_the_findings_the_diff_and_the_files(bridge):
    _B, P = _mods()
    part = {"project": "demo", "diff": "diff --git a/src/cart.py b/src/cart.py\n+total = price - discount\n", "diff_cut": False,
            "files": [_info("src/cart.py", "price = 1\ndiscount = 2\ntotal = price - discount\n")]}
    text = P.render_packet(_facts([part], prior="- major | src/cart.py:3 | the discount is ignored -> subtract it", regenerated=["dist/app.js"]))
    order = ["# Review packet", "## Task", "## Check", "## Files the task allows its author to change", "## Earlier findings of this task",
             "## Regenerated files (left out, never read)", "## Diff", "## Changed files"]
    at = [text.index(heading) for heading in order]
    assert at == sorted(at), "the sections come in the order a reviewer needs them"
    assert "head 0123456789ab" in text and "`task/x` against `main`" in text
    assert "the discount is applied" in text and "`pytest -q` is green on this head." in text
    assert "src/cart.py, tests/test_cart.py" in text and "the discount is ignored" in text and "dist/app.js" in text
    assert "+total = price - discount" in text, "the diff"
    assert "### src/cart.py (whole file, 3 lines)" in text
    assert "    3  total = price - discount" in text, "the file's lines carry their numbers: a finding names path:line"
    assert P.modes_of(text) == {"src/cart.py": "whole"}


def test_a_packet_names_each_project_of_a_multi_project_task(bridge):
    _B, P = _mods()
    parts = [{"project": "app", "diff": "+a\n", "diff_cut": False, "files": [_info("a.py", "a = 1\n")]},
             {"project": "lib", "diff": "+b\n", "diff_cut": False, "files": [_info("b.py", "b = 1\n")]}]
    text = P.render_packet(_facts(parts))
    assert "## Diff of app" in text and "## Diff of lib" in text and "## Changed files of lib" in text


def test_a_diff_that_was_cut_says_how_to_read_the_rest_and_never_crowds_out_the_files(bridge):
    _B, P = _mods()
    diff = "".join("+line %d of a very long change\n" % n for n in range(4000))
    part = {"project": "demo", "diff": diff, "diff_cut": True, "files": [_info("a.py", "a = 1\n")]}
    text = P.render_packet(_facts([part]))
    assert len(text) <= P.PACKET_MAX_CHARS, "one tool call must be able to return it whole"
    assert "[cut: the rest of the diff is not here" in text
    assert "### a.py (whole file" in text, "the small file is still there"


# ------------------------------------------------------------------------------------------------- 2. a file under the cap and over it

def test_a_short_file_is_shown_whole_and_a_long_one_as_hunks_and_an_outline(bridge):
    _B, P = _mods()
    short = _info("src/small.py", "x = 1\n" * 10)
    big = _info("src/big.py", None, lines=900, hunks="@@ -440,5 +440,6 @@ def handler():\n+    return 999\n",
                outline=[(12, "def handler():"), (400, "class Cart:")])
    text = P.render_packet(_facts([{"project": "demo", "diff": "+x\n", "diff_cut": False, "files": [short, big]}]))
    assert P.modes_of(text) == {"src/small.py": "whole", "src/big.py": "hunks"}
    assert "### src/big.py (900 lines; the changed hunks with %d lines of context, then the outline)" % P.HUNK_CONTEXT_LINES in text
    assert "+    return 999" in text and "Outline:" in text and "   12  def handler():" in text and "  400  class Cart:" in text


def test_the_cap_in_lines_is_data_and_the_script_applies_it(bridge):
    _B, P = _mods()
    assert P.FILE_FULL_LINES == 400 and P.HUNK_CONTEXT_LINES == 15
    script = P.files_script("demo", "task/x", ["src/a.py"])
    assert "-le %d ]" % P.FILE_FULL_LINES in script and "diff -U%d" % P.HUNK_CONTEXT_LINES in script
    assert "show \"$branch\":src/a.py" in script


def test_when_the_budget_is_short_the_small_file_is_whole_and_the_big_one_degrades(bridge):
    _B, P = _mods()
    small = _info("a.py", "a = 1\n" * 5)
    mid = _info("b.py", "b = 1\n" * 350, hunks="@@ -1 +1 @@\n+b = 2\n", outline=[(1, "def b():")])
    part = {"project": "demo", "diff": "+x\n", "diff_cut": False, "files": [mid, small]}
    text = P.render_packet(_facts([part]), limit=2600)
    assert len(text) <= 2600
    assert P.modes_of(text) == {"a.py": "whole", "b.py": "hunks"}, "the smallest file is shown whole first, the next at the size that still fits"
    huge = dict(mid, hunks="@@ -1 +1 @@\n" + "+b = 2\n" * 1500)
    tight = P.render_packet(_facts([dict(part, files=[huge, small])]), limit=2600)
    assert P.modes_of(tight) == {"a.py": "whole", "b.py": "outline"}, "hunks that do not fit leave the outline"
    nothing = P.render_packet(_facts([dict(part, files=[dict(mid, hunks="", outline=[])])]), limit=1000)
    assert "no room in the packet - read it with `git show BRANCH:b.py`" in nothing


def test_a_binary_file_and_a_secrets_file_are_named_not_shown(bridge):
    _B, P = _mods()
    binary = dict(_info("img/logo.png"), binary=True)
    secret = dict(_info("config/.env", None), withheld=True)
    text = P.render_packet(_facts([{"project": "demo", "diff": "+x\n", "diff_cut": False, "files": [binary, secret]}]))
    assert "(binary: not shown)" in text and "a secrets file by its name" in text
    for name in (".env", ".env.local", "deploy/server.pem", "keys/id_rsa", "id_ed25519.pub", "app/secrets.json", ".npmrc"):
        assert P.WITHHELD_PATH.search(name), name
    for name in ("src/environment.ts", "docs/keys.md", "src/env.py", "src/cart.py"):
        assert not P.WITHHELD_PATH.search(name), name


# ------------------------------------------------------------------------------------------------- 3. the check, on this head

def test_a_check_measured_on_this_head_is_a_result_and_a_red_one_carries_its_tail(bridge):
    _B, P = _mods()
    head = "a" * 40
    green, missing = P.check_section({"check_state": "green", "check_head": head, "check_line": "ok"}, "pytest -q", "", head)
    assert not missing and "`pytest -q` is green." in green and "keeps no output" in green
    excerpt = "\n".join("noise %d" % n for n in range(400)) + "\nFAILED tests/test_cart.py::test_total - assert 1 == 2"
    red, missing = P.check_section({"check_state": "red", "check_head": head, "check_excerpt": excerpt}, "pytest -q", "", head)
    assert not missing and "`pytest -q` is red." in red and "Output, the last lines:" in red
    assert "FAILED tests/test_cart.py::test_total - assert 1 == 2" in red and "noise 0\n" not in red, "the tail, not the head"
    assert len(red) < P.CHECK_TAIL_CHARS + 400


def test_a_check_with_no_result_on_this_head_is_missing_and_the_packet_says_so(bridge):
    B, P = _mods()
    new, old = "b" * 40, "a" * 40
    stale, missing = P.check_section({"check_state": "green", "check_head": old}, "pytest -q", "", new)
    assert missing and "has not run on this head yet" in stale and "NO result on this head (%s)" % new[:12] in stale
    assert not B.check_measured({"check_state": "green", "check_head": old}, "pytest -q", new)
    assert B.check_measured({"check_state": "green", "check_head": new}, "pytest -q", new)
    assert not B.check_measured({"check_state": "green"}, "pytest -q", new), "no head on the record: a result for no head counts for none"
    assert B.check_measured({"check_state": "green", "check_head": old}, "pytest -q"), "no head asked: the state stands"
    _text, none = P.check_section({}, "pytest -q", "", new)
    assert none is True
    unmeasured, missing = P.check_section({"check_state": "unmeasured", "check_head": ""}, "pytest -q", "", new)
    assert missing and "not measured" in unmeasured
    suite, missing = P.check_section({"test_green": True, "test_head": new, "test_line": "212 passed"}, "", "", new)
    assert not missing and "the suite is green: 212 passed" in suite
    old_suite, missing = P.check_section({"test_green": True, "test_head": old, "test_line": "212 passed"}, "", "", new)
    assert missing and "NOT measured on this head" in old_suite, "a suite run of another head is no result for this one"
    headless, missing = P.check_section({"test_green": True, "test_line": "212 passed"}, "", "", new)
    assert missing and "NOT measured on this head" in headless
    assert P.check_section({}, "", "", new)[1] is True


def test_a_stage_zero_check_keeps_its_own_sentence_in_the_packet(bridge):
    _B, P = _mods()
    head = "c" * 40
    text, missing = P.check_section({"check_state": "green", "check_head": head}, "npx vitest run a.spec.js", "runs", head)
    assert not missing and "red on purpose" in text


# ------------------------------------------------------------------------------------------------- 4. no secrets

def test_a_packet_masks_the_secrets_in_force_and_the_shapes_the_commit_gate_refuses(bridge, monkeypatch):
    _B, P = _mods()
    import rigcore.common.config as cfg
    monkeypatch.setattr(cfg, "LITELLM_KEY", "gateway-master-ABCDEFGH123456")
    leak = 'KEY = "sk-abcdefghijklmnopqrstuvwxyz0123456789"\nGW = "gateway-master-ABCDEFGH123456"\nG = "AIza' + "x" * 30 + '"\n'
    header = "-----BEGIN RSA PRIVATE KEY-----"
    part = {"project": "demo", "diff": "+" + leak.replace("\n", "\n+") + "+" + header + "\n", "diff_cut": False,
            "files": [_info("src/conf.py", leak + header + "\n")]}
    text, _missing = P.build_text({}, "task/x", "main", "d" * 40, "it works", "", "", [], parts=[part])
    for secret in ("sk-abcdefghijklmnopqrstuvwxyz0123456789", "gateway-master-ABCDEFGH123456", "AIza" + "x" * 30, header):
        assert secret not in text, secret
    assert "•••" in text


def test_a_secrets_file_is_never_read_into_the_packet(bridge, tmp_path, monkeypatch):
    _B, P = _mods()
    import rigcore.canvas as canvas
    import rigcore.common.config as cfg
    repo = _repo(tmp_path)
    _commit(repo, "a.txt", "a\n", "base")
    _git(repo, "checkout", "-q", "-b", "task/x")
    _commit(repo, ".env", "TOKEN=hunter2-not-a-known-shape\n")
    _commit(repo, "src/ok.py", "ok = 1\n")
    _git(repo, "checkout", "-q", "master")
    monkeypatch.setattr(cfg, "CANVAS_PROJECT_ROOT", str(repo.parent))
    monkeypatch.setattr(canvas, "oh_post", lambda path, body: _bash(body.get("command", ""), body.get("timeout")))
    parts = P.read_parts("cid", ["proj"], "task/x")
    by_path = {f["path"]: f for f in parts[0]["files"]}
    assert by_path[".env"]["withheld"] is True and by_path[".env"]["full"] is None and by_path[".env"]["hunks"] == ""
    assert by_path["src/ok.py"]["full"] == "ok = 1"


# ------------------------------------------------------------------------------------------------- 5. what is read, with real git

def _branch_with_files(tmp_path):
    repo = _repo(tmp_path)
    big = "".join("def f%d():\n    return %d\n" % (n, n) for n in range(300))
    _commit(repo, "a.txt", "a\n", "base")
    _commit(repo, "src/big.py", big, "base big")
    _git(repo, "checkout", "-q", "-b", "task/x")
    small = "".join("line %d\n" % n for n in range(1, 31))
    _commit(repo, "src/small.py", small, "small")
    _commit(repo, "src/big.py", big.replace("return 150", "return 999"), "touch big")
    with open(os.path.join(str(repo), "img.bin"), "wb") as fh:
        fh.write(b"\x00\x01\x02\xff" * 64)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "binary")
    _git(repo, "checkout", "-q", "master")
    return repo


def test_read_parts_reads_the_diff_and_each_file_whole_or_as_hunks_with_real_git(bridge, tmp_path, monkeypatch):
    _B, P = _mods()
    import rigcore.canvas as canvas
    import rigcore.common.config as cfg
    repo = _branch_with_files(tmp_path)
    monkeypatch.setattr(cfg, "CANVAS_PROJECT_ROOT", str(repo.parent))
    monkeypatch.setattr(canvas, "oh_post", lambda path, body: _bash(body.get("command", ""), body.get("timeout")))
    parts = P.read_parts("cid", ["proj"], "task/x")
    assert len(parts) == 1 and "return 999" in parts[0]["diff"] and parts[0]["diff_cut"] is False
    files = {f["path"]: f for f in parts[0]["files"]}
    assert set(files) == {"src/small.py", "src/big.py", "img.bin"}
    assert files["src/small.py"]["lines"] == 30 and files["src/small.py"]["full"].splitlines()[0] == "line 1" and files["src/small.py"]["full"].endswith("line 30")
    big = files["src/big.py"]
    assert big["lines"] == 600 and big["full"] is None, "over the cap: no whole text"
    assert "+    return 999" in big["hunks"] and "     return 149" in big["hunks"], "the hunk and its context lines"
    assert big["outline"][0] == (1, "def f0():") and len(big["outline"]) <= P.OUTLINE_MAX + 1
    assert files["img.bin"]["binary"] is True and files["img.bin"]["full"] is None
    text = P.render_packet(_facts(parts))
    assert P.modes_of(text) == {"src/small.py": "whole", "src/big.py": "hunks", "img.bin": "named"} and len(text) <= P.PACKET_MAX_CHARS


def test_a_re_review_reads_the_range_since_the_last_reviewed_head(bridge, tmp_path, monkeypatch):
    _B, P = _mods()
    import rigcore.canvas as canvas
    import rigcore.common.config as cfg
    repo = _repo(tmp_path)
    _commit(repo, "a.txt", "a\n", "base")
    _git(repo, "checkout", "-q", "-b", "task/x")
    _commit(repo, "src/first.py", "first = 1\n", "first")
    since = _git(repo, "rev-parse", "HEAD").strip()
    _commit(repo, "src/second.py", "second = 2\n", "second")
    _git(repo, "checkout", "-q", "master")
    monkeypatch.setattr(cfg, "CANVAS_PROJECT_ROOT", str(repo.parent))
    monkeypatch.setattr(canvas, "oh_post", lambda path, body: _bash(body.get("command", ""), body.get("timeout")))
    parts = P.read_parts("cid", ["proj"], "task/x", since=since)
    assert [f["path"] for f in parts[0]["files"]] == ["src/second.py"] and "first" not in parts[0]["diff"]


# ------------------------------------------------------------------------------------------------- 6. inline or a file, by size

def _stub_parts(monkeypatch, P, files):
    part = {"project": "demo", "diff": "+x\n", "diff_cut": False, "files": files, "generated": []}
    monkeypatch.setattr(P, "read_parts", lambda cid, projects, branch, since=None: [part])


def test_a_small_packet_is_inline_and_no_file_is_written(bridge, monkeypatch):
    _B, P = _mods()
    _stub_parts(monkeypatch, P, [_info("a.py", "a = 1\n")])
    wrote = []
    monkeypatch.setattr(P, "write_file", lambda path, text: wrote.append(path) or True)
    got = P.prepare("cid-aaaa", {}, ["demo"], "task/x", "main", "e" * 40, "/workspace/.worktrees/cid/demo", "it works")
    assert got["inline"] is True and got["path"] == "" and wrote == [] and got["chars"] == len(got["text"]) <= P.PACKET_INLINE_CHARS


def test_a_larger_packet_is_a_file_beside_the_tree_and_a_failed_write_is_no_packet(bridge, monkeypatch):
    _B, P = _mods()
    _stub_parts(monkeypatch, P, [_info("a.py", "a = 1\n" * 600)])
    wrote = {}
    monkeypatch.setattr(P, "write_file", lambda path, text: wrote.update(path=path, text=text) or True)
    got = P.prepare("cid-aaaa", {}, ["demo"], "task/x", "main", "e" * 40, "/workspace/.worktrees/cid/demo", "it works")
    assert got["inline"] is False and got["path"] == "/workspace/.worktrees/cid/REVIEW-PACKET-cid-aaaa-eeeeeeee.md" == wrote["path"]
    assert wrote["text"] == got["text"] and len(got["text"]) > P.PACKET_INLINE_CHARS
    monkeypatch.setattr(P, "write_file", lambda path, text: False)
    assert P.prepare("cid-aaaa", {}, ["demo"], "task/x", "main", "e" * 40, "/workspace/.worktrees/cid/demo", "it works") is None
    monkeypatch.setattr(P, "read_parts", lambda *a, **k: [])
    assert P.prepare("cid-aaaa", {}, ["demo"], "task/x", "main", "e" * 40, "/w/cid/demo", "it works") is None, "nothing read: no packet"

    def boom(*a, **k):
        raise RuntimeError("canvas down")
    monkeypatch.setattr(P, "read_parts", boom)
    assert P.prepare("cid-aaaa", {}, ["demo"], "task/x", "main", "e" * 40, "/w/cid/demo", "it works") is None, "never raises"


def test_the_packet_file_is_written_readable_and_removed_with_real_bash(bridge, tmp_path, monkeypatch):
    _B, P = _mods()
    import rigcore.canvas as canvas
    monkeypatch.setattr(canvas, "oh_post", lambda path, body: _bash(body.get("command", ""), body.get("timeout")))
    home = str(tmp_path / "wt" / "aaaaaaaa" / "demo")
    path = P.packet_path(home, "aaaaaaaa-1111", "1234567890abcdef")
    assert path == str(tmp_path / "wt" / "aaaaaaaa" / "REVIEW-PACKET-aaaaaaaa-12345678.md")
    text = "# Review packet\nunicode: відповідь 'quotes' \"double\" $HOME `ticks`\n" + "x" * 20000
    assert P.write_file(path, text) is True
    with open(path, encoding="utf-8") as fh:
        assert fh.read() == text
    assert oct(os.stat(path).st_mode & 0o777) == "0o644"
    assert P.discard_file(str(tmp_path / "wt" / "aaaaaaaa" / "notes.md")) is False, "only a packet is ever removed"
    assert P.discard_file(path) is True and not os.path.exists(path)


# ------------------------------------------------------------------------------------------------- 7. the brief's rules

PACKET_FILE = {"text": "PACKET TEXT", "path": "/workspace/.worktrees/cid/REVIEW-PACKET-cid-abc.md", "inline": False, "check_missing": False}


def test_the_brief_sends_the_reviewer_to_the_packet_with_a_budget_and_no_second_diff(bridge):
    B, _P = _mods()
    text = B.build("main", "task/x", ["demo"], "it works", "green", check="pytest -q", packet=PACKET_FILE)
    assert "4. Read the review packet first: in ONE call, `cat /workspace/.worktrees/cid/REVIEW-PACKET-cid-abc.md`." in text
    assert "Do not run `git diff` again and do not read a file the packet already shows." in text
    assert "at most %d more tool calls" % B.TOOL_BUDGET in text and B.TOOL_BUDGET == 10
    assert "each to settle one doubt you can name" in text and "A call with no doubt behind it is not made." in text
    assert "Then submit" in text and "6. Answer one question" in text
    assert "4. Read `git diff" not in text, "the plain reading step is replaced, not added to"
    assert "PACKET TEXT" not in text, "a file packet is read from its file, not repeated in the brief"


def test_the_brief_scope_rules_survive_the_packet(bridge):
    B, _P = _mods()
    text = B.build("main", "task/x", ["demo"], "it works", "green", check="pytest -q", files=["app/a.py"], diff_paths=["app/a.py"], packet=PACKET_FILE)
    assert B.FINDING_RULE in text, "one definition of a finding, with the caller the diff broke"
    assert "The author may change only these files: app/a.py" in text and "The diff touches: app/a.py." in text
    assert "git branch --show-current" in text and "Never `git checkout`" in text and B.REVIEW_TOOL_NAME in text
    assert "No tool? End with a ```findings block" in text


def test_the_brief_runs_the_check_once_only_when_the_packet_has_no_result(bridge):
    B, _P = _mods()
    have = B.build("main", "task/x", ["demo"], "it works", "green", check="pytest -q", packet=PACKET_FILE)
    assert B.CHECK_RULE_RESULT in have and "run `pytest -q`" not in have
    miss = B.build("main", "task/x", ["demo"], "it works", "not run", check="pytest -q", packet=dict(PACKET_FILE, check_missing=True))
    assert "run `pytest -q` once, and only once; that call is one of the 10." in miss and B.CHECK_RULE_RESULT not in miss
    none = B.build("main", "task/x", ["demo"], "it works", "no run", packet=dict(PACKET_FILE, check_missing=True))
    assert B.CHECK_RULE_NONE in none


def test_a_small_packet_ends_the_brief_inline_after_every_other_instruction(bridge):
    B, _P = _mods()
    inline = {"text": "# Review packet\nSMALL", "path": "", "inline": True, "check_missing": False}
    text = B.build("main", "task/x", ["demo"], "it works", "green", check="pytest -q", files=["a.py"], recheck="RECHECK BLOCK", carried="CARRIED",
                   note="\nNOTE", packet=inline)
    assert "it is at the end of this message, under REVIEW PACKET" in text
    assert text.endswith("\n\nREVIEW PACKET\n# Review packet\nSMALL")
    assert text.index("RECHECK BLOCK") < text.index("CARRIED") < text.index("NOTE") < text.index("REVIEW PACKET\n# Review")


def test_a_task_with_no_packet_keeps_the_old_reading_rules(bridge):
    B, _P = _mods()
    text = B.build("main", "task/x", ["demo"], "it works", "green")
    assert "4. Read `git diff main...task/x`. Read only the files it touches." in text and "REVIEW PACKET" not in text
    assert "5. Answer one question" in text and "tool calls" not in text


def test_the_step_limit_and_its_nudges_are_not_touched(bridge):
    import rigcore.common.config as cfg
    assert cfg.REVIEW_ITERATIONS == int(os.environ.get("REVIEW_ITERATIONS") or 80), "the safety net stays at its own number"
    assert cfg.BUDGET_RUNGS == (os.environ.get("BUDGET_RUNGS") or "0.5,0.75,0.9"), "the 50/75/90 rungs are still configured"


# ------------------------------------------------------------------------------------------------- 8. the one door

FIX = "task title"


def _door(bridge, monkeypatch, packet, row=None):
    import rigcore.review.start as start
    made, saved = {}, {}
    base = dict({"task": "demo-1", "branch": "task/x", "check_state": "green", "check_head": "f" * 40}, **(row or {}))
    monkeypatch.setattr(start, "review_refused", lambda *a, **k: "")
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: dict(base))
    monkeypatch.setattr(start._records, "save_goal", lambda cid, r: saved.update({cid: r}))
    monkeypatch.setattr(start._records, "update_goal", lambda cid, fn: None)
    monkeypatch.setattr(start._git, "branch_head", lambda cid, project: "f" * 40)
    monkeypatch.setattr(start._validate, "changed_file_paths", lambda project, branch: ["src/a.py"])
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **k: {
        "lane": "review", "reason": "independent", "author_model": "m", "author_source": "spend"})
    monkeypatch.setattr(start._git, "ensure_task_tree", lambda *a, **k: (True, ""))
    monkeypatch.setattr(start._git, "task_home", lambda cid, row=None: "/workspace/.worktrees/cid/demo")
    monkeypatch.setattr(start._git, "base_branch_name", lambda p: "master")
    monkeypatch.setattr(start._static, "_bundle_task_file_text", lambda cid, projects: "---\ncheck: pytest -q\nacceptance: the discount is applied\n---\n# demo\n")
    monkeypatch.setattr(start._dispatch, "start_conversation", lambda brief, **kw: made.update(kw, brief=brief) or {"id": "r1", "rig_lane": "review"})
    monkeypatch.setattr(start._canvas, "oh_get", lambda *a, **k: {})
    asked = {}
    monkeypatch.setattr(start._packet, "prepare", lambda *a, **k: asked.update(args=a, kw=k) or packet)
    assert start.start_reviewer("cid-aaaa", ["demo"], "task/x", FIX) == "r1"
    return made, saved, asked


def test_start_reviewer_hands_the_reviewer_the_packet_and_records_what_it_held(bridge, monkeypatch):
    made, saved, asked = _door(bridge, monkeypatch, dict(PACKET_FILE, chars=12345, head="f" * 40))
    assert "`cat /workspace/.worktrees/cid/REVIEW-PACKET-cid-abc.md`" in made["brief"] and "at most 10 more tool calls" in made["brief"]
    assert asked["args"][5] == "f" * 40 and asked["args"][6] == "/workspace/.worktrees/cid/demo", "the head this round reads, and the tree it stands in"
    assert "the discount is applied" in asked["args"][7] and asked["kw"]["check"] == "pytest -q"
    assert saved["r1"]["review_packet"] == {"path": PACKET_FILE["path"], "chars": 12345, "inline": False, "check_missing": False, "head": "f" * 40}


def test_start_reviewer_keeps_the_old_brief_when_no_packet_could_be_made(bridge, monkeypatch):
    made, saved, _asked = _door(bridge, monkeypatch, None)
    assert "4. Read `git diff master...task/x`." in made["brief"] and "REVIEW PACKET" not in made["brief"]
    assert "review_packet" not in saved["r1"]


def test_a_check_recorded_on_another_head_reads_as_not_run_in_the_brief_too(bridge, monkeypatch):
    made, _saved, _asked = _door(bridge, monkeypatch, None, row={"check_head": "0" * 40})
    assert "`pytest -q` has not run on this head yet" in made["brief"]


def test_retiring_a_reviewer_removes_its_packet_file(bridge, monkeypatch):
    import rigcore.review.packet as P
    import rigcore.review.watch as W
    gone = []
    monkeypatch.setattr(P, "discard_file", lambda path: gone.append(path) or True)
    monkeypatch.setattr(W._records, "recall_goal", lambda cid: {"review_of": "", "review_packet": {"path": "/w/cid/REVIEW-PACKET-cid-abc.md"}})
    monkeypatch.setattr(W._canvas, "oh_post", lambda *a, **k: {})
    monkeypatch.setattr(W._canvas, "request", lambda *a, **k: type("R", (), {"status_code": 500})())
    assert W.retire_reviewer("r1") is False
    assert gone == ["/w/cid/REVIEW-PACKET-cid-abc.md"]
