"""First paint waits for real content, independently of optional or polling requests."""
import json
import os
import runpy

import test_projects_page as projects


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SMOKE = runpy.run_path(os.path.join(ROOT, "rig", "panel-smoke"))


def test_projects_render_while_optional_proposals_are_pending(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    projects._serve_projects(rs, tmp_path)
    context = browser.new_context()
    page = context.new_page()
    proposals = []
    page.route("**/api/dash/proposed", lambda route: proposals.append(route))
    page.goto(base_url + "/projects", wait_until="domcontentloaded")
    page.wait_for_selector(".proj")
    page.wait_for_function("proposalsLoading")
    assert len(proposals) == 1
    assert page.evaluate(SMOKE["READY_JS"], "/projects") == {"ready": True}
    page.evaluate("load(); load(); load();")
    page.wait_for_function("!loading")
    assert len(proposals) == 1, "refreshes must not duplicate a pending optional request"
    proposals[0].fulfill(content_type="application/json", body=json.dumps({
        "projects": [{"project": "demo", "count": 7}]}))
    page.wait_for_selector(".pprop:has-text('7')")
    assert page.locator("#list .sk").count() == 0
    context.close()


def test_projects_refreshes_do_not_overlap_a_pending_primary_request(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    projects._serve_projects(rs, tmp_path)
    context = browser.new_context()
    page = context.new_page()
    requests = []
    page.route("**/api/projects", lambda route: requests.append(route))
    page.goto(base_url + "/projects", wait_until="domcontentloaded")
    page.wait_for_function("loading")
    page.evaluate("load(); load(); load();")
    assert len(requests) == 1
    assert page.evaluate(SMOKE["READY_JS"], "/projects") is False
    requests[0].fulfill(content_type="application/json", body=json.dumps({"error": "fixture read failed"}))
    page.wait_for_selector("#err", state="visible")
    assert "fixture read failed" in page.evaluate(SMOKE["READY_JS"], "/projects")["error"]
    context.close()


def test_dashboard_readiness_checks_every_selected_block_and_ignores_hidden_tabs(browser):
    context = browser.new_context()
    page = context.new_page()
    page.set_content("""<main><div id=rooms>Room content</div><div id=throughput><div class=sk></div></div>
        <div id=routes hidden><div class=sk></div></div></main>
        <script>const tabSpec = () => ({blocks: ['rooms', 'throughput']});</script>""")
    assert page.evaluate(SMOKE["READY_JS"], "/dash") is False
    page.evaluate("document.querySelector('#throughput').innerHTML = 'Measured throughput'")
    assert page.evaluate(SMOKE["READY_JS"], "/dash") == {"ready": True}
    page.evaluate("document.querySelector('#throughput').innerHTML = '<div class=err>read failed</div>'")
    assert page.evaluate(SMOKE["READY_JS"], "/dash") == {"error": "read failed"}
    context.close()


def test_empty_inbox_requires_loaded_data_and_rejects_a_visible_load_error(browser):
    context = browser.new_context()
    page = context.new_page()
    page.set_content("<main><div id=err hidden></div></main><script>const INBOX = {data: null};</script>")
    assert page.evaluate(SMOKE["READY_JS"], "/inbox") is False
    page.evaluate("INBOX.data = {cards: []}")
    assert page.evaluate(SMOKE["READY_JS"], "/inbox") == {"ready": True}
    page.evaluate("document.querySelector('#err').hidden = false; document.querySelector('#err').textContent = 'offline'")
    assert page.evaluate(SMOKE["READY_JS"], "/inbox") == {"error": "offline"}
    context.close()
