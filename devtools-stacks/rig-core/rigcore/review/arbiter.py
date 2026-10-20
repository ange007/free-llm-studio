"""`rigcore.review.arbiter` - built by `rig/rigcore-move` (design section 4.1,
docs/research/2026-09-29-rig-core-module-design.md). Extend this docstring by hand with what
the module actually is; the tool only ever appends code below it."""
import os

from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.counters as _counters
from rigcore import findings as _findings
from rigcore import gateway as _gateway
from rigcore import records as _records
import rigcore.review.anchors as _anchors
import rigcore.review.static as _static


ARBITER_LANE = "arbiter"
DISMISS_LINE_SLACK = 12     # a re-worded finding about the same place names a line within this many lines
DISMISS_WORD_SHARE = 0.5    # ... and shares this part of the shorter text's words
DISMISSED_KEEP = 30


def repeated_disputed_findings(prev_round, cur_round):
    """Findings of `cur_round` whose `finding_hash` (the repeat counter's own identity) is also in `prev_round` (each a dict
    with a `findings` list, the shape `review_rounds_history` entries have) - the ones a fix round in between apparently did
    not fix, or that a reviewer simply repeated regardless."""
    prev_keys = {_findings.finding_hash(f) for f in (prev_round or {}).get("findings") or []}
    return [f for f in (cur_round or {}).get("findings") or [] if _findings.finding_hash(f) in prev_keys]


def finding_ids(disputed):
    """`F1`..`Fn` for the disputed findings, in the order the prompt lists them."""
    return ["F%d" % (i + 1) for i in range(len(disputed or []))]


def dismissed_findings(disputed, rulings):
    """The disputed findings the arbiter dismissed (`upheld: false`). A ruling names its finding by the id the prompt gave it
    (`F1`..`Fn`), so a paraphrased `why` cannot dismiss the wrong finding, and a ruling with no known id dismisses nothing
    (rig-prompts-2026-10-04-review-prompts-disagree-on-what-a-finding-is)."""
    by_id = dict(zip(finding_ids(disputed), disputed or []))
    out = []
    for ruling in (rulings or []):
        if not isinstance(ruling, dict) or ruling.get("upheld"):
            continue
        f = by_id.get(str(ruling.get("id") or "").strip().upper())
        if f is not None:
            out.append(f)
    return out


def apply_arbiter_rulings(findings, disputed, rulings):
    """`findings` with every finding the arbiter dismissed removed, by `finding_hash`."""
    dismissed = {_findings.finding_hash(f) for f in dismissed_findings(disputed, rulings)}
    if not dismissed:
        return findings
    return [f for f in (findings or []) if _findings.finding_hash(f) not in dismissed]


_STOP_WORDS = frozenset("""that this with from have has had when which while will would should could does done not are was were been
being into than then there their they them also only because about after before over some such each other more most very just what
where here these those your you can may might must shall""".split())


def _words(text):
    """The words of a finding that say what it is about: longer than three letters and not a plain English function word, so two
    findings sharing 'that' and 'with' do not look alike."""
    return {w for w in _findings._normalize_finding_text(text).split() if len(w) > 3 and w not in _STOP_WORDS}


def same_place(a, b):
    """Whether two `where`s name one file and lines within `DISMISS_LINE_SLACK` of each other. A `where` with no line names no place:
    it is not the same place as anything (a file-wide finding must not inherit a ruling about one line)."""
    pa, fa, la = _anchors.parse_where(a)
    pb, fb, lb = _anchors.parse_where(b)
    if not pa or not pb or not (pa == pb or pa.endswith("/" + pb) or pb.endswith("/" + pa)):
        return False
    if fa is None or fb is None:
        return False
    return fa - DISMISS_LINE_SLACK <= (lb or fb) and fb - DISMISS_LINE_SLACK <= (la or fa)


def remember_dismissed(record, findings, head=""):
    """The task's list of arbiter-dismissed findings with `findings` added (newest `DISMISSED_KEEP` kept), each with the `head` the
    ruling was made on: a ruling says the code of THAT head is fine, nothing about code written since."""
    out = [dict(d) for d in (record or []) if isinstance(d, dict)]
    for f in findings or []:
        out.append({"hash": _findings.finding_hash(f), "where": str(f.get("where") or ""), "what": str(f.get("what") or "")[:300],
                    "head": str(head or "")})
    return out[-DISMISSED_KEEP:]


def revive_once(blockers, seen, head):
    """`(to the arbiter, the new `seen` list)`: a dismissed blocker goes back to the arbiter at most once per task per `head`. `seen` is the
    task's list of `head:finding_hash` keys already sent (newest `DISMISSED_KEEP` kept); a blocker asked about on this head stays a finding
    and is not asked about again, so a head the arbiter keeps dismissing is not re-litigated every round."""
    keys, fresh = list(seen or []), []
    for f in blockers or []:
        key = "%s:%s" % (head, _findings.finding_hash(f))
        if key not in keys:
            keys.append(key)
            fresh.append(f)
    return fresh, keys[-DISMISSED_KEEP:]


def is_dismissed(finding, record):
    """A finding the arbiter already dismissed for this task stays dismissed, re-worded or not: the same `finding_hash`, or the
    same place (file and a named line region) with at least `DISMISS_WORD_SHARE` of the same words."""
    h = _findings.finding_hash(finding)
    mine = _words(finding.get("what"))
    for d in (record or []):
        if d.get("hash") == h:
            return True
        theirs = _words(d.get("what"))
        if mine and theirs and same_place(finding.get("where"), d.get("where")) \
                and len(mine & theirs) >= DISMISS_WORD_SHARE * min(len(mine), len(theirs)):
            return True
    return False


def drop_dismissed(findings, record, head="", changed_since=None):
    """(kept, dropped) of `findings` against the task's dismissed record. A ruling holds only for the code it judged: a dismissal
    applies to a finding while no hunk changed the finding's file within `DISMISS_LINE_SLACK` lines of its line since the head the
    ruling was made on (`changed_since(ruled_head)` is that diff's `anchors.diff_lines`, None when unreadable - then nothing is
    shown unchanged). That is the lighter test of the two: a hunk overlap, not a per-line comparison of old and new text. A ruling
    with no recorded head is not applied; one made on the current `head` always is."""
    cache, kept, dropped = {}, [], []
    for f in (findings or []):
        live = []
        for d in (record or []):
            ruled = str(d.get("head") or "")
            if not ruled:
                continue
            if ruled != str(head or ""):
                if ruled not in cache:
                    cache[ruled] = changed_since(ruled) if changed_since else None
                if _anchors.region_touched(f.get("where"), cache[ruled], DISMISS_LINE_SLACK):
                    continue
            live.append(d)
        (dropped if is_dismissed(f, live) else kept).append(f)
    return kept, dropped


ARBITER_SYSTEM = "\n".join([
    "You settle review findings that came back after the author said they were fixed.",
    "For each finding id below, read the current diff and decide.",
    "upheld=true: the defect is still in the diff now.",
    "upheld=false: it is fixed, or it was never a defect.",
    'Answer one JSON object and nothing else: {"rulings": [{"id": "F1", "upheld": true, "why": "one sentence '
    'with path:line"}]}',
    "A finding may also be a new objection to work an earlier review approved: uphold it only if the defect is in the diff now.",
])


def build_arbiter_prompt(bundle, disputed, room_claim, contract=""):
    lines = [bundle or "", "", "## Findings to settle"]
    for fid, f in zip(finding_ids(disputed), disputed or []):
        lines.append("%s [%s] %s - %s" % (fid, _findings.sev_key(f), f.get("where") or "", f.get("what") or ""))
    lines += ["", "## What the author said in between", room_claim or "(nothing)"]
    if contract:
        lines += ["", contract]
    return _common.NL.join(lines)


def label_rulings(rulings, disputed):
    """The rulings with each one's finding text filled in from its id, for the card."""
    by_id = dict(zip(finding_ids(disputed), disputed or []))
    out = []
    for r in (rulings or []):
        f = by_id.get(str(r.get("id") or "").upper()) or {}
        text = ("%s %s" % (f.get("where") or "", f.get("what") or "")).strip()
        out.append(dict(r, finding=r.get("finding") or text))
    return out


def arbiter_daily_path():
    return os.path.join(_config.SNAP_DIR, "arbiter-daily.json")


def arbiter_daily_count(bump=False):
    """How many arbiter completions have run today (Europe/Kyiv) - a rig-wide counter, the same shape
    as `automerge_daily_count`, but not per-project: the arbiter is one scarce, high-quality-model
    allowance (the design's own words), not a per-project budget."""
    path = arbiter_daily_path()
    if not bump:
        return _counters.daily_count(path)
    try:
        return _counters.daily_bump(path)
    except (OSError, TimeoutError) as e:
        _common.log("arbiter:", "the counter was not saved: %s" % str(e)[:100])
        return _counters.daily_count(path)


def arbiter_card_publish(cid, rulings):
    """The rulings on the room's own card, beside `hygiene`/`preview` - `hygiene_card_publish`'s own
    shape, so a browser card can show "arbiter: 1 upheld, 1 dismissed" without knowing anything about
    how this file arrived at it."""
    def change(store):
        store["arbiter"] = {"rulings": rulings or [],
                            "upheld": sum(1 for r in (rulings or []) if r.get("upheld")),
                            "dismissed": sum(1 for r in (rulings or []) if not r.get("upheld"))}
    _records.card_update(cid, change)


def maybe_run_arbiter(cid, prow, disputed, bundle=None, contract=""):
    """One arbiter completion for findings repeated across the last two rounds despite the room's own
    claim to have fixed them (`prow["outcome_note"]`, the same field `capture_outcome` already fills
    from the room's own outcome tool call). Returns the rulings list on success, or None on any
    failure or cap - the caller then leaves `findings` exactly as it was; the arbiter is a second
    opinion, never a precondition a review can get stuck on.
    """
    if not disputed:
        return None
    if arbiter_daily_count() >= _config.ARBITER_DAILY_CAP:
        _common.log("arbiter:", "%s: the arbiter's daily cap is spent (%d)" % (str(cid)[:8], _config.ARBITER_DAILY_CAP))
        return None
    if not _static.lane_available(ARBITER_LANE):
        _common.log("arbiter:", "%s: lane %s is not on the gateway" % (str(cid)[:8], ARBITER_LANE))
        return None
    bundle = bundle if bundle is not None else _static.build_review_bundle(cid, prow)[0]
    room_claim = str(prow.get("outcome_note") or "")
    prompt = build_arbiter_prompt(bundle, disputed, room_claim, contract)
    try:
        reply = _gateway.gateway_chat_completion(ARBITER_LANE, ARBITER_SYSTEM, prompt, room=cid, task="arbiter")
    except Exception as e:                                        # noqa: BLE001
        _common.log("arbiter:", "%s: the completion did not answer: %s" % (str(cid)[:8], str(e)[:120]))
        return None
    rulings = _findings.parse_arbiter_rulings(reply)
    if rulings is None:
        _common.log("arbiter:", "%s: the JSON failed validation" % str(cid)[:8])
        return None
    arbiter_daily_count(bump=True)
    _common.log("arbiter:", "%s: %d ruling(s), upheld %d" % (str(cid)[:8], len(rulings),
                                                          sum(1 for r in rulings if r.get("upheld"))))
    return rulings


__all__ = ['DISMISS_LINE_SLACK', 'dismissed_findings', 'drop_dismissed', 'is_dismissed', 'remember_dismissed', 'revive_once', 'same_place', 'ARBITER_LANE', 'ARBITER_SYSTEM', 'apply_arbiter_rulings', 'finding_ids', 'label_rulings', 'arbiter_card_publish', 'arbiter_daily_count', 'arbiter_daily_path', 'build_arbiter_prompt', 'maybe_run_arbiter', 'repeated_disputed_findings']
