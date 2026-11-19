"""`rigcore.assessment` - the dispatcher's client for the gateway's Task Assessment door.

The door (`task-assessment-http` on the gateway, reached ONLY through the rig-api's `POST
/task-assessment`) gives a model-free reading of one task: complexity, risk, scope, the stages it
would plan, the strategy it would take. It is a `heuristic` read - it never calls a model (I4) - so
asking it costs the dispatcher nothing of the tick's one planning call, and it answers within the
door's own 5 s deadline.

What this module is and is not:

* It is a CLIENT and a BRIEF BUILDER. The brief is the task's evidence (its front-matter keys and its
  body, the rig's `## Outcome` section stripped), capped at the door's task bound - never the raw
  file, which the dispatcher reads up to 200 000 chars.
* It caches ONE assessment per task version (the task's brief signature), not per tick: an unchanged
  task is not re-asked, and a task that changed is.
* It degrades toward the old behaviour, never toward a failure: no route, a busy budget, a door that
  does not answer, or a schema it does not recognise all give `None` and the task goes on exactly as
  the assessment did not exist (I10). A door that refuses or is silent is backed off for
  `AUTODISPATCH_ASSESS_RETRY_H` (the `SPLIT_RETRY_H` pattern) and is never retried inside the same tick.
* It is EVIDENCE, not a decision. It never writes a `lane:`, and it never changes the route: its
  reading is laid on the scout's model step as context, and the route still passes through
  `scout.route()` / `triage()` unchanged (I3).

The rig-api route and the door's bearer live on the gateway; this host only sends the brief and reads
the document. The rig-api's own token is the one this host sends (the route's), read from the same
files the spend readers use - one rig-api, one token, one LAN-only surface.
"""
import json
import os
import time
import urllib.error
import urllib.request

import rigcore.common.config as _config
import rigcore.common.hooks as _hooks
import rigcore.common.taskfile as _taskfile
import rigcore.common.spendroute as _spendroute

# The door's own bound on the task text it reads (its INTEGRATION_MAX_TASK_CHARS).
MAX_TASK_CHARS = 8000
# The whole JSON request (task + mode) must fit the route's bound; the brief is capped so it does.
MAX_REQUEST_BYTES = 16 * 1024
# Headroom under that bound for the request's own JSON (keys, quotes, escapes of the brief itself).
REQUEST_MARGIN_BYTES = 512
# The cache in `state.json` (rewritten every tick) is bounded in bytes as well as in entries.
MAX_CACHE_BYTES = 64 * 1024

# Where this host reads the rig-api route from: the SAME rig-api the spend readers use, so the same
# files name it - the spend route's URL (same host:port, the assessment path) unless a rig split them.
ASSESS_URL_FILE = "/etc/free-llm/assessment.url"
ASSESS_TOKEN_FILE = "/etc/free-llm/assessment.token"
ROUTE_PATH = "/task-assessment"


def _read_file(path):
    if not path:
        return ""
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def _read_private_token(path):
    """A token another user can read is not used (it would let that user read the door): refuse on 0o077."""
    if not path:
        return ""
    try:
        info = os.stat(path)
    except OSError:
        return ""
    if info.st_mode & 0o077:
        return ""
    return _read_file(path)


def _derive_url():
    """The rig-api's /task-assessment: its own setting/files if a rig split them, else the spend route's
    URL (same host:port, the assessment path). "" when nothing names the rig-api."""
    url = _config.rig_setting("AUTODISPATCH_ASSESS_URL", "")
    if url:
        return url
    url = _read_file(_config.rig_setting("AUTODISPATCH_ASSESS_URL_FILE", "") or ASSESS_URL_FILE)
    if url:
        return url
    spend = _read_file(_spendroute.SPEND_URL_FILE)
    if spend:
        return spend.rsplit("/", 1)[0] + ROUTE_PATH
    return ""


def route_config():
    """`(url, token)` of the assessment route, or `(None, None)`: the URL from its own setting/files (the
    spend route's, same rig-api) and the token from a root-only file (the assessment route's, falling back
    to the spend route's - one rig-api, one token). A token another user can read is not used."""
    url = _derive_url()
    if not url:
        return None, None
    token = (_read_private_token(_config.rig_setting("AUTODISPATCH_ASSESS_TOKEN_FILE", "") or ASSESS_TOKEN_FILE)
             or _read_private_token(_spendroute.SPEND_TOKEN_FILE))
    if not token:
        return None, None
    return url, token


def enabled():
    """Whether the assessment is on at all: `off` is the default (I10), flipped only after acceptance."""
    return _hooks.assessment_knob("ASSESS_MODE", "off") != "off"


def build_brief(text):
    """The brief the door reads: the task's evidence keys (title, files, check, check_expect, acceptance,
    assumptions, steps, ...) then its body (the rig's `## Outcome` section stripped, the dispatcher never
    sends a room's own outcome back to the door). Capped at the door's task bound."""
    text = str(text or "")
    meta, body = _taskfile.parse(text)
    keep = []
    for key in _taskfile.BRIEF_KEYS:
        value = meta.get(key)
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            value = "; ".join(str(item) for item in value)
        keep.append("%s: %s" % (key, " ".join(str(value).split())))
    brief = "\n".join(keep)
    rest = " ".join(_taskfile.strip_outcome_section(body).split())
    if rest:
        brief = (brief + "\n\n" + rest) if brief else rest
    brief = brief[:MAX_TASK_CHARS]
    # Capped by what is SENT too, not only by characters: a brief of non-ASCII text is several bytes per
    # character on the wire, and a request over the route's byte bound is refused - and the task backed off
    # for good. The largest prefix whose request fits MAX_REQUEST_BYTES less a margin is kept.
    limit = MAX_REQUEST_BYTES - REQUEST_MARGIN_BYTES
    if len(_request_body(brief)) > limit:
        low, high = 0, len(brief)
        while low < high:
            middle = (low + high + 1) // 2
            if len(_request_body(brief[:middle])) <= limit:
                low = middle
            else:
                high = middle - 1
        brief = brief[:low]
    return brief


def context_numbers(text, root="", base="", budget_s=None):
    """The request's `context`: NUMBERS only, measured by the studio (never a file name or any content): `affected_files`
    (the files the task's `files:` names; else the areas of its size signals) and `changed_lines` (the size signals'
    estimate of the diff, when the task states clauses or steps to estimate from), and, when the checkout `root` is given, `project`: the facts
    of `common.projectfacts` (counts, ids, one flag; read within `budget_s` seconds when given). A number that is not known is
    left out - the door reads an absent one as unknown. {} when nothing is known or the sizing cannot be read."""
    try:
        import rigcore.common.checkplan as _plan
        import rigcore.split as _split
        files = {str(item).strip() for item in _plan.file_list(_plan.field(text, "files")) if str(item).strip()}
        signals = _split.size_signals(text, sorted(files))
        out = {}
        affected = len(files) or int(signals.get("areas") or 0)
        if affected > 0:
            out["affected_files"] = min(affected, 100000)
        if int(signals.get("clauses") or 0) > 0 and int(signals.get("est_diff") or 0) > 0:
            out["changed_lines"] = min(int(signals["est_diff"]), 1000000)
        if root:
            # the shared taxonomy's `context.project` facts (counts and ids only, `common.projectfacts`): the door ignores them in heuristic mode.
            # Read on their own: a facts failure leaves `affected_files` and `changed_lines` as they are
            try:
                import rigcore.common.projectfacts as _facts
                project = _facts.project_facts(root, base, files_affected=affected if affected > 0 else None, budget_s=budget_s)
                if project:
                    out["project"] = project
            except Exception:                                    # noqa: BLE001
                pass
        return out
    except Exception:                                        # I10: no sizing is no context, never a failed assessment
        return {}


def _request_body(brief, context=None):
    """The request as it goes on the wire: the brief, the `heuristic` mode and, when there are numbers, the `context`,
    UTF-8 (not backslash-u escaped, which would make every Cyrillic letter six bytes)."""
    request = {"task": brief, "mode": "heuristic"}
    if context:
        request["context"] = dict(context)
    return json.dumps(request, ensure_ascii=False).encode("utf-8", "replace")


def _call_door(url, token, brief, timeout, context=None):
    """`(document, why)`: the door's heuristic document, or `(None, a short reason)`. The request is the
    bounded brief in `heuristic` mode (never a model call); the rig-api token rides it, the door's bearer
    does not leave the gateway. The door's stable codes pass through in `why`."""
    body = _request_body(brief, context)
    if len(body) > MAX_REQUEST_BYTES:
        return None, "the brief is over the route's byte bound"
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"X-Rig-Api-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            raw = answer.read()
            status = getattr(answer, "status", None) or answer.getcode()
    except urllib.error.HTTPError as error:
        raw = error.read()
        status = error.code
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return None, "the door did not answer (%s)" % error.__class__.__name__
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, "the door did not answer in JSON"
    if status != 200 or not isinstance(doc, dict):
        code = ""
        if isinstance(doc, dict):
            err = doc.get("error")
            code = str((err or {}).get("code") or "") if isinstance(err, dict) else str(err or "")
        return None, "the door answered %s%s" % (status, (" " + code) if code else "")
    if not _usable(doc):
        return None, "the door answered 200 with a document this client does not recognise"
    return doc, ""


def _usable(doc):
    """Only a document this client can read is a result (and is cached): `schema_version`, a dict `analysis` and a
    dict `recommendation` with a list of `stages`. A 200 that is an error body, an empty object or another shape
    is the door being unavailable, not an assessment - it backs off like a refusal."""
    if not isinstance(doc, dict) or doc.get("schema_version") is None:
        return False
    recommendation = doc.get("recommendation")
    return isinstance(doc.get("analysis"), dict) and isinstance(recommendation, dict) \
        and isinstance(recommendation.get("stages"), list)


def _slim_document(doc):
    """What the scout reads of the door's document, bounded: `schema_version`, the `complexity`/`risk`/`scope`
    of the analysis, the recommendation's `strategy` and its stages (ids only, at most 64). The rest of the
    door's document (up to 128 KiB) is not kept: this is what `state.json` carries, rewritten every tick."""
    analysis = doc.get("analysis") or {}
    recommendation = doc.get("recommendation") or {}
    slim_analysis = {key: str(analysis[key])[:80] for key in ("complexity", "risk", "scope") if analysis.get(key)}
    stages = []
    for stage in (recommendation.get("stages") or [])[:64]:
        stages.append({"id": str(stage.get("id"))[:40]} if isinstance(stage, dict) and stage.get("id") is not None else {})
    slim_recommendation = {"stages": stages}
    if recommendation.get("strategy"):
        slim_recommendation["strategy"] = str(recommendation["strategy"])[:80]
    out = {"schema_version": doc.get("schema_version"), "analysis": slim_analysis, "recommendation": slim_recommendation}
    asks = []
    questions = doc.get("missing_information")
    for item in (questions if isinstance(questions, list) else [])[:3]:
        if isinstance(item, dict) and str(item.get("question") or "").strip():
            asks.append({"question": " ".join(str(item["question"]).split())[:160], "blocking": item.get("blocking") is True})
    if asks:
        out["missing_information"] = asks
    return out


def _cache_key(project, task, sig):
    """One cache entry per project + task + brief version (the old key, the task name alone, let two projects'
    same-named tasks overwrite each other every tick)."""
    return "v2:%s/%s@%s" % (project or "", task, sig)


def _trim(state, keep=None, max_bytes=None):
    """Bounded retention for the cache (I6, the `dispatched[-60:]` pattern): at most `keep` entries and at most
    `max_bytes` of JSON; the oldest by their own `at` go first. The in-memory state is rewritten whole each
    pass, so the dropped ones do not reach the file. Entries of the old key shape (no `v2:`) are dropped."""
    assess = state.get("assess") or {}
    if keep is None:
        keep = _hooks.assessment_knob("ASSESS_KEEP", 200)
    if max_bytes is None:
        max_bytes = MAX_CACHE_BYTES
    for name in [name for name in assess if not str(name).startswith("v2:")]:
        assess.pop(name, None)
    oldest = sorted(assess.items(), key=lambda item: float((item[1] or {}).get("at") or 0))
    drop = max(0, len(assess) - keep)
    for name, _entry in oldest[:drop]:
        assess.pop(name, None)
    oldest = oldest[drop:]
    size = len(json.dumps(assess, ensure_ascii=False))
    while oldest and size > max_bytes:
        name, _entry = oldest.pop(0)
        assess.pop(name, None)
        size = len(json.dumps(assess, ensure_ascii=False))


def assess_task(task, text, state, timeout, project="", root="", base=""):
    """The door's heuristic reading of one task, or `None`. Returns `(document, why)`: the document when
    it is fresh or cached, else `None` with a short reason for the caller to say. Never raises, never makes
    a model call, never writes a lane. Cached per project + task + brief signature (the slim document the
    scout reads, bounded in count and bytes): an unchanged task is not re-asked; a task that changed is. A
    refusal or a silence backs off for `ASSESS_RETRY_H` and is not retried this tick."""
    if not enabled():
        return None, "disabled"
    sig = _taskfile.brief_sig(text)
    if not sig:
        return None, "no brief"
    brief = build_brief(text)
    if not brief:
        return None, "no brief"
    assess = state.setdefault("assess", {})
    key = _cache_key(project, task, sig)
    entry = assess.get(key)
    if isinstance(entry, dict) and entry.get("brief_sig") == sig:
        if entry.get("result"):
            return entry["result"], "cached"
        if float(entry.get("unavailable_until") or 0) > time.time():
            return None, "the door is out for its backoff"
    url, token = route_config()
    if not url or not token:
        return None, "no route to the door (no url or token for the rig-api)"
    document, why = _call_door(url, token, brief, timeout, context_numbers(text, root, base, timeout))
    # an older version of this task's brief is not kept beside the new one
    prefix = key.rsplit("@", 1)[0] + "@"
    for name in [name for name in assess if name.startswith(prefix)]:
        assess.pop(name, None)
    if document is None:
        # A refusal or a silence: back off (the SPLIT_RETRY_H pattern), record the why, no result - the
        # next tick re-asks. Never retried inside this tick (the door queues nothing).
        assess[key] = {"brief_sig": sig, "at": time.time(),
                       "unavailable_until": time.time() + _hooks.assessment_knob("ASSESS_RETRY_H", 1.0) * 3600,
                       "why": why[:160]}
        _trim(state)
        return None, why
    document = _slim_document(document)
    asked = _first_question(document)
    if asked:
        # once per task version: only a fresh answer gets here (a cached one returns above). EVIDENCE only - it parks and blocks nothing (I3).
        _hooks.assessment_say("  %s: the assessment asks%s: %s" % (task, " (blocking)" if asked["blocking"] else "", asked["question"]))
    assess[key] = {"brief_sig": sig, "at": time.time(), "result": document}
    _trim(state)
    return document, ""


def _first_question(doc):
    """The assessment's first blocking question, else its first question, as `{"question", "blocking"}`; None when it asks none."""
    questions = (doc or {}).get("missing_information")
    asks = [item for item in (questions if isinstance(questions, list) else []) if isinstance(item, dict) and item.get("question")]
    blocking = [item for item in asks if item.get("blocking") is True]
    return (blocking or asks or [None])[0]


def brief_read(doc):
    """One short line of what the door read, for the dispatcher's log: `complexity=.. risk=.. stages=N`."""
    analysis = (doc or {}).get("analysis") or {}
    parts = []
    for key in ("complexity", "risk", "scope"):
        if analysis.get(key):
            parts.append("%s=%s" % (key, analysis[key]))
    stages = ((doc or {}).get("recommendation") or {}).get("stages")
    if stages:
        parts.append("stages=%d" % len(stages))
    return ", ".join(parts) or "no reading"


def note_for(doc):
    """The evidence laid on the scout's model step: the door's complexity/risk/stages as context for the
    model's own reading. It is EVIDENCE, never a decision - the route still passes through
    `scout.route()` unchanged, and it names no lane. "" for a document with nothing to say."""
    if not isinstance(doc, dict):
        return ""
    analysis = doc.get("analysis") or {}
    rec = doc.get("recommendation") or {}
    parts = []
    for key in ("complexity", "risk", "scope"):
        if analysis.get(key):
            parts.append("%s %s" % (key, analysis[key]))
    strategy = rec.get("strategy")
    if strategy:
        parts.append("strategy %s" % strategy)
    stages = rec.get("stages")
    if stages:
        parts.append("%d planned stage(s)" % len(stages))
    asked = _first_question(doc)
    if asked:
        parts.append("assessment asks: %s" % asked["question"])
    if not parts:
        return ""
    return ("A model-free assessment of this task read it as: " + ", ".join(parts) +
            ". Use it as evidence beside your own reading; your plan still decides the route - "
            "this reading names no lane.")


__all__ = ["ASSESS_TOKEN_FILE", "ASSESS_URL_FILE", "MAX_REQUEST_BYTES", "MAX_CACHE_BYTES", "MAX_TASK_CHARS", "REQUEST_MARGIN_BYTES", "context_numbers",
           "ROUTE_PATH", "assess_task", "brief_read", "build_brief",
           "enabled", "note_for", "route_config"]
