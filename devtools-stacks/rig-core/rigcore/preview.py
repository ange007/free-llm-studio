"""`rigcore.preview` - built by `rig/rigcore-move` (design section 4.1,
docs/research/2026-09-29-rig-core-module-design.md). Extend this docstring by hand with what
the module actually is; the tool only ever appends code below it."""
import os
import re
import time
from datetime import datetime
import requests

from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.text as _text
from rigcore import demo_probe as _demo_probe
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import previewgc as _previewgc
from rigcore import records as _records
from rigcore import serverkit as _serverkit


NO_TREE = re.compile(r"matches 0 trees|no tree of ")            # sk-run's own words for a room whose tree is gone
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
SERVED_AS = re.compile(r"as the temporary stack (\S+)")           # sk-run's `PREVIEW:` line
EXISTS_AS = re.compile(r"stack '([^']+)' already exists")          # sk-run refusing a name it already made
PREVIEW_MERGE_OK_IF_SAME_HEAD = ("expired", "gone", "removed")
PREVIEW_MERGE_RETRY = ("failed", "refused", "lost")      # a permanent one: one rebuild per head; a transient one: backed off, see `preview_kind`
PREVIEW_RETRY_BACKOFF_S = (300, 900, 2700, 3600)          # after the 1st, 2nd, 3rd failure of the same head: 5, 15, 45 min, then hourly
TRANSIENT, PERMANENT = "transient", "permanent"
# sk-run's DENIED texts (devtools-stacks/app-host-scripts/sk-run*.sh) that no retry will change: the project, the name, the demo or the
# commit is wrong. Every other refusal (the host's memory, its heavy-run lock, ports, the preview cap, an answer that never came) is the
# moment's.
PERMANENT_REFUSAL = re.compile(
    r"(?i)declares no demo|unknown project|unknown app|bad app name|app name too long|bad worktree|bad characters|bad argument|"
    r"cannot name a preview|is a managed application|was not accepted|cannot be checked out|no directory|resolves outside|"
    r"kind (must be|compose)|matches \d+ trees|no tree (of|'|\")|room retired|not installed beside sk-run|metacharacters")
# A failed build's own lines that name the network or the docker daemon, not the code (a pull timing out, a registry's rate limit).
TRANSIENT_BUILD = re.compile(
    r"(?i)time[sd]? ?out|timeout|deadline exceeded|tls handshake|connection (reset|refused|aborted)|ECONNRESET|ETIMEDOUT|EAI_AGAIN|"
    r"ENOTFOUND|temporary failure|network is unreachable|unexpected EOF|toomanyrequests|rate limit|docker daemon|"
    r"no space left|\b50[234]\b|try again")
def preview_why(pv):
    """The one line that says why a preview is not up: sk-run's refusal or the failed build's first error lines."""
    pv = pv or {}
    text = str(pv.get("reason") or "") or " | ".join(str(e) for e in (pv.get("errors") or [])[:3])
    return " ".join(text.split())[:300]
def preview_kind(pv):
    """`transient` (retry with backoff) or `permanent` (once per head) for a preview in `refused`, `failed` or `lost`.
    The kind recorded with the result wins; an older record (no `kind`) is read from its reason or errors. A refusal with no
    recorded reason is transient: nothing says it will stay."""
    pv = pv or {}
    if pv.get("kind") in (TRANSIENT, PERMANENT):
        return pv["kind"]
    state, why = pv.get("state"), preview_why(pv)
    if state == "refused":
        return PERMANENT if PERMANENT_REFUSAL.search(why) else TRANSIENT
    if state == "failed":
        return TRANSIENT if TRANSIENT_BUILD.search(why) else PERMANENT
    return TRANSIENT
def preview_backoff_s(failures):
    """How long to wait after `failures` consecutive transient failures of one head."""
    return PREVIEW_RETRY_BACKOFF_S[max(0, min(int(failures or 1), len(PREVIEW_RETRY_BACKOFF_S)) - 1)]
def preview_note_failure(pv, result):
    """`result` (a refused/failed/lost state about to be saved over `pv`) with the fields the merge check reads: `why`, `kind`
    and, for a transient one, `tries` (consecutive failures of this head) and `retry_at`."""
    result = dict(result)
    result["why"] = preview_why(result)
    result["kind"] = result.get("kind") or preview_kind(result)
    if result["kind"] == TRANSIENT:
        same = pv.get("tries_head") == pv.get("head")
        result["tries"] = (int(pv.get("tries") or 0) if same else 0) + 1
        result["tries_head"] = pv.get("head")
        result["retry_at"] = time.time() + preview_backoff_s(result["tries"])
    return result
PREVIEW_RESULT_KEYS = ("why", "kind", "tries", "tries_head", "retry_at")
def _detail(state, pv):
    why = preview_why(pv)
    return "%s: %s" % (state, why[:160]) if why else state
def preview_merge_check(cid, project, row=None):
    """(passed?, detail) for one project's own demo preview, as an automerge condition.

    rig-bridge-2026-09-29 (operator addendum, item 3c): "preview <project>" used to pass only on a
    live `state == "up"` - every other state blocked, forever, with no way out. Measured live:
    pie-js-17's preview read `failed` and poster-gen's read `expired`, neither one wrong about the
    branch's code, and neither one going anywhere on its own.
      - "up" passes outright (unchanged).
      - "expired"/"gone"/"removed" of the exact same head that was confirmed `up` before is not a
        regression - the app host's own sweep took an idle container down for being idle, not because
        anything broke - so it passes too, rather than demanding a rebuild of code already proven to
        build (`pv["head"]` is set whenever a preview is requested/built, `card_build_preview`).
      - "failed"/"refused"/"lost" are rebuilt (`card_build_preview` - the same function the card's own
        "raise the preview" button calls) before they are trusted as a real block. Which way depends on
        `preview_kind`: a PERMANENT one (no demo, a bad name, a build that fails on the code) gets exactly one
        rebuild per head (`rebuild_tried_head`), so a branch that keeps failing is reported, not hammered
        every tick; a TRANSIENT one (the preview cap, a busy host, a timeout, an answer that never came) is
        raised again after 5, 15, 45 minutes and then hourly (`retry_at`, `tries`), however many passes
        that takes - live 2026-10-18 a refusal with no recorded reason spent the one retry and held an
        approved room for hours. The detail names the recorded reason (`why`), which is what the standing
        owner card (`automerge_track_failure`) then shows.
      - anything else (building, wanted, refused, lost) still blocks, honestly - only a proven-live
        or proven-unbroken preview clears this condition.
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    pv = _records.card_load(cid).get("preview") or {}
    state = pv.get("state")
    if state == "up":
        return True, "up"
    branch = row.get("branch")
    head_now = _git.branch_head(cid, project) if branch else None
    if state in PREVIEW_MERGE_OK_IF_SAME_HEAD and head_now and pv.get("head") == head_now:
        return True, _i18n.t("preview.same_head", state=state)
    if state in PREVIEW_MERGE_RETRY and head_now:
        transient = preview_kind(pv) == TRANSIENT
        if transient:
            wait = float(pv.get("retry_at") or 0) - time.time()
            if wait > 0:                      # backing off: nothing to do this pass, but the card says why it waits
                return False, _i18n.t("preview.waits", detail=_detail(state, pv), minutes=int(-(-wait // 60)), n=int(pv.get("tries") or 1))
        elif pv.get("rebuild_tried_head") == head_now:
            return False, _detail(state, pv)
        _common.log("preview:", "%s: %s refusal (%s), raising it again%s" % (
            str(cid)[:8], preview_kind(pv), preview_why(pv)[:120],
            " - try %d" % (int(pv.get("tries") or 0) + 1) if transient else ""))
        extra = {"rebuild_tried_head": head_now}
        if transient:       # a floor: if the build is not even attempted, the next try still waits
            extra["retry_at"] = time.time() + preview_backoff_s(int(pv.get("tries") or 0) + 1)
        _preview_set(cid, state, extra)
        if pv.get("stack"):                   # `card_build_preview` builds only a `wanted` one: without this the "rebuild" returned at once
            _preview_set(cid, "wanted", {"head": head_now})
        try:
            card_build_preview(cid)
        except Exception as e:                                    # noqa: BLE001
            return False, _i18n.t("preview.rebuild_failed", why=str(e)[:100])
        pv2 = _records.card_load(cid).get("preview") or {}
        if pv2.get("state") == "up":
            return True, _i18n.t("preview.up_after_rebuild")
        return False, _i18n.t("preview.rebuild_also", state=_detail(pv2.get("state") or _i18n.t("preview.not_built"), pv2))
    return False, _detail(state, pv) if state in PREVIEW_MERGE_RETRY else (state or _i18n.t("preview.not_built"))
IP_URL = re.compile(r"^http://\d+\.\d+\.\d+\.\d+:\d+")
def preview_plan(row, projects, head):
    """Which of the room's projects the card previews, and as which stack. None: nothing to preview."""
    tree_id = _records.room_tree_id(row)
    for project in (projects or []):
        demo = _git.project_demo(project, row)
        if not demo:
            continue
        plan = {"project": project, "demo": demo, "head": head or ""}
        if not tree_id:
            plan["state"] = "notree"
            return plan
        plan.update({"tree": tree_id, "stack": _git.preview_stack_name(project, tree_id), "state": "wanted"})
        return plan
    return None
def preview_expired(pv):
    """Whether the lifetime sk-run printed (`EXPIRES: 2026-09-23T21:44:46Z`) is over."""
    import calendar
    try:
        until = calendar.timegm(time.strptime(str((pv or {}).get("expires") or ""), "%Y-%m-%dT%H:%M:%SZ"))
    except Exception:                                            # noqa: BLE001
        return False
    return time.time() >= until
def preview_line(pv):
    """The card's preview line for the preview's current state. "" = the card says nothing about it."""
    pv = pv or {}
    state = pv.get("state")
    how = (_i18n.t("preview.how_compose") if pv.get("demo") == "compose"
           else _i18n.t("preview.how_legacy"))
    if state in ("wanted", "building"):
        return _i18n.t("preview.building", how=how)
    if state == "up":
        urls = pv.get("urls") or []
        shown = [u for u in urls if u.endswith(".local")] + [u for u in urls if IP_URL.match(u)]
        text = _i18n.t("preview.up", until=_text._hhmm(pv.get("expires")), urls=" · ".join(shown or urls))
        if pv.get("probe") and pv.get("probe") != "200":
            text += _i18n.t("preview.probe_answered", probe=pv.get("probe"))
        if pv.get("missing"):
            text = _common.NL.join([text] + ["  " + line for line in (pv.get("missing") or [])[:6]])
        return text
    if state == "failed":
        head = _i18n.t("preview.failed_probe") if pv.get("probe_failed") else _i18n.t("preview.failed", code=pv.get("code"))
        return _common.NL.join([head] + ["  " + line for line in (pv.get("errors") or [])[:6]])
    if state == "refused":
        return _i18n.t("preview.refused", reason=str(pv.get("reason") or "")[:400])
    if state == "lost":
        return _i18n.t("preview.lost", reason=str(pv.get("reason") or "")[:200])
    if state == "expired":
        return _i18n.t("preview.expired", until=_text._hhmm(pv.get("expires")), minutes=_config.CARD_PREVIEW_MINUTES)
    if state == "gone":
        return _i18n.t("preview.gone", until=_text._hhmm(pv.get("expires")))
    if state == "removed":
        return _i18n.t("preview.removed")
    if state == "notree":
        return _i18n.t("preview.no_tree")
    return ""
def card_refresh(cid):
    """Edit the card in place: its text with today's preview line, its keyboard while it is open."""
    store = _records.card_load(cid)
    card = store.get("card") or {}
    if not card.get("msg") or not card.get("chat"):
        return False
    line = preview_line(store.get("preview"))
    text = str(card.get("text") or "") + (_common.NL + _common.NL + line if line else "")
    params = dict(chat_id=card["chat"], message_id=int(card["msg"]), text=text[:4096],
                  link_preview_options={"is_disabled": True})
    if card.get("state") == "open" and card.get("kb"):
        params["reply_markup"] = card["kb"]
    got = _notify.transport().api("editMessageText", **params) or {}
    if not got.get("ok") and "not modified" not in str(got.get("description") or ""):
        _common.log("card:", "%s: not updated - %s" % (str(cid)[:8], str(got.get("description") or "")[:100]))
    return bool(got.get("ok"))
def preview_again(short, toast, chat_id, message_id):
    """The `pvup:` button: the expired preview of a still open card, built again."""
    cid, _row = _records.goal_row_by_short(short)
    if not cid:
        toast(_i18n.t("preview.toast_task_not_found"), True)
        return
    pv = _records.card_load(cid).get("preview") or {}
    if not pv.get("stack"):
        toast(_i18n.t("preview.toast_no_preview"), True)
        return
    if pv.get("state") in ("wanted", "building"):
        toast(_i18n.t("preview.toast_already_building"))
        return
    head = ""
    try:
        head = str(_git.branch_head(cid, pv.get("project")) or "")
    except Exception:                                            # noqa: BLE001
        head = ""

    def change(st):
        p = st.get("preview") or {}
        p.update({"state": "wanted", "head": head or p.get("head") or "", "forced": True})
        p.pop("keep", None)
        st["preview"] = p
    _records.card_update(cid, change)
    if message_id:
        _notify.transport().api("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    toast(_i18n.t("preview.toast_raising"))
    _CARD_TICK[0] = 0.0
BUILD_ERROR = re.compile(r"(?i)(error TS\d+|\berror\b|ERR!|failed to solve|cannot find|not found|"
                         r"did not complete)")
def build_error_lines(out, limit=6):
    """The first error lines of a failed demo build, without buildkit's `#12 3.45` prefixes."""
    picked = []
    text = _text.strip_ansi(out)
    for raw in text.splitlines():
        flat = re.sub(r"^#\d+\s+(\d+(\.\d+)?\s+)?", "", raw.strip()).strip()
        if not flat or flat.lower().startswith(("npm warn", "npm notice", "the demo did not build")):
            continue
        if not BUILD_ERROR.search(flat):
            continue
        if flat[:220] not in picked:
            picked.append(flat[:220])
        if len(picked) >= limit:
            break
    if not picked:
        tail = [line.strip() for line in text.splitlines() if line.strip()]
        picked = [line[:220] for line in tail[-4:]]
    return picked
def demo_missing_files(urls):
    """The lines that name each file a started demo's pages load and it answers 4xx/5xx for (`rigcore.demo_probe`), [] when all load or the
    probe could not read the demo: a probe that fails is logged and is no finding."""
    url = next((u for u in urls if IP_URL.match(u)), urls[0] if urls else "")
    if not url:
        return []
    try:
        found = _demo_probe.find_missing(url)
    except Exception as e:                                       # noqa: BLE001
        _common.log("preview:", "demo probe of %s failed (%s)" % (url, type(e).__name__))
        return []
    return [_i18n.t("preview.probe_missing", file=m["file"], status=m["status"], page=m["page"]) for m in found]


PROBE_BLOCKS_SETTING = "preview.probe_blocks"


def probe_blocks():
    """Whether a missing file the demo probe found makes the preview `failed` (the setting `preview.probe_blocks`, off by default): off, the preview
    stays `up` and the card names the files (`missing`)."""
    try:
        import rigcore.common.settings as _settings
        return bool(_settings.get(PROBE_BLOCKS_SETTING))
    except Exception:                                            # noqa: BLE001 - the default: report, not block
        return False


def preview_result(got):
    """sk-run `preview`'s answer as a state: up (URLs, EXPIRES), failed, refused or lost."""
    if not isinstance(got, dict):
        return {"state": "lost", "reason": _i18n.t("preview.no_result")}
    out = _text.strip_ansi(str(got.get("output") or ""))
    code = got.get("exit_code")
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    denied = [line for line in lines if line.startswith(("DENIED:", "REFUSED:"))]
    if denied:
        return {"state": "refused", "reason": " | ".join(denied[:3])[:400], "code": code}
    if got.get("error"):
        return {"state": "lost", "reason": str(got.get("error"))[:200], "code": code}
    urls = [line.split()[1] for line in lines if line.startswith("URL:") and len(line.split()) > 1]
    expires = next((line.split()[1] for line in lines
                    if line.startswith("EXPIRES:") and len(line.split()) > 1), "")
    # a-room-ends-with-a-card-the-owner-can-open-exit: sk-run's own "(exit N)" is the build's status;
    # its marker carried the clean-up's 0 until that was fixed.
    built = re.search(r"did not build or start \(exit (\d+)\)", out)
    if built:
        return {"state": "failed", "code": int(built.group(1)), "errors": build_error_lines(out)}
    if urls and code == 0:
        gone = demo_missing_files(urls)
        if gone and probe_blocks():   # built and started, but a page of it loads a file the build never served: not up
            return {"state": "failed", "code": code, "urls": urls, "errors": gone, "probe_failed": True}
        up = {"state": "up", "urls": urls, "expires": expires, "code": code}
        if gone:
            up["missing"] = gone      # reported on the card (`preview_line`), not a failure while `preview.probe_blocks` is off
        return up
    if code not in (None, 0) or any("did not build or start" in line for line in lines):
        return {"state": "failed", "code": code, "errors": build_error_lines(out)}
    return {"state": "lost", "reason": (" ".join(lines[-3:]) or _i18n.t("preview.no_output"))[:200], "code": code}
def _preview_set(cid, state, extra=None, drop=()):
    def change(st):
        p = st.get("preview") or {}
        for key in drop:
            p.pop(key, None)
        p["state"] = state
        p.update(extra or {})
        st["preview"] = p
    _records.card_update(cid, change)
def preview_finished(cid, store=None):
    """Why this room's preview is no longer wanted ("" while it is): the room is gone, merged, parked, superseded or
    answered, or finished for longer than PREVIEW_FINISHED_HOURS. One rule for the card tick, the cap and the host sweep."""
    store = store if store is not None else _records.card_load(cid)
    return _previewgc.finished_reason(_records.recall_goal(cid), store.get("card"), store.get("preview"),
                                      hours=_config.PREVIEW_FINISHED_HOURS)
def _running_previews():
    """Every card whose preview stands or is being built, as `rigcore.previewgc.cap_plan` reads them."""
    out = []
    try:
        names = os.listdir(_records.CARD_DIR)
    except OSError:
        return out
    for name in names:
        if name.startswith(".") or not name.endswith(".json"):
            continue
        cid = name[:-len(".json")]
        store = _records.card_load(cid)
        pv = store.get("preview") or {}
        standing = pv.get("state") in ("up", "building") or (pv.get("state") == "failed" and pv.get("urls"))     # a probe-failed demo is a running stack
        if not standing or not pv.get("stack"):
            continue
        out.append({"cid": cid, "stack": pv["stack"], "finished": bool(preview_finished(cid, store)),
                    "at": str(pv.get("built_at") or pv.get("at") or "")})
    return out
def _make_room(cid, pv):
    """Keep the number of standing previews under `PREVIEW_MAX`: the oldest finished room's preview goes first. True when
    the build is refused because every other preview belongs to a room still being worked - never an open card's."""
    running = _running_previews()
    by_stack = {r["stack"]: r["cid"] for r in running}
    evict, refuse = _previewgc.cap_plan(running, _config.PREVIEW_MAX, own=pv.get("stack"))
    for stack in evict:
        _common.log("preview:", "%s: limit %d - removing %s of a finished room" % (str(cid)[:8], _config.PREVIEW_MAX, stack))
        card_drop_preview(by_stack[stack])
    if refuse:
        refused = preview_note_failure(pv, {"state": "refused", "kind": TRANSIENT,
                                            "reason": _i18n.t("preview.cap_reached", n=_config.PREVIEW_MAX)})
        _common.log("preview:", "%s: refused (%s) - %s" % (str(cid)[:8], refused["kind"], refused["why"][:160]))
        _preview_set(cid, "refused", refused, drop=PREVIEW_RESULT_KEYS)
        card_refresh(cid)
        return True
    return False
def card_build_preview(cid):
    """Serve the room's tree with the project's demo, then put the answer on the card and under it."""
    pv = _records.card_load(cid).get("preview") or {}
    if pv.get("state") != "wanted" or not pv.get("stack"):
        return
    if _make_room(cid, pv):
        return
    _preview_set(cid, "building", {"started": time.time()})
    args = {"name": _records.project_leaf(pv.get("project")), "ref": pv.get("tree"), "minutes": _config.CARD_PREVIEW_MINUTES}
    _common.log("preview:", "%s: building %s (head %s)" % (str(cid)[:8], pv.get("stack"), str(pv.get("head"))[:8]))
    got = _serverkit.sk_call("serve_for", args, timeout=1000)
    if "already exists" in _text.strip_ansi(str((got or {}).get("output") or "")):
        # The previous card's preview of an older head: it goes, and this head is built instead.
        _serverkit.sk_call("remove_app", {"name": pv.get("stack")}, timeout=400)
        got = _serverkit.sk_call("serve_for", args, timeout=1000)
    result = preview_result(got)
    if result.get("state") == "refused" and NO_TREE.search(str(result.get("reason") or "")) and FULL_SHA.match(str(pv.get("head") or "")):
        # The room's tree is gone (ended, swept): the preview does not need it. The app host checks the branch head out into a
        # disposable tree for the build and removes it with the stack, so "the demo builds at this head" still holds.
        _common.log("preview:", "%s: no tree, building head %s from the branch" % (str(cid)[:8], pv["head"][:8]))
        got = _serverkit.sk_call("serve_for", dict(args, ref=pv["head"]), timeout=1000)
        said = _text.strip_ansi(str((got or {}).get("output") or ""))
        exists = EXISTS_AS.search(said)
        if exists:
            # The stack of this very head is already there (named from the head, so same name = same code): take it down and build
            # it once more rather than refuse - the record said `wanted`, and a refusal here once blocked an approved merge.
            _serverkit.sk_call("remove_app", {"name": exists.group(1)}, timeout=400)
            got = _serverkit.sk_call("serve_for", dict(args, ref=pv["head"]), timeout=1000)
            said = _text.strip_ansi(str((got or {}).get("output") or ""))
        result = preview_result(got)
        named = SERVED_AS.search(said)
        if named:
            _preview_set(cid, "building", {"stack": named.group(1)})      # the stack this build really is: `card_drop_preview` removes it by name
        result["from_head"] = True
    if result.get("state") == "up":
        probe = ""
        for url in result.get("urls") or []:
            if IP_URL.match(url):
                try:
                    probe = str(requests.get(url, timeout=15).status_code)
                except Exception as e:                           # noqa: BLE001
                    probe = _i18n.t("preview.probe_no_answer", error=type(e).__name__)
                break
        result["probe"] = probe
    result["built_at"] = datetime.utcnow().isoformat()
    if result.get("state") in PREVIEW_MERGE_RETRY:           # refused / failed / lost: say why, and whether it is worth another try
        result = preview_note_failure(pv, result)
    _preview_set(cid, result["state"], result,
                 drop=("urls", "expires", "errors", "reason", "code", "probe", "missing", "probe_failed", "forced") + PREVIEW_RESULT_KEYS)
    _common.log("preview:", "%s: %s %s%s" % (str(cid)[:8], result["state"],
                                 " ".join(result.get("urls") or result.get("errors") or [str(result.get("reason") or "")])[:160],
                                 " [%s%s]" % (result["kind"], ", next try in %d min" % ((result["retry_at"] - time.time()) // 60 + 1)
                                              if result.get("retry_at") else "") if result.get("kind") else ""))
    card_refresh(cid)
    fresh = _records.card_load(cid).get("preview") or {}
    _notify.card_note(cid, preview_line(fresh))
def card_drop_preview(cid):
    """Take the preview down: the card is answered, or the branch merged or gone."""
    pv = _records.card_load(cid).get("preview") or {}
    if not pv.get("stack"):
        return
    got = _serverkit.sk_call("remove_app", {"name": pv["stack"]}, timeout=400)
    if got is None and int(pv.get("remove_tries") or 0) < 5:
        _preview_set(cid, "up", {"remove_tries": int(pv.get("remove_tries") or 0) + 1})
        return
    said = " ".join(_text.strip_ansi(str((got or {}).get("output") or "")).split())
    _common.log("preview:", "%s: removed %s - %s" % (str(cid)[:8], pv["stack"], said[:120]))
    _preview_set(cid, "removed", {"removed_at": datetime.utcnow().isoformat()})
    card_refresh(cid)
def card_preview_expired(cid):
    """The app host has swept it. An open card says so and offers it again; a closed one just says so."""
    store = _records.card_load(cid)
    card = store.get("card") or {}
    still_open = card.get("state") == "open"
    _preview_set(cid, "expired" if still_open else "gone")
    card_refresh(cid)
    if still_open:
        _notify.card_note(cid, _i18n.t("preview.expired_note", minutes=_config.CARD_PREVIEW_MINUTES),
                  {"inline_keyboard": [[{"text": _i18n.t("preview.button_raise"),
                                         "callback_data": "pvup:" + str(cid)[:8]}]]})

# when the card drive last ran; a card change zeroes it so the next loop pass works at once
_CARD_TICK = [0.0]

__all__ = ['BUILD_ERROR', 'EXISTS_AS', 'IP_URL', 'PERMANENT_REFUSAL', 'PREVIEW_MERGE_OK_IF_SAME_HEAD', 'PREVIEW_MERGE_RETRY', 'PREVIEW_RESULT_KEYS', 'PREVIEW_RETRY_BACKOFF_S', 'TRANSIENT_BUILD', '_CARD_TICK', '_make_room', '_preview_set', '_running_previews', 'build_error_lines', 'demo_missing_files', 'card_build_preview', 'card_drop_preview', 'card_preview_expired', 'card_refresh', 'preview_again', 'preview_backoff_s', 'preview_expired', 'preview_finished', 'preview_kind', 'preview_line', 'preview_merge_check', 'preview_note_failure', 'preview_plan', 'preview_result', 'preview_why']
