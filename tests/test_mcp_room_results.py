"""Room results remain usable without the live room, and downloads are verified before writing."""
import base64
import hashlib
import importlib.util
import io
from pathlib import Path
import sys
import tarfile
import types

import pytest
import conftest


CID = "12345678-1234-1234-1234-123456789abc"


@pytest.fixture
def ops(monkeypatch):
    class FastMCP:
        def __init__(self, *a, **k):
            pass

        def tool(self, *a, **k):
            return lambda fn: fn

    fake = types.ModuleType("mcp.server.fastmcp")
    fake.FastMCP = FastMCP
    for name in ("mcp", "mcp.server", "mcp.server.auth"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    _stub = type("_Stub", (), {"__init__": lambda self, *a, **k: None})
    provider = types.ModuleType("mcp.server.auth.provider")
    provider.TokenVerifier, provider.AccessToken = _stub, _stub
    monkeypatch.setitem(sys.modules, "mcp.server.auth.provider", provider)
    settings = types.ModuleType("mcp.server.auth.settings")
    settings.AuthSettings = _stub
    monkeypatch.setitem(sys.modules, "mcp.server.auth.settings", settings)
    monkeypatch.setitem(sys.modules, "mcp.server.fastmcp", fake)
    spec = importlib.util.spec_from_file_location("rig_ops_results_test", conftest.REPO_ROOT + "/rig/mcp/rig_ops.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_room_row", lambda *a: pytest.fail("full saved cid must not require a live room"))
    return module


def archive():
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        data = b"the actual source\n"
        entry = tarfile.TarInfo("trees/0/source.txt")
        entry.size = len(data)
        tar.addfile(entry, io.BytesIO(data))
    return buffer.getvalue()


def test_upload_sends_exact_selected_bytes_with_checksums(ops, monkeypatch, tmp_path):
    source = tmp_path / "input.bin"
    data = b"\x00binary input\xff\n"
    source.write_bytes(data)
    calls = []

    def post(path, body, timeout):
        calls.append(body)
        assert path == "/api/dash/agent-work" and timeout == 180
        assert body["action"] == "upload" and body["project"] == "agent-test"
        entry, = body["files"]
        assert entry["path"] == "inputs/input.bin"
        assert base64.b64decode(entry["data"]) == data
        assert entry["sha256"] == hashlib.sha256(data).hexdigest()
        return {"ok": True, "commit": "baseline"}

    monkeypatch.setattr(ops, "_panel_post", post)
    answer = ops.task_upload("agent-test", [{"source": str(source), "path": "inputs/input.bin"}])
    assert answer == {"ok": True, "commit": "baseline"}
    assert len(calls) == 1


@pytest.mark.parametrize("target", ["../escape", "/absolute", "a/../b", ".git/config", "a\\b", "a//b"])
def test_upload_refuses_invalid_paths_before_network(ops, monkeypatch, tmp_path, target):
    source = tmp_path / "input"
    source.write_text("input")
    monkeypatch.setattr(ops, "_panel_post", lambda *a, **k: pytest.fail("invalid upload must stay local"))
    assert ops.task_upload("agent-test", [{"source": str(source), "path": target}])["ok"] is False


def test_upload_refuses_oversized_input_before_network(ops, monkeypatch, tmp_path):
    source = tmp_path / "large"
    with source.open("wb") as stream:
        stream.truncate(16 * 1024 * 1024 + 1)
    monkeypatch.setattr(ops, "_panel_post", lambda *a, **k: pytest.fail("oversized upload must stay local"))
    assert ops.task_upload("agent-test", [{"source": str(source), "path": "large"}])["ok"] is False


def test_panel_post_keeps_complete_artifact_chunk_json(ops, monkeypatch):
    import json
    payload = {"ok": True, "data": "a" * 20000}

    def remote(host, script, **kwargs):
        assert kwargs["truncate_output"] is False
        return {"exit_code": 0, "stdout": json.dumps(payload), "stderr": ""}

    monkeypatch.setattr(ops, "_local_addresses", lambda: {"127.0.0.1", "localhost"})
    monkeypatch.setattr(ops, "run_remote", remote)
    assert ops._panel_post("/api/dash/agent-work", {"action": "download"}) == payload


def wire_panel(monkeypatch, ops, data, corrupt=False):
    digest = hashlib.sha256(data).hexdigest()
    result = dict(room={"status": "finished"}, outcome="done", outcome_note="verified",
                  branch="main", last_message={"source": "agent", "text": "Ready for use."},
                  changes=[{"changed_files": ["A\tsource.txt"], "head": "abc", "diff": "full patch"}],
                  artifact_bytes=len(data), artifact_sha256=digest)
    calls = []

    def post(path, body, timeout):
        assert path == "/api/dash/agent-work" and body["cid"] == CID
        calls.append(body)
        if body["action"] == "result":
            assert timeout == 180
            return {"ok": True, "result": result}
        assert timeout == 60 and body["sha256"] == digest
        offset = body["offset"]
        part = data[offset:offset + 31]
        if corrupt and offset == 0:
            part = bytes([part[0] ^ 1]) + part[1:]
        return dict(ok=True, data=base64.b64encode(part).decode(), next_offset=offset + len(part), sha256=digest)

    monkeypatch.setattr(ops, "_panel_post", post)
    return result, calls


def test_saved_result_summary_preserves_agent_message_outcome_and_files(ops, monkeypatch):
    original, calls = wire_panel(monkeypatch, ops, archive())
    result = ops.room_result(CID)
    assert result["ok"] is True and result["cid"] == CID
    for key in ("outcome", "outcome_note", "last_message", "branch", "artifact_bytes", "artifact_sha256"):
        assert result[key] == original[key]
    assert result["changes"] == [{"changed_files": ["A\tsource.txt"], "head": "abc"}]
    assert len(calls) == 1


def test_download_writes_verified_tar_without_extracting(ops, monkeypatch, tmp_path):
    data = archive()
    _, calls = wire_panel(monkeypatch, ops, data)
    result = ops.room_download(CID, str(tmp_path))
    assert result["ok"] is True
    path = Path(result["path"])
    assert path.read_bytes() == data and result["bytes"] == len(data)
    assert result["sha256"] == hashlib.sha256(data).hexdigest()
    assert len([call for call in calls if call["action"] == "download"]) > 1
    assert list(tmp_path.iterdir()) == [path]
    with tarfile.open(path, "r:gz") as tar:
        assert tar.extractfile("trees/0/source.txt").read() == b"the actual source\n"


def test_checksum_mismatch_refuses_write(ops, monkeypatch, tmp_path):
    wire_panel(monkeypatch, ops, archive(), corrupt=True)
    result = ops.room_download(CID, str(tmp_path))
    assert result == {"ok": False, "error": "artifact checksum mismatch"}
    assert list(tmp_path.iterdir()) == []


def test_download_never_overwrites_existing_file(ops, monkeypatch, tmp_path):
    data = archive()
    info, _ = wire_panel(monkeypatch, ops, data)
    target = tmp_path / (CID + "-" + info["artifact_sha256"][:12] + ".tar.gz")
    target.write_bytes(b"keep existing")
    assert ops.room_download(CID, str(tmp_path))["ok"] is False
    assert target.read_bytes() == b"keep existing"


def test_panel_refusal_prevents_download(ops, monkeypatch, tmp_path):
    monkeypatch.setattr(ops, "_panel_post", lambda *a, **k: {"ok": False, "error": "snapshot unavailable"})
    assert ops.room_download(CID, str(tmp_path)) == {"ok": False, "error": "snapshot unavailable"}
    assert list(tmp_path.iterdir()) == []
