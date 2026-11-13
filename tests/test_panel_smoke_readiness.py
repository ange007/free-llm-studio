"""The smoke reports unfinished API requests instead of accepting an unrendered page."""
import os
import runpy
import types


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SMOKE = runpy.run_path(os.path.join(ROOT, "rig", "panel-smoke"))


def test_readiness_timeout_names_pending_api_without_query_values():
    class Page:
        def __init__(self):
            self.listeners = {}

        def on(self, event, fn):
            self.listeners[event] = fn

        def remove_listener(self, event, fn):
            assert self.listeners.pop(event) is fn

        def goto(self, url, wait_until, timeout):
            assert wait_until == "domcontentloaded" and timeout == 20000
            self.request = types.SimpleNamespace(url="https://panel.invalid/api/dash/throughput?private=not-for-log")
            self.listeners["request"](self.request)

        def wait_for_function(self, script, arg, timeout):
            assert script == SMOKE["READY_JS"] and arg == "/dash"
            assert timeout == SMOKE["READY_TIMEOUT_MS"]
            raise TimeoutError("fixture content remained loading")

    page, findings = Page(), []
    SMOKE["check_page"](page, "/dash", findings)
    assert len(findings) == 1
    assert "content not ready" in findings[0] and "pending API: /api/dash/throughput" in findings[0]
    assert "private" not in findings[0] and "not-for-log" not in findings[0]
    assert set(page.listeners) == {"console", "pageerror"}
