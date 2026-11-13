"""The conversation MCP exposes only activity identifiers and treats partial reads as unknown."""
import os

import conftest


SERVER = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "conversation-mcp", "server.py")


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class _Canvas:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append((url, params, timeout))
        return self.pages[params.get("page_id")]


def _symbols(canvas):
    return conftest.load_symbols_from_script(
        SERVER,
        ["ACTIVE_CONVERSATION_STATUSES", "IDLE_CONVERSATION_STATUSES", "_all_conversations", "active_conversations"],
        extra_globals={"CANVAS": canvas, "CANVAS_URL": "http://canvas"},
    )


def test_activity_reads_every_page_and_returns_only_ids_statuses_and_timestamps():
    canvas = _Canvas({
        None: _Response({"items": [
            {"id": "12345678-aaaa", "execution_status": "running", "updated_at": "2026-11-13T12:00:00Z",
             "title": "private title", "conversation": "private contents"},
            {"id": "87654321-bbbb", "execution_status": "idle", "updated_at": "2026-11-13T11:00:00Z"},
            {"id": "finished-1", "execution_status": "finished"},
        ], "next_page_id": "opaque-cursor"}),
        "opaque-cursor": _Response({"items": [
            {"id": "abcdefgh-cccc", "execution_status": "waiting_for_confirmation", "updated_at": ""},
            {"id": "paused-1", "execution_status": "paused"},
        ], "next_page_id": None}),
    })
    got = _symbols(canvas)["active_conversations"]()

    assert got == {"ok": True, "known": True, "count": 3, "conversations": [
        {"id": "12345678", "status": "running", "active": True, "updated_at": "2026-11-13T12:00:00Z"},
        {"id": "87654321", "status": "idle", "active": False, "updated_at": "2026-11-13T11:00:00Z"},
        {"id": "abcdefgh", "status": "waiting_for_confirmation", "active": True, "updated_at": ""},
    ]}
    assert [call[1] for call in canvas.calls] == [{"limit": 100}, {"limit": 100, "page_id": "opaque-cursor"}]
    assert "private title" not in repr(got) and "private contents" not in repr(got)


def test_a_failed_page_is_unknown_not_an_empty_active_list():
    class Offline:
        def get(self, *args, **kwargs):
            raise OSError("connection refused")

    got = _symbols(Offline())["active_conversations"]()

    assert got["ok"] is False and got["known"] is False
    assert "conversations" not in got and "connection refused" in got["error"]


def test_a_repeated_page_cursor_is_unknown_not_a_partial_answer():
    canvas = _Canvas({
        None: _Response({"items": [{"id": "12345678-aaaa", "execution_status": "running"}], "next_page_id": "same"}),
        "same": _Response({"items": [], "next_page_id": "same"}),
    })

    got = _symbols(canvas)["active_conversations"]()

    assert got["ok"] is False and got["known"] is False
    assert "repeated a page cursor" in got["error"] and "conversations" not in got


def test_a_relevant_conversation_without_an_id_is_unknown():
    canvas = _Canvas({None: _Response({"items": [{"execution_status": "running"}], "next_page_id": None})})

    got = _symbols(canvas)["active_conversations"]()

    assert got["ok"] is False and got["known"] is False
    assert "without an identifier" in got["error"]
