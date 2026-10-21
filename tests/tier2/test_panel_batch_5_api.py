"""Tier 2: panel batch 5 (2026-10-04) against the real review-server, a stub canvas and fixture files.

* a decision is a lasting state: from the POST until the bridge writes its outcome, the task is `deciding` on /api/now,
  /api/inbox, /api/projects and the task page, `/api/decide/result` says so, a second click is refused, and the outcome
  ends it;
* every room link the pages draw opens: each cid /api/now and /api/inbox hand out resolves to a task page with a 200, a
  reviewer's room to the task it reviews, a short prefix when it is unique, and what cannot be resolved is a coded 404;
* "press Save" is true: for each provider the page says Save will list, the request Save writes is accepted and
  `provider-discover` reaches the network step; for each provider it says is only switched off, Save's `apply` is
  the step that switches it on.
"""
import importlib.machinery
import importlib.util
import json
import os

import carried_registry_fixture as carried
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest
import yaml

from conftest import add_conversation, get_json

CID = "aaaaaaaa-1111-2222-3333-444444444444"
BUSY = "cccccccc-1111-2222-3333-444444444444"
REV = "f2f056fd-76d9-4ccb-8956-2a00f8e4a5b3"
TASK, OTHER = "demo-1-fix-the-thing", "demo-2-the-other-thing"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRY = os.path.join(ROOT, "docs", "providers-registry.json")


def _post(base_url, path, body, token):
    request = urllib.request.Request(base_url + path, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "X-Panel-Token": token})
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _state(tmp_path, rs):
    """Two open tasks of project `demo` (one has a finished room that may merge, one a running room) and a reviewer's room.
    The bridge's state, the mirror and the dispatcher's directory are scratch too: on 109 the real ones exist, and a page
    built from them would walk the live rooms."""
    rs.BRIDGE_STATE = str(tmp_path / "bridge-state.json")
    rs.MIRROR = str(tmp_path / "mirror")
    rs.AUTODISPATCH_STATE = str(tmp_path / "autodispatch")
    os.makedirs(rs.MIRROR, exist_ok=True)
    os.makedirs(rs.AUTODISPATCH_STATE, exist_ok=True)
    # /api/now asks the gateway (readiness, the lanes) and `systemctl --failed`: on 109 those are real calls, and a loaded host
    # turns them into the fixture's ten-second timeout. The answer under test is the rooms', not the gateway's.
    rs.dash_health = lambda: {"gateway": {"ok": True}, "canvas": {"ok": True}}
    rs.dash_queues = lambda: {}
    rs._rigcore_now.failed_units_here = lambda: []
    root = tmp_path / "projects" / "demo"
    (root / "docs" / "TASKS").mkdir(parents=True)
    for task in (TASK, OTHER):
        (root / "docs" / "TASKS" / (task + ".md")).write_text(
            "---\nseverity: minor\nabout: do it\n---\n\n# %s\n\n- [ ] one\n- [ ] two\n" % task, encoding="utf-8", newline="\n")
    now = time.time()
    snap = tmp_path / "run-snapshots"
    snap.mkdir(exist_ok=True)
    (snap / "cards").mkdir(exist_ok=True)
    add_conversation(CID, "finished", tags={"task": TASK, "project": "demo", "branch": "task/x", "mergeok": "true", "reviewok": "true",
                                            "mergewhy": "ok"}, created_at=_iso(now - 3 * 3600), updated_at=_iso(now - 600))
    add_conversation(BUSY, "running", tags={"task": OTHER, "project": "demo", "branch": "task/y"}, created_at=_iso(now - 3600),
                     updated_at=_iso(now - 20))
    add_conversation(REV, "stuck", tags={"reviewof": CID}, created_at=_iso(now - 9 * 3600), updated_at=_iso(now - 8 * 3600))
    for cid, task in ((CID, TASK), (BUSY, OTHER)):
        (snap / (cid + ".goal.json")).write_text(json.dumps({"task": task, "projects": ["demo"], "branch": "task/x"}), encoding="utf-8")
    (snap / (REV + ".goal.json")).write_text(json.dumps({"review_of": CID, "projects": ["demo"]}), encoding="utf-8")


# ------------------------------------------------------------------ the decision as a lasting state

def test_a_decision_is_deciding_everywhere_until_the_bridge_writes_the_outcome(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _state(tmp_path, rs)
    reviews = tmp_path / "reviews"
    _status, before = get_json(base_url, "/api/dash/task-page?cid=" + CID)
    assert before["state"] == "mergeable" and before["review"]["decide"]["merge"]["on"] is True and before["review"]["pending"] is None
    assert get_json(base_url, "/api/decide/result?cid=" + CID)[1] == {"ok": True, "result": None, "pending": None}

    status, sent = _post(base_url, "/api/decide", {"cid": CID, "action": "merge"}, token)
    assert status == 200 and sent["ok"] and sent["pending"], sent
    status, seen = get_json(base_url, "/api/decide/result?cid=" + CID)
    assert status == 200 and seen["result"] is None and seen["pending"]["id"] == sent["pending"]
    assert seen["pending"]["action"] == "merge" and seen["pending"]["slow"] is False, "the page reads it from here, not from its memory"
    refused = _post(base_url, "/api/decide", {"cid": CID, "action": "merge"}, token)[1]
    assert refused["ok"] is False and "already" in refused["error"] and refused["pending"] == sent["pending"], "a second click is not a second decision"

    rs._CACHE.clear()
    _s, page = get_json(base_url, "/api/dash/task-page?cid=" + CID)
    assert (page["state"], page["next_actor"], page["reason"]["code"]) == ("deciding", "rig", "deciding") and page["next"] is None
    assert page["reason"]["vars"]["action"] == "merge" and {d["off"] for d in page["review"]["decide"].values()} == {"deciding"}
    inbox = get_json(base_url, "/api/inbox")[1]
    assert inbox["cards"] == [] or all(c["task"] != TASK for c in inbox["cards"]), "it is not waiting for the owner any more"
    assert {(r["task"], r["state"]) for r in inbox["rig"]} >= {(TASK, "deciding")}
    projects = get_json(base_url, "/api/projects")[1]
    assert projects["open"].get("deciding") == 1 and any(t["id"] == TASK and t["state"] == "deciding" for p in projects["projects"] for t in p["tasks"])
    now = get_json(base_url, "/api/now")[1]
    assert any(r["task"] == TASK and r["state"] == "deciding" for r in now["rooms"]), now["rooms"]

    # the bridge finishes: outcome first, then the file goes (the order `take_reviews` keeps)
    (reviews / (CID + ".decision.result")).write_text(json.dumps({"cid": CID, "id": sent["pending"], "action": "merge", "state": "refused",
                                                                   "text": "Не злито: гілка не збирається."}), encoding="utf-8")
    os.remove(str(reviews / (CID + ".decision.json")))
    _s, done = get_json(base_url, "/api/decide/result?cid=" + CID)
    assert done["pending"] is None and done["result"]["state"] == "refused" and done["result"]["fresh"] is True
    rs._CACHE.clear()
    assert get_json(base_url, "/api/dash/task-page?cid=" + CID)[1]["state"] == "mergeable", "the decision row is back"


# ------------------------------------------------------------------ every room link opens

def _links(base_url):
    """Every room id the first pages hand to a link: Зараз (rooms, the stuck ones in the headline) and Потребує мене."""
    now, inbox = get_json(base_url, "/api/now")[1], get_json(base_url, "/api/inbox")[1]
    out = {r["cid"] for r in now["rooms"]} | {r["cid"] for r in now["weather"]["stuck_rooms"]}
    out |= {c["room"] for c in inbox["cards"] if c["room"]} | {r["room"] for r in inbox["rig"] if r["room"]}
    out |= {i["room"] for i in inbox["info"] if i.get("room")}
    return now, inbox, sorted(out)


def test_every_room_link_on_now_and_the_inbox_opens_a_task_page_with_a_200(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _state(tmp_path, rs)
    now, _inbox, links = _links(base_url)
    assert REV[:8] in links, "the stuck reviewer's room is linked from the headline: " + str(now["weather"])
    assert len(links) >= 3
    for link in links:
        status, page = get_json(base_url, "/api/dash/task-page?cid=" + link)
        assert status == 200, "%s: %s %s" % (link, status, page)
        assert page["task"] in (TASK, OTHER) and page["project"] == "demo", link


def test_a_reviewer_room_opens_the_task_it_reviews_marked_with_the_reviewer_it_came_from(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _state(tmp_path, rs)
    for asked in (REV, REV[:8], REV[:4]):
        status, page = get_json(base_url, "/api/dash/task-page?cid=" + asked)
        assert status == 200 and page["task"] == TASK and page["cid"] == CID and page["from_reviewer"] == REV[:8], (asked, page)
    assert get_json(base_url, "/api/dash/task-page?cid=" + CID)[1]["from_reviewer"] == ""
    # the task page opens the Review section for it and says where from
    with urllib.request.urlopen(base_url + "/task?cid=" + REV[:8], timeout=10) as answer:
        page = answer.read().decode("utf-8")
    assert "from_reviewer" in page and "k_err_" in page, "the page words a coded refusal itself"


def test_what_cannot_be_opened_is_a_coded_answer_the_page_words_never_a_raw_error(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _state(tmp_path, rs)
    status, body = get_json(base_url, "/api/dash/task-page?cid=dead0000")
    assert (status, body["code"]) == (404, "unknown") and body["room"] == "dead0000"
    status, body = get_json(base_url, "/api/dash/task-page?cid=not-a-room!")
    assert (status, body["code"]) == (400, "bad_ref")
    add_conversation("aaaaaaaa-9999-9999-9999-999999999999", "finished", tags={"task": "x", "project": "demo"})
    rs._CACHE.clear()
    status, body = get_json(base_url, "/api/dash/task-page?cid=aaaa")
    assert (status, body["code"]) == (404, "ambiguous"), "two rooms start so"
    assert get_json(base_url, "/api/dash/task-page?cid=aaaaaaaa-1")[0] == 200, "a longer prefix that is unique works"
    assert get_json(base_url, "/api/dash/task-page")[1]["code"] == "no_ref"


# ------------------------------------------------------------------ "press Save" is true

def _pd():
    path = os.path.join(ROOT, "core", "litellm", "provider-discover")
    loader = importlib.machinery.SourceFileLoader("t_provider_discover_save", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


def _serve_providers(rs, tmp_path, enabled):
    mirror = tmp_path / "mirror"
    mirror.mkdir(exist_ok=True)
    rs.MIRROR = str(mirror)
    ids = [p["id"] for p in json.load(open(REGISTRY, encoding="utf-8"))["providers"]]
    (mirror / "providers-state.json").write_text(json.dumps({"written": int(time.time()), "providers": {
        i: {"state": "waiting", "key_present": True, "in_catalogue": 0} for i in ids}}))
    (mirror / "providers.yaml").write_text(yaml.safe_dump({"enabled": ids if enabled else [], "free_providers": ids}))
    (mirror / "usage.json").write_text(json.dumps({"version": 2, "written": int(time.time()), "models": [], "totals": {}, "limits": {},
                                                    "hour": {"rows": []}, "day": {"rows": []}, "allowances": []}))
    rs.REGISTRY_FILE = carried.write(tmp_path / "registry.merged.json")
    rs.REQUEST_DIR = str(tmp_path / "requests")
    rs.rig_api = lambda *args, **kwargs: (0, {}, "stubbed")
    os.makedirs(rs.REQUEST_DIR, exist_ok=True)
    rs._CACHE.pop("dash_providers", None)
    return {row["id"]: row for row in rs.dash_providers()["rows"]}


def _saved(base_url, token, rs, provider):
    status, body = _post(base_url, "/api/dash/provider", {"provider": provider, "action_kind": "apply"}, token)
    assert status == 200 and body.get("ok"), (provider, status, body)
    written = [json.load(open(os.path.join(rs.REQUEST_DIR, n), encoding="utf-8")) for n in os.listdir(rs.REQUEST_DIR)
               if n.startswith(provider) or provider in n]
    assert any(r.get("provider") == provider and r.get("action") == "apply" for r in written) or body.get("request"), (provider, written, body)
    return body


def test_every_provider_the_page_says_save_will_list_is_one_the_gateways_discovery_really_lists(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    rows = _serve_providers(rs, tmp_path, enabled=True)
    pressing = sorted(i for i, r in rows.items() if r["reason"]["code"] == "press_save")
    assert "github_copilot" in pressing and len(pressing) >= 10, pressing
    assert all(rows[i]["needs_you"] and rows[i]["chip"] == "needs" and rows[i]["enabled"] and rows[i]["listable"] for i in pressing)
    pd = _pd()
    data = json.load(open(REGISTRY, encoding="utf-8"))
    known, classes = {p["id"]: p for p in data["providers"]}, data.get("classes") or {}
    stub = RuntimeError("stub: the network step was reached")

    def refuse(*args, **kwargs):
        raise stub

    pd.ask, pd.copilot_fetch = refuse, refuse
    structural = ("is not discoverable", "is not in the registry", "no api_base", "is not installed")
    for provider in pressing:
        _rows, error = pd.discover(known[provider], classes, False)
        assert not any(s in str(error) for s in structural), "Save would add nothing for %s: %s" % (provider, error)
        _saved(base_url, token, rs, provider)


def test_the_providers_the_page_says_are_only_switched_off_are_enabled_by_the_apply_save_writes(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    rows = _serve_providers(rs, tmp_path, enabled=False)
    off = sorted(i for i, r in rows.items() if r["reason"]["code"] == "disabled")
    assert off and not any(rows[i]["needs_you"] for i in off), "quiet: nothing is broken"
    source = open(os.path.join(ROOT, "core", "litellm", "provider-apply"), encoding="utf-8").read()
    assert 'add_to_list(text, "enabled", basket' in source, "provider-apply puts the provider into `enabled`: that is what Save does for these"
    for provider in off[:3]:
        _saved(base_url, token, rs, provider)
