"""A client that hangs up before the panel answers is no server error.

2026-11-08: review-server logged 17 BrokenPipeError tracebacks in an hour (the bridge's and probes' timeouts while the panel was busy or
restarting); rig-ship's verify counts every traceback since the ship as a failure, so each ship that restarted the panel failed its first
verify and had to be run again.
"""
import io
import sys

import conftest  # noqa: F401


def _error_of(review_server, exc):
    server = review_server.PanelServer.__new__(review_server.PanelServer)
    printed = io.StringIO()
    saved = sys.stderr
    sys.stderr = printed
    try:
        try:
            raise exc
        except Exception:                                              # noqa: BLE001
            server.handle_error(None, ("127.0.0.1", 1))
    finally:
        sys.stderr = saved
    return printed.getvalue()


def test_a_hang_up_prints_no_traceback(review_server):
    assert "Traceback" not in _error_of(review_server, BrokenPipeError(32, "Broken pipe"))
    assert "Traceback" not in _error_of(review_server, ConnectionResetError(104, "Connection reset by peer"))


def test_a_real_error_still_prints_its_traceback(review_server):
    assert "Traceback" in _error_of(review_server, ValueError("a real bug"))
