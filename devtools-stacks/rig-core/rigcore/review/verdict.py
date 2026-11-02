"""`rigcore.review.verdict` - the reviewer's verdict as a tool call, and reading it back.

`REVIEW_TOOL_SPEC` is the client tool a reviewer room is created with (the canvas registers client tools by name: a changed schema
is a new name, see `brief.REVIEW_TOOL_NAME`). `reviewer_verdict` reads what a reviewer concluded - the tool call first, then a
`state` block, never words in prose - and `verdict_nudge_once` asks once for it when it came as text. The findings are written into
the task's record and published into the shared tree (`publish_findings`)."""
import json
import os
import time

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.places as _places
from rigcore import findings as _findings
from rigcore import records as _records
import rigcore.review.brief as _brief
from rigcore import room as _room


# The verdict as a tool call rather than as text: fields with enumerated values are read by a machine, and they
# do not depend on the language of the report. A review in English, Ukrainian or any other gives the same state.
# rig-prompts-2026-10-04-review-prompts-disagree-on-what-a-finding-is: v2 states the one finding rule
# (`brief.FINDING_RULE`): blocker|major only, `where` a path:line. A changed schema is a new name; v1 is still read. v3 adds `improvements` (the
# non-blocking list, `brief.IMPROVEMENT_RULE`); v4 a finding's optional `patch` (rig-review-2026-10-27-a-finding-carries-its-fix). v5 an improvement's `patch`
# (rig-review-2026-11-02-a-project-applies-the-reviewers-own-fixes-by-default). v6 `edits` (rig-review-2026-11-02-a-reviewers-fix-is-a-find-and-replace-not-a-diff). v5, v4, v3, v2 and v1 are still read for the reviewers that were created with them.
REVIEW_TOOL = _brief.REVIEW_TOOL_NAME
REVIEW_TOOL_NAMES = (REVIEW_TOOL, "submit_review_v5", "submit_review_v4", "submit_review_v3", "submit_review_v2", "submit_review_v1")
_EDITS_SPEC = {
    "type": "array",
    "description": _brief.EDITS_RULE,
    "items": {
        "type": "object",
        "properties": {"file": {"type": "string", "description": "Path of the file, as in the repo."},
                       "find": {"type": "string", "description": "The exact text to replace; occurs once in the file."},
                       "replace": {"type": "string", "description": "The text that stands there instead."}},
        "required": ["file", "find", "replace"],
    },
}
REVIEW_TOOL_SPEC = {
    "name": REVIEW_TOOL,
    "description": "Submit the review verdict, once, as your last action. Only these fields are read.",
    "parameters": {
        "type": "object",
        "properties": {
            "state": {"type": "string", "enum": ["ok", "changes", "diagnosis"],
                      "description": ("ok - DONE is met and nothing else breaks. changes - at least one finding. "
                                      "diagnosis - the diff and the task describe different things.")},
            "summary": {"type": "string", "description": "One sentence."},
            "findings": {
                "type": "array",
                "description": "At most %d defects. Empty is a valid result. Style is not a finding."
                               % _brief.MAX_FINDINGS,
                "items": {
                    "type": "object",
                    "properties": {
                        "severity": {"type": "string", "enum": ["blocker", "major"]},
                        "where": {"type": "string",
                                  "description": ("path:line of a line inside the diff, or of a caller the diff "
                                                  "should have changed.")},
                        "what": {"type": "string", "description": "What is wrong -> the exact fix."},
                        "edits": _EDITS_SPEC,
                    },
                    "required": ["severity", "where", "what"],
                },
            },
            "improvements": {
                "type": "array",
                "description": "At most %d improvements that never block the merge: a refactor, a missing test for old behaviour, readability, "
                               "style. Only what you noticed while reading; empty is a valid result. A finding is not an improvement."
                               % _brief.MAX_IMPROVEMENTS,
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": list(_findings.IMPROVEMENT_KINDS)},
                        "where": {"type": "string", "description": "path:line of a changed file."},
                        "what": {"type": "string", "description": "The weak spot -> the exact change."},
                        "edits": _EDITS_SPEC,
                    },
                    "required": ["kind", "where", "what"],
                },
            },
        },
        "required": ["state"],
    },
}

# The severity of a finding is stored in its canonical English form: it is a protocol token, and the
# reviewer's brief, the tool's enum and the records must all name it identically. The Ukrainian words
# stayed in the records until 2026-09-06, so reading still accepts them - see `sev_key`.
SEVERITY_WORD = {"blocker": "blocker", "major": "major", "minor": "minor"}


def publish_findings(projects, findings):
    """Publish the review's findings into the shared tree — there anybody can see them.

    In the bridge's records they lie in a container that neither the sandbox nor the person's local agent can see.
    One file per project makes the same measurement available to everyone who can read the tree.
    """
    for project in (projects or []):
        try:
            _fs.write_json(os.path.join(_config.FINDINGS_DIR, "%s.json" % str(project).split("/")[-1]),
                           {"project": project, "findings": findings or []}, ensure_ascii=False, indent=1)
        except Exception as e:                                    # noqa: BLE001
            _common.log("findings:", "could not publish for %s: %s" % (project, str(e)[:80]))


def review_tool_call(ev):
    """The verdict from a tool call, or None."""
    if (ev.get("tool_name") or "") not in REVIEW_TOOL_NAMES or ev.get("kind") != "ActionEvent":
        return None
    args = ev.get("action") or {}
    if not args.get("state"):
        try:
            args = json.loads((ev.get("tool_call") or {}).get("arguments") or "{}")
        except Exception:                                        # noqa: BLE001
            args = {}
    # We take the enum's value as it is: translating it inside is exactly the double language that made one
    # condition in the watchdog compare words while another compared values.
    state = str(args.get("state") or "").strip().lower()
    if state not in (_findings.VERDICT_OK, _findings.VERDICT_CHANGES, _findings.VERDICT_DIAGNOSIS):
        return None
    findings = []
    for item in (args.get("findings") or []):
        if not isinstance(item, dict):
            continue
        severity = SEVERITY_WORD.get(str(item.get("severity") or "").strip().lower(), "minor")
        what = str(item.get("what") or "").strip()
        if not what:
            continue
        findings.append(_findings.with_patch({"severity": severity, "where": str(item.get("where") or "").strip()[:120],
                                              "what": what[:400]}, item.get("patch"), item.get("edits")))
    # the v3 tool's `improvements` ride after the findings as `minor` items tagged with their `kind`: the landing tells them from a finding by that
    # tag and files them (`review.improvements`); they are never shown to the author as findings (`blocking`)
    findings += _findings.improvement_findings(args.get("improvements"))
    return state, str(args.get("summary") or "").strip(), findings


def blocking_findings(findings):
    """The findings of a review that the author must answer: everything but its improvements."""
    return [f for f in (findings or []) if not f.get("kind")]


def nudge_has_place(rcid):
    """Whether a reviewer room may be sent a message that makes it run. A message with `run: true` starts a paused, idle or errored
    room like any resume, so it asks the one gate (`admission.may_resume`); a room already running passes. 2026-10-13 21:01: a
    nudge to a stopped reviewer was the fourth room on three lanes - it asked nobody."""
    ok, why = _admission.may_resume(rcid)
    if not ok:
        _common.log("review:", "%s: the nudge waits - %s" % (str(rcid)[:8], why))
    return ok


def verdict_nudge_once(rcid):
    """Ask for the verdict to be given with the tool — once per reader.

    One reviewer finished with the words "VERDICT: accept" in its text. We do not read a decision from text
    (precisely so as not to guess intentions), but throwing away work that was done, silently, is wasteful.
    """
    row = _records.recall_goal(rcid) or {}
    if row.get("verdict_nudged"):
        return False
    if _places.operator_stopped(row):
        return False                      # the operator stopped this reviewer: no message wakes it (it lands as `no_verdict`)
    if not nudge_has_place(rcid):
        return True                       # a message with `run` is a start: waits for a lane, asked again on the next pass
    row["verdict_nudged"] = True
    _records.save_goal(rcid, row)
    try:
        _canvas.send_message(rcid, _i18n.tr("verdict_as_text"))
        _common.log("review:", "%s: asked for the verdict through the tool" % str(rcid)[:8])
        return True
    except Exception as e:                                    # noqa: BLE001
        _common.log("review:", "could not ask for the verdict: %s" % str(e)[:90])
        return False


def reviewer_verdict(rcid):
    """The reviewer's verdict: (ok|changes|diagnosis|no_verdict|None, the text).

    None means it is still speaking. `no_verdict` means it finished without reaching a conclusion.
    """
    try:
        status = (_canvas.oh_get("/conversations/" + rcid) or {}).get("execution_status")
    except Exception:                                            # noqa: BLE001
        return None, ""
    text = ""
    try:
        text = _room.last_agent_text(rcid) or ""
    except Exception:                                            # noqa: BLE001
        pass
    # We parse and save the findings on every verdict, including empty ones: a clean review must erase the
    # previous. This step used to be not wired up at all — `parse_findings` existed and nobody called it, so the
    # minor items were taken by searching words in old prose and lived forever.
    # Findings from prose only if the prose holds a verdict. Otherwise the notes of a reviewer that is still
    # reading files became the task's "defects": that is exactly how three rounds about nothing reached 11409c59.
    def keep_findings(spoken):
        try:
            owner = (_records.recall_goal(rcid) or {}).get("review_of")
            if owner and spoken.strip():
                task_row = _records.recall_goal(owner) or {}
                task_row["review_findings"] = _findings.parse_findings(spoken)
                _records.save_goal(owner, task_row)
                _common.log("review:", "findings in the verdict: %d" % len(task_row["review_findings"]))
        except Exception as e:                                   # noqa: BLE001
            _common.log("review:", "the findings could not be parsed: %s" % str(e)[:100])
    items = []
    # First of all — the tool call: there is neither a language nor any text parsing in it.
    try:
        evs = _canvas.oh_get("/conversations/%s/events/search" % _canvas.events_target(rcid), limit=40,
                     sort_order="TIMESTAMP_DESC") or {}
        items = evs.get("items") if isinstance(evs, dict) else evs
        for ev in (items or []):
            got = review_tool_call(ev)
            if not got:
                continue
            state_word, summary, findings = got
            owner = (_records.recall_goal(rcid) or {}).get("review_of")
            if owner:
                task_row = _records.recall_goal(owner) or {}
                task_row["review_findings"] = findings
                _records.save_goal(owner, task_row)
                # And into the tree: from there task-forge, the sandbox and the person's local agent read them.
                publish_findings(_records.row_projects(task_row), blocking_findings(findings))
            _common.log("review:", "verdict through the tool: %s, findings %d, improvements %d" % (
                state_word, len(blocking_findings(findings)), len(findings) - len(blocking_findings(findings))))
            spoken = summary or text
            if blocking_findings(findings):
                spoken = (summary + _common.NL + _common.NL if summary else "") + _findings.findings_text(blocking_findings(findings))
            return state_word, spoken
    except Exception as e:                                       # noqa: BLE001
        _common.log("review:", "the tool call could not be read: %s" % str(e)[:100])
    # Next — the state block: the label does not depend on the language of the answer.
    state = _findings.parse_state(text)
    if state:
        keep_findings(text)
        return state, text
    # The reviewer used up its step limit with no verdict (the tool call and the state block are read first: a verdict it did give stands).
    # That is not a hiccup a message cures - 180df90e was woken by one and spent 39 more steps with none - so it gives no verdict now
    # and its round is void (`landing.land_reviewer_verdict`), at once and not after the stale-reviewer wait. A room that is running again
    # (a message resumed it, no action yet) is not stopped there.
    if status not in ("running", "waiting_for_confirmation") and _room.max_steps_stop(list(reversed(items or []))):
        _common.log("review:", "%s: the step limit ended it with no verdict" % str(rcid)[:8])
        return _findings.VERDICT_NONE, text
    # We no longer read words in prose. A verdict is either a tool call or a `state` block: neither depends on the
    # language of the report, and neither occurs by accident in a sentence about a review. When the conclusion was
    # given in prose only, that is visible in the log, and "no verdict" takes effect.
    if "вердикт" in text.lower() and status == "finished":
        _common.log("review:", "%s gave the conclusion in words, without a block - not counting it" % str(rcid)[:8])
    if status == "finished":
        # rig-bridge-50: `finished` can arrive before the reviewer has done any of the reviewing work
        # it is supposed to mean - measured live twice, 11s and 26s in, with no verdict tool ever
        # called, while a genuine review on the same room and branch took ~2.5 minutes. Below
        # REVIEW_MIN_SECONDS this reads as "hasn't answered yet" (None, same as still-running), not as
        # a real, terminal no-verdict - so it is asked again on the next pass instead of burning a
        # round and shutting the gate on an objection nobody made. Rows from before this patch have no
        # `review_started` and fall straight through to the old, immediately-terminal behaviour.
        started = None
        try:
            started = float((_records.recall_goal(rcid) or {}).get("review_started") or 0) or None
        except Exception:                                        # noqa: BLE001
            started = None
        if started is not None:
            age = time.time() - started
            if age < _config.REVIEW_MIN_SECONDS:
                _common.log("review:", "%s: finished after %.0fs without a verdict - too early, not terminal yet"
                    % (str(rcid)[:8], age))
                return None, text
        # It finished and did not say a verdict. That is not "fixes are needed": an objection nobody made burns a
        # review round, shuts the gate and hands a person somebody's musings as a complaint. The unknown is not
        # approval — and it is not a refusal either.
        return _findings.VERDICT_NONE, text
    return None, text


__all__ = ['REVIEW_TOOL', 'REVIEW_TOOL_NAMES', 'REVIEW_TOOL_SPEC', 'SEVERITY_WORD', 'blocking_findings', 'nudge_has_place', 'publish_findings', 'review_tool_call', 'reviewer_verdict', 'verdict_nudge_once']
