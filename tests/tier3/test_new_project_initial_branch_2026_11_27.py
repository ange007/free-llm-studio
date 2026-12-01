"""Tier 3: the new-project dialog's optional initial branch of the LOCAL project (2026-11-27).

The panel door takes an optional `branch` for the local (`preview` / `create`) source only: the preview shows
the branch the repository would start on, the confirm digest is bound to the previewed branch, and an omitted
field keeps the default `main`. Clone, adopt and copy keep their old requests: none of them carries the local
initial branch - a clone's `branch`, when there is one, is the git box's own field.

The API is mocked in the browser (`page.route` on `/api/dash/new-project` and the page's reads): the form is
walked with real clicks and the request bodies are read exactly as sent, so the test holds against either
server shape. The server's own door is tested by its own tests; this one is about what the panel sends and when
it refuses to confirm.

What is asserted:
  * the field is offered for the local (empty) source only - hidden for git and storage;
  * an empty field sends NO `branch` at all (the server's default is `main`) and the preview shows `main`;
  * a named branch goes into the preview and the create, and the create confirms the digest of that preview;
  * editing or clearing the branch after a preview invalidates it: the plan disappears, the create button is
    gone and nothing is confirmed with the stale digest - the preview has to be asked again;
  * clone-preview/clone, adopt-preview/adopt and copy-preview/copy carry no `branch` of the local field,
    however it was filled;
  * with the new-project answers HELD in the browser (a request in flight, answered only when the test says so),
    editing the form while the request is in flight supersedes it: the late reply is not drawn (no create button
    re-enabled with the captured old fields) and a late `exists` refusal does not offer an adopt for a name the
    owner has already moved away from; a late confirm of a form that moved on acts on nothing (no close, no toast,
    no redraw).
"""
import json
import time

import pytest

from test_inbox_page import _context

PROJECTS = {"ok": True, "projects": [], "tasks": 0, "count": 0, "gaveup": 0, "order": [], "stale": False}
PROPOSED = {"ok": True, "projects": []}
SETTINGS = {"ok": True, "schema": [], "values": {}}
FILES = [{"path": "README.md", "bytes": 40}, {"path": ".gitignore", "bytes": 88}]      # a new project starts on the task store: no placeholder is tracked
EXISTING = {"shop-old"}     # a name the mock already has on disk: the local preview is refused `exists` and the form offers adopt

DIALOG = "dialog.ask[open]"


def _digest(branch):
    # The server binds the confirm to the previewed branch: omitted, empty and `main` are one plan, any other name another.
    return "dig-main" if (branch or "").strip() in ("", "main") else "dig-branch"


def _plan(name, branch):
    return {"ok": True,
            "plan": {"name": name, "path": "/projects/" + name, "branch": branch, "refused": "",
                     "files": FILES, "digest": _digest(branch)},
            "not_done": ["hooks", "suite", "stack", "automation"], "automation": "off"}


def _made(name, branch):
    return {"ok": True, "name": name, "path": "/projects/" + name, "branch": branch,
            "commit": "0123456789ab", "files": [f["path"] for f in FILES]}


def _json(route, status, body):
    route.fulfill(status=status, content_type="application/json", body=json.dumps(body))


def _route_api(page, calls, hold=None):
    """The page's reads and the new-project door, mocked: the test is about the request bodies as sent. With `hold`
    (a list) the new-project requests are NOT answered: each one arrives into the list as its route, and the test
    releases it when it wants (`_release`) - a held request is a request in flight, without a timer."""
    def with_body(body):
        return lambda route: _json(route, 200, body)
    page.route("**/api/projects", with_body(PROJECTS))
    page.route("**/api/dash/proposed", with_body(PROPOSED))
    page.route("**/api/dash/settings", with_body(SETTINGS))

    def new_project(route):
        data = json.loads(route.request.post_data or "{}")
        calls.append(data)
        if hold is not None:
            hold.append(route)
            return
        action = data.get("action")
        name = data.get("name") or ""
        branch = (data.get("branch") or "").strip()
        if action == "preview":
            if name in EXISTING:
                return _json(route, 409, {"ok": False, "code": "exists", "error": name + " is already there"})
            return _json(route, 200, _plan(name, branch or "main"))
        if action == "create":
            if data.get("confirm") != _digest(branch):
                return _json(route, 409, {"ok": False, "code": "stale", "error": "not the previewed plan"})
            return _json(route, 200, _made(name, branch or "main"))
        if action == "clone-preview":
            return _json(route, 200, {"ok": True, "plan": {"name": name, "path": "/projects/" + name, "url": data.get("url") or "",
                                                            "branch": (data.get("branch") or "").strip(), "mirror": "/example/mirrors/repo.git",
                                                           "digest": "dig-clone"}})
        if action == "clone":
            return _json(route, 200, {"ok": True, "name": name, "commit": "0123456789ab"})
        if action == "adopt-preview":
            return _json(route, 200, {"ok": True, "plan": {"name": name, "path": "/projects/" + name, "git": "init",
                                                           "branch": "main", "add": {}, "nothing": False, "digest": "dig-adopt"}})
        if action == "adopt":
            return _json(route, 200, {"ok": True, "name": name, "commit": "0123456789ab"})
        if action == "copy-preview":
            return _json(route, 200, {"ok": True, "plan": {"name": name, "path": "/projects/" + name,
                                                           "spec": (data.get("remote") or "") + ":" + (data.get("path") or ""),
                                                           "bytes": 1048576, "count": 3, "free": 1073741824, "digest": "dig-copy"}})
        if action == "copy":
            return _json(route, 200, {"ok": True, "name": name})
        return _json(route, 400, {"ok": False, "code": "bad_action", "error": "unknown"})

    page.route("**/api/dash/new-project", new_project)


def _in_flight(hold, n, page, timeout=5.0):
    """Wait until at least `n` new-project requests have arrived (and, held, are still unanswered)."""
    start = time.monotonic()
    while len(hold) < n:
        if time.monotonic() - start > timeout:
            raise AssertionError("only %d of %d held requests arrived" % (len(hold), n))
        page.wait_for_timeout(100)


def _release(page, route, status, body):
    """Answer a held (in-flight) request, and give the page a moment to act on the late answer before the test reads the form."""
    route.fulfill(status=status, content_type="application/json", body=json.dumps(body))
    page.wait_for_timeout(300)


def _open(page, base_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + "/projects", wait_until="domcontentloaded", timeout=20000)
    page.wait_for_selector("#empty", state="visible", timeout=10000)
    return errors


def _dialog(page):
    page.click("#newp")
    page.wait_for_selector(DIALOG + " #tc-np-name", timeout=5000)
    return page.locator(DIALOG)


def _act(dialog, label):
    dialog.locator("[data-acts] button", has_text=label).click()


def _calls(calls, action):
    return [c for c in calls if c.get("action") == action]


@pytest.fixture
def world(review_server_live, monkeypatch):
    base_url, _token, rs, tmp_path = review_server_live
    rs._CACHE.clear()
    yield base_url
    rs._CACHE.clear()


def test_the_initial_branch_field_is_offered_only_for_the_local_source(browser, world):
    base_url = world
    calls = []
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _route_api(page, calls)
    errors = _open(page, base_url)
    dialog = _dialog(page)
    assert dialog.locator("label[for=tc-np-initbranch]").inner_text() == "Initial branch (empty: main)"
    assert dialog.locator("#tc-np-initbranch").is_visible(), "the local (default) source offers the initial branch"
    assert not dialog.locator("[data-git]").is_visible() and not dialog.locator("[data-storage]").is_visible()
    page.select_option("#tc-np-source", "git")
    assert not dialog.locator("#tc-np-initbranch").is_visible(), "the git source shows the clone's own branch field instead"
    assert dialog.locator("#tc-np-branch").is_visible()
    page.select_option("#tc-np-source", "storage")
    assert not dialog.locator("#tc-np-initbranch").is_visible()
    assert dialog.locator("[data-storage]").is_visible()
    assert not calls, "opening the form asks nothing of the door"
    assert not errors, errors
    context.close()


def test_an_empty_branch_is_not_sent_and_the_plan_stays_on_main(browser, world):
    base_url = world
    calls = []
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _route_api(page, calls)
    errors = _open(page, base_url)
    dialog = _dialog(page)
    dialog.locator("#tc-np-name").fill("shop-api")
    _act(dialog, "preview")
    page.locator(DIALOG + " [data-plan] ul.plan").wait_for(timeout=10000)
    preview = _calls(calls, "preview")[-1]
    assert preview["name"] == "shop-api" and "branch" not in preview, "an empty field sends the old shape: no branch key at all"
    assert "branch main" in dialog.locator("[data-plan]").inner_text()
    _act(dialog, "create")
    page.wait_for_selector("dialog.ask", state="detached", timeout=10000)
    created = _calls(calls, "create")[-1]
    assert "branch" not in created and created["confirm"] == "dig-main"
    assert not errors, errors
    context.close()


def test_a_named_branch_goes_into_the_preview_and_the_create(browser, world):
    base_url = world
    calls = []
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _route_api(page, calls)
    errors = _open(page, base_url)
    dialog = _dialog(page)
    dialog.locator("#tc-np-name").fill("shop-api")
    dialog.locator("#tc-np-initbranch").fill("release/2026")
    _act(dialog, "preview")
    page.locator(DIALOG + " [data-plan] ul.plan").wait_for(timeout=10000)
    preview = _calls(calls, "preview")[-1]
    assert preview["branch"] == "release/2026"
    assert "branch release/2026" in dialog.locator("[data-plan]").inner_text()
    _act(dialog, "create")
    page.wait_for_selector("dialog.ask", state="detached", timeout=10000)
    created = _calls(calls, "create")[-1]
    assert created["branch"] == "release/2026" and created["confirm"] == "dig-branch", "the create is bound to the previewed branch"
    assert not errors, errors
    context.close()


def test_editing_the_branch_invalidates_the_preview_and_a_stale_create_is_not_possible(browser, world):
    base_url = world
    calls = []
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _route_api(page, calls)
    errors = _open(page, base_url)
    dialog = _dialog(page)
    dialog.locator("#tc-np-name").fill("shop-api")
    _act(dialog, "preview")
    page.locator(DIALOG + " [data-plan] ul.plan").wait_for(timeout=10000)
    assert dialog.locator("[data-acts] button", has_text="create").count() == 1
    dialog.locator("#tc-np-initbranch").fill("dev-1")
    assert dialog.locator("[data-acts] button", has_text="create").count() == 0, "the branch is in the digest: the plan is gone"
    assert dialog.locator("[data-plan]").inner_html() == ""
    _act(dialog, "preview")
    page.locator(DIALOG + " [data-plan] ul.plan").wait_for(timeout=10000)
    assert _calls(calls, "preview")[-1]["branch"] == "dev-1"
    _act(dialog, "create")
    page.wait_for_selector("dialog.ask", state="detached", timeout=10000)
    created = _calls(calls, "create")[-1]
    assert created["branch"] == "dev-1" and created["confirm"] == "dig-branch"
    # And the other way: clearing a named branch after a preview invalidates it too, and nothing was confirmed with the stale one.
    dialog = _dialog(page)
    dialog.locator("#tc-np-name").fill("shop-api")
    dialog.locator("#tc-np-initbranch").fill("dev-1")
    _act(dialog, "preview")
    page.locator(DIALOG + " [data-plan] ul.plan").wait_for(timeout=10000)
    assert dialog.locator("[data-acts] button", has_text="create").count() == 1
    dialog.locator("#tc-np-initbranch").fill("")
    assert dialog.locator("[data-acts] button", has_text="create").count() == 0
    assert dialog.locator("[data-plan]").inner_html() == ""
    assert not _calls(calls, "create") or _calls(calls, "create")[-1]["confirm"] == "dig-branch", "no create went out with the stale digest"
    assert not errors, errors
    context.close()


def test_clone_adopt_and_copy_requests_carry_no_local_branch(browser, world):
    base_url = world
    calls = []
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _route_api(page, calls)
    errors = _open(page, base_url)
    dialog = _dialog(page)
    # The local field is filled - every other source must still go out without it.
    dialog.locator("#tc-np-initbranch").fill("dev-1")
    # git: the clone's own branch field is empty, so no branch at all leaves the form.
    page.select_option("#tc-np-source", "git")
    dialog.locator("#tc-np-url").fill("https://example.com/repo.git")
    _act(dialog, "preview")
    page.locator(DIALOG + " [data-plan] ul.plan").wait_for(timeout=10000)
    cloned_preview = _calls(calls, "clone-preview")[-1]
    assert cloned_preview["url"] == "https://example.com/repo.git" and not cloned_preview.get("branch"), \
        "the local branch must not ride along on a clone"
    _act(dialog, "clone")
    page.wait_for_selector("dialog.ask", state="detached", timeout=10000)
    assert not _calls(calls, "clone")[-1].get("branch")
    # adopt: an existing name takes the folder in; the local branch is no part of that.
    dialog = _dialog(page)
    dialog.locator("#tc-np-initbranch").fill("dev-1")
    dialog.locator("#tc-np-name").fill("shop-old")
    _act(dialog, "preview")
    page.locator(DIALOG + " [data-acts] button", has_text="take in").wait_for(timeout=10000)
    adopt_preview = _calls(calls, "adopt-preview")[-1]
    assert adopt_preview["name"] == "shop-old" and "branch" not in adopt_preview
    _act(dialog, "take in")
    page.wait_for_selector("dialog.ask", state="detached", timeout=10000)
    assert "branch" not in _calls(calls, "adopt")[-1]
    # storage: a copy is a copy - no branch of any kind in its requests.
    dialog = _dialog(page)
    dialog.locator("#tc-np-initbranch").fill("dev-1")
    page.select_option("#tc-np-source", "storage")
    dialog.locator("#tc-np-remote").fill("gdrive")
    dialog.locator("#tc-np-path").fill("work/shop-api")
    _act(dialog, "preview")
    page.locator(DIALOG + " [data-plan] ul.plan").wait_for(timeout=10000)
    assert "branch" not in _calls(calls, "copy-preview")[-1]
    _act(dialog, "copy")
    page.wait_for_selector("dialog.ask", state="detached", timeout=10000)
    assert "branch" not in _calls(calls, "copy")[-1]
    assert not errors, errors
    context.close()


def test_a_stale_reply_to_a_superseded_preview_is_discarded_and_adopt_not_triggered(browser, world):
    """The coordinator's race: an edit while the preview is in flight supersedes the request, and the late answer
    must not be drawn - neither re-enabling create with the captured old fields, nor offering an adopt for a name
    the owner has already moved away from. The answers are held and released only after the edit."""
    base_url = world
    calls = []
    hold = []
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _route_api(page, calls, hold=hold)
    errors = _open(page, base_url)
    dialog = _dialog(page)
    # A name the mock already has on disk: if the late `exists` refusal were honoured after the name moved on,
    # the form would spuriously offer to adopt.
    dialog.locator("#tc-np-name").fill("shop-old")
    _act(dialog, "preview")
    _in_flight(hold, 1, page)
    dialog.locator("#tc-np-name").fill("shop-api")
    _release(page, hold[0], 409, {"ok": False, "code": "exists", "error": "shop-old is already there"})
    assert not _calls(calls, "adopt-preview"), "the late exists-refusal is for the old name: no adopt is offered"
    assert dialog.locator("[data-acts] button", has_text="take in").count() == 0
    assert dialog.locator("[data-plan]").inner_html() == ""
    # The other direction: a late plan for a superseded branch must not be drawn either.
    dialog.locator("#tc-np-initbranch").fill("dev-1")
    _act(dialog, "preview")
    _in_flight(hold, 2, page)
    dialog.locator("#tc-np-initbranch").fill("")
    _release(page, hold[1], 200, _plan("shop-api", "dev-1"))
    assert dialog.locator("[data-acts] button", has_text="create").count() == 0, "the stale plan must not be re-enabled"
    assert dialog.locator("[data-plan]").inner_html() == ""
    # The form is simply where the owner left it: a fresh preview and a create still work.
    _act(dialog, "preview")
    _in_flight(hold, 3, page)
    _release(page, hold[2], 200, _plan("shop-api", "main"))
    page.locator(DIALOG + " [data-plan] ul.plan").wait_for(timeout=10000)
    preview = _calls(calls, "preview")[-1]
    assert "branch" not in preview
    _act(dialog, "create")
    _in_flight(hold, 4, page)
    _release(page, hold[3], 200, _made("shop-api", "main"))
    page.wait_for_selector("dialog.ask", state="detached", timeout=10000)
    created = _calls(calls, "create")[-1]
    assert "branch" not in created and created["confirm"] == "dig-main"
    assert not errors, errors
    context.close()


def test_a_late_create_reply_does_not_act_on_a_form_that_moved_on(browser, world):
    """While the confirm is in flight the owner edits the branch: the form resets, and the late answer must act
    on nothing - no close, no toast, no redraw of a plan the form no longer shows."""
    base_url = world
    calls = []
    hold = []
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _route_api(page, calls, hold=hold)
    errors = _open(page, base_url)
    dialog = _dialog(page)
    dialog.locator("#tc-np-name").fill("shop-api")
    _act(dialog, "preview")
    _in_flight(hold, 1, page)
    _release(page, hold[0], 200, _plan("shop-api", "main"))
    page.locator(DIALOG + " [data-plan] ul.plan").wait_for(timeout=10000)
    _act(dialog, "create")
    _in_flight(hold, 2, page)
    assert _calls(calls, "create")[-1]["confirm"] == "dig-main"
    dialog.locator("#tc-np-initbranch").fill("dev-1")      # the form moves on while the confirm is in flight
    _release(page, hold[1], 200, _made("shop-api", "main"))
    assert page.locator(DIALOG).count() == 1, "the owner's own edit resets the form; the late reply must not close it"
    assert dialog.locator("[data-acts] button", has_text="create").count() == 0
    assert dialog.locator("[data-plan]").inner_html() == ""
    assert page.locator("#toast.show").count() == 0, "no late toast for a confirm the form moved on from"
    assert not errors, errors
    context.close()
