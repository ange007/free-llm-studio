"""A stand-in for the consumer's notice hook, for the tests of the gateway tools that notify through `lib/notify.py`
(docs/research/2026-10-18-core-as-a-dependency-design.md, W2-W5). No host, no network.

    stub = hookstub.Hook(tmp_path, monkeypatch)      # FREE_LLM_NOTIFY names an executable that only records its argv
    ...run the tool...
    stub.calls()                                     # [["--quiet", "--source", "model-guard", "<text>"], ...]

    hookstub.no_hook(tmp_path, monkeypatch)          # FREE_LLM_NOTIFY is empty: nothing is told, the notice is recorded
    hookstub.notices(tmp_path)                       # the rows of the local record

Both point FREE_LLM_ETC at an empty directory (so a host's real hooks.env is never read) and FREE_LLM_NOTICES at
a file of the test's own.
"""
import json
import stat
import sys

NOTICES_NAME = "notices.jsonl"


def _isolate(tmp_path, monkeypatch):
    etc = tmp_path / "hook-etc"
    etc.mkdir(exist_ok=True)
    monkeypatch.setenv("FREE_LLM_ETC", str(etc))
    monkeypatch.setenv("FREE_LLM_NOTICES", str(tmp_path / NOTICES_NAME))
    monkeypatch.delenv("FREE_LLM_LIB", raising=False)


class Hook:
    def __init__(self, tmp_path, monkeypatch):
        _isolate(tmp_path, monkeypatch)
        self.log = tmp_path / "hook-calls.jsonl"
        self.path = tmp_path / "hook"
        self.path.write_text("#!%s\nimport json, sys\nwith open(%r, 'a') as fh:\n    fh.write(json.dumps(sys.argv[1:]) + '\\n')\n"
                             % (sys.executable, str(self.log)))
        self.path.chmod(self.path.stat().st_mode | stat.S_IXUSR)
        monkeypatch.setenv("FREE_LLM_NOTIFY", str(self.path))

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines() if line.strip()]


def no_hook(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    monkeypatch.setenv("FREE_LLM_NOTIFY", "")


def notices(tmp_path):
    path = tmp_path / NOTICES_NAME
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _row_of(argv):
    """The local record a call with this hook argv must leave when there is no hook: source, text, urgent, and the options it named."""
    row = {"source": argv[argv.index("--source") + 1], "text": argv[-1], "urgent": "--urgent" in argv}
    for flag in ("severity", "kind", "category"):
        if "--" + flag in argv:
            row[flag] = argv[argv.index("--" + flag) + 1]
    return row


def expect_hook(tmp_path, monkeypatch, raise_notices):
    """`raise_notices()` makes the tool say what it has to say and returns the argv list (without the hook's own path) it must
    have sent. With a stub hook exactly that arrives, in that order, and the local record stays empty."""
    stub = Hook(tmp_path, monkeypatch)
    expected = raise_notices()
    assert stub.calls() == expected
    assert notices(tmp_path) == []


def expect_local(tmp_path, monkeypatch, raise_notices):
    """The same notices with no hook: nothing is told, each is recorded locally with the same source, text and options."""
    no_hook(tmp_path, monkeypatch)
    expected = raise_notices()
    rows = notices(tmp_path)
    assert len(rows) == len(expected) and all("hook_error" not in row for row in rows)
    assert [{k: row[k] for k in _row_of(argv)} for row, argv in zip(rows, expected)] == [_row_of(argv) for argv in expected]
