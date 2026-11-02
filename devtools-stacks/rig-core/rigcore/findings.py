"""`rigcore.findings` - pure severity/findings parsing: `sev_key`, `parse_findings`, `findings_text`,
`verdict_by_rule`, `strip_machine_blocks`, `parse_static_review`, `parse_arbiter_rulings` and their
helpers (design section 3.1, docs/research/2026-09-29-rig-core-module-design.md, step 08)."""
import difflib
import hashlib
import json
import re

from rigcore import common as _common
import rigcore.common.i18n as _i18n
import rigcore.common.text as _text

# The review's state labels: latin and fixed, because a machine reads them. The check by words stays
# only as a fallback - it is tied to a language, and a review in English or worded differently in
# Ukrainian read as "there is no verdict", i.e. as "fixes are needed". The verdict's internal language
# is the tool's own enum. The Ukrainian appears only where a person reads it, made from
# bridge.py's own VERDICT_HUMAN at the last moment (still there - it only reads these, never decides
# them). Moved here rather than left in bridge.py (design 3.3: "constants read inside other constants'
# dict literals must be moved together") because verdict_by_rule/parse_static_review below need them
# and rigcore.findings is HOST_SAFE - a host process may not depend on bridge.py's own globals.
VERDICT_OK, VERDICT_CHANGES, VERDICT_DIAGNOSIS = "ok", "changes", "diagnosis"


def clean_test_line(text):
    """The run's line for a person: the same parsing as for judging redness.

    The cleaning used to be separate, and a tail of raw JSON stayed in the message about the merge —
    . One parsing for both needs.
    """
    return _text.summary_head(text)[:110]


def parse_state(text):
    """The state from the ```state``` block — or None if there is no block."""
    body = str(text or "")
    if "```state" not in body:
        return None
    chunk = body.split("```state", 1)[1].split("```", 1)[0]
    for raw in chunk.splitlines():
        line = raw.strip().lower().replace("#", " ")
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        if key.strip() not in ("verdict", "state", "status"):
            continue
        token = value.strip().split()[0] if value.strip() else ""
        if token in STATE_TOKENS:
            return STATE_TOKENS[token]
    return None


def _extract_json_object(text):
    """The first top-level `{...}` object in `text` - a model asked for JSON-only still sometimes
    fences it (```json ... ```) or adds a sentence around it. Returns None when nothing in `text`
    parses as one balanced object."""
    body = str(text or "")
    if "```" in body:
        for chunk in body.split("```"):
            chunk = chunk.strip()
            if chunk[:4].lower() == "json":
                chunk = chunk[4:].strip()
            if chunk.startswith("{"):
                body = chunk
                break
    start = body.find("{")
    if start < 0:
        return None
    depth = 0
    for i in range(start, len(body)):
        if body[i] == "{":
            depth += 1
        elif body[i] == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(body[start:i + 1])
                except Exception:                                # noqa: BLE001
                    return None
    return None


def parse_static_review(text):
    """(verdict, findings, need_more) from the static reviewer's JSON, or None when it does not
    validate: `{verdict: ok|changes, findings: [{severity, where, what}], need_more?: [path, ...]}`.
    An unrecognised severity (or the fourth word, `nit`) is downgraded to `minor` via `sev_key`'s own
    alias table rather than failing the whole answer - only a missing/unusable `verdict` or a
    `findings` that is not a list fails validation, per the brief ("validated against a schema").
    """
    data = _extract_json_object(text)
    if not isinstance(data, dict):
        return None
    verdict = str(data.get("verdict") or "").strip().lower()
    if verdict not in (VERDICT_OK, VERDICT_CHANGES, VERDICT_DIAGNOSIS):
        return None
    raw_findings = data.get("findings")
    if raw_findings is None:
        raw_findings = []
    if not isinstance(raw_findings, list):
        return None
    findings = []
    for item in raw_findings:
        if not isinstance(item, dict):
            continue
        what = str(item.get("what") or "").strip()
        if not what:
            continue
        findings.append(with_patch({"severity": sev_key(item),
                                    "where": str(item.get("where") or "").strip()[:120], "what": what[:400]}, item.get("patch"), item.get("edits")))
    need_more_raw = data.get("need_more")
    need_more = [str(p).strip() for p in need_more_raw if str(p or "").strip()][:20] \
        if isinstance(need_more_raw, list) else []
    return verdict, findings[:30] + improvement_findings(data.get("improvements")), need_more


# What a reviewer may add beside its findings (rig-review-2026-10-22-non-blocking-findings-become-improvement-tasks): refactors, tests for old behaviour,
# readability, style. They never block a merge; the review's landing collects them (`review.improvements`) and the merged task's improvement task lists them.
IMPROVEMENT_KINDS = ("refactor", "tests", "style", "readability", "other")
MAX_IMPROVEMENTS = 8
BLOCKING = ("blocker", "major")


def improvement_findings(items):
    """A reviewer's `improvements` list as findings of severity `minor`, each tagged with its `kind` (an unknown kind is `other`; at most
    `MAX_IMPROVEMENTS`; an item with no `what` is no item). The tag is what tells them from a finding the author must answer. An improvement may carry
    its `patch` like a finding (`with_patch`; the v5 tool, the static JSON)."""
    out = []
    for item in (items if isinstance(items, list) else []):
        if not isinstance(item, dict):
            continue
        what = str(item.get("what") or "").strip()
        if not what:
            continue
        kind = str(item.get("kind") or "").strip().lower()
        out.append(with_patch({"severity": "minor", "kind": kind if kind in IMPROVEMENT_KINDS else "other",
                               "where": str(item.get("where") or "").strip()[:120], "what": what[:400]}, item.get("patch"), item.get("edits")))
    return out[:MAX_IMPROVEMENTS]


# A finding may carry the reviewer's own fix as a unified diff against the head it read (rig-review-2026-10-27-a-finding-carries-its-fix). It goes to the
# author as a patch to apply, and a small clean one is applied by the rig (`review.patchapply`). A finding without one works as before.
PATCH_CHARS = 6000
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@")
_DIFF_LINES = (" ", "+", "-", "@@", "\\", "diff --git ", "index ", "new file mode", "deleted file mode", "old mode", "new mode", "similarity", "rename ")


def clean_patch(text):
    """`text` as a unified diff `git apply` can read, or "": fences and prose around it dropped, a `---`/`+++` path without `a/`/`b/` given one
    (`git apply` strips one component), and nothing kept that has no file header, no hunk, a binary part or more than `PATCH_CHARS`."""
    body = str(text or "").replace("\r\n", "\n")
    if "```" in body:
        fenced = [c for c in body.split("```")[1::2] if "@@" in c]
        body = fenced[0].split("\n", 1)[1] if fenced and "\n" in fenced[0] else body
    lines = body.split("\n")
    start = next((i for i, ln in enumerate(lines) if ln.startswith(("diff --git ", "--- "))), None)
    if start is None or "GIT binary patch" in body:
        return ""
    out = []
    for line in lines[start:]:
        if line and not line.startswith(_DIFF_LINES):
            break                                         # prose after the diff is not part of it
        pair = line[len("diff --git "):].split(" ") if line.startswith("diff --git ") else []
        if len(pair) == 2 and not (pair[0].startswith("a/") and pair[1].startswith("b/")):
            line = "diff --git a/%s b/%s" % (pair[0].lstrip("/"), pair[1].lstrip("/"))
        for mark, prefix in (("--- ", "a/"), ("+++ ", "b/")):
            if line.startswith(mark):
                path = line[4:].split("\t")[0].strip()
                if path != "/dev/null" and not path.startswith(prefix):
                    line = mark + prefix + path.lstrip("/")
        out.append(line)
    patch = "\n".join(out).rstrip() + "\n"
    if len(patch) > PATCH_CHARS or not any(ln.startswith("+++ ") for ln in out) or not any(_HUNK.match(ln) for ln in out):
        return ""
    return patch


def patch_stats(patch):
    """{"files": [paths the patch writes], "lines": added + removed lines} of a `clean_patch` text. A deleted file is named by its old path."""
    files, lines, old = [], 0, ""
    for line in str(patch or "").split("\n"):
        if line.startswith("--- "):
            old = line[4:].strip()
        elif line.startswith("+++ "):
            new = line[4:].strip()
            path = (old if new == "/dev/null" else new)
            path = path[2:] if path[:2] in ("a/", "b/") else path
            if path and path != "/dev/null" and path not in files:
                files.append(path)
        elif line[:1] in ("+", "-") and not line.startswith(("+++", "---")):
            lines += 1
    return {"files": files, "lines": lines}


MAX_EDITS = 8


def clean_edits(raw):
    """A reviewer's `edits` as `[{file, find, replace}]` (rig-review-2026-11-02-a-reviewers-fix-is-a-find-and-replace-not-a-diff): an item with no file or an
    empty `find` is dropped, at most `MAX_EDITS`, and the whole list is [] when its text is over `PATCH_CHARS`."""
    out = []
    for e in (raw if isinstance(raw, list) else []):
        if not isinstance(e, dict) or not isinstance(e.get("find"), str) or not isinstance(e.get("replace"), str):
            continue
        path = str(e.get("file") or "").strip()
        if path and e["find"].strip():
            out.append({"file": path, "find": e["find"], "replace": e["replace"]})
    out = out[:MAX_EDITS]
    return out if sum(len(e["find"]) + len(e["replace"]) for e in out) <= PATCH_CHARS else []


def _lines_of(text):
    parts = text.split("\n")
    return [p + "\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def build_patch(edits, read):
    """`(patch, why)`: the unified diff of `edits` against the files `read(path)` gives (the text at the reviewed head, None when the file is not there).
    `find` must occur exactly once in its file (the edits of one file apply one after the other); else `patch` is "" and `why` is `find_missing` or
    `find_ambiguous` (or `file_missing`, `no_change`) with the file. The diff is built here, so no line number or context line is the model's."""
    texts, out = {}, []
    for e in edits or []:
        path = e["file"].replace("\\", "/")
        if path.startswith("/") or ".." in path.split("/"):
            return "", "file_missing: %s" % path[:80]
        if path not in texts:
            got = read(path)
            if got is None:
                return "", "file_missing: %s" % path[:80]
            texts[path] = [got, got]
        cur, find, repl = texts[path][1], e["find"], e["replace"]
        if find not in cur and "\r\n" in cur:
            find, repl = find.replace("\r\n", "\n").replace("\n", "\r\n"), repl.replace("\r\n", "\n").replace("\n", "\r\n")
        n = cur.count(find)
        if n != 1:
            return "", "%s: %s%s" % ("find_missing" if n == 0 else "find_ambiguous", path[:80], "" if n == 0 else " (%d times)" % n)
        texts[path][1] = cur.replace(find, repl, 1)
    for path, (old, new) in texts.items():
        if old == new:
            continue
        for line in difflib.unified_diff(_lines_of(old), _lines_of(new), "a/" + path, "b/" + path, n=3):
            out.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return ("".join(out), "") if out else ("", "no_change")


def with_patch(finding, raw_patch, raw_edits=None):
    """`finding` with its `patch` when `raw_patch` cleans to one (`clean_patch`) and its `edits` (`clean_edits`), else `finding` as it is."""
    patch, edits = clean_patch(raw_patch), clean_edits(raw_edits)
    return dict(finding, **({"patch": patch} if patch else {}), **({"edits": edits} if edits else {}))


def without_patch(finding):
    """A finding as the round history keeps it: the patch's size instead of its text (a record keeps five rounds); `edits` go with it."""
    if not isinstance(finding, dict) or not (finding.get("patch") or finding.get("edits")):
        return finding
    out = {k: v for k, v in finding.items() if k not in ("patch", "edits")}
    if finding.get("patch"):
        out["patch_lines"] = patch_stats(finding["patch"])["lines"]
    elif finding.get("edits"):
        out["edits_n"] = len(finding["edits"])
    return out


PATCH_AUTHORS_KEY = "review_patch_by"         # {models, commit, head} on the task record: who wrote the patches the rig applied (`review.patchapply`)


def patch_authors(row):
    """The models that may not read the re-check of the rig's patch commit: the reviewer that wrote the patches (`independence.pick_for_task` leaves them
    out), until a round lands on a later head (`review.landing` drops the key)."""
    got = (row or {}).get(PATCH_AUTHORS_KEY)
    return [str(m) for m in (got.get("models") or []) if m] if isinstance(got, dict) else []


def unapplied(findings):
    """The findings the author still has to answer: every one the rig has not applied the reviewer's patch for (`applied`, `review.patchapply`)."""
    return [f for f in (findings or []) if isinstance(f, dict) and not f.get("applied")]


HASH_WORDS = 7
SEEN_KEEP = 60


def _normalize_finding_text(text):
    """A loose key for a finding's `what` - alphanumeric words only, lowercased - so the same
    complaint written by two different models in two different sentences still matches."""
    words = re.findall(r"[a-zа-яіїєё0-9]+", str(text or "").lower())
    return " ".join(words)


def finding_hash(finding):
    """A stable short hash of a finding's file and core message: the path without its `:line` (a line moves when the author edits), and the
    first `HASH_WORDS` normalised words of `what` before the ` -> ` suggestion - so "the same finding, repeated" survives a re-worded tail."""
    where = str((finding or {}).get("where") or "").strip().lower().replace("\\", "/")
    where = re.sub(r"(:\d+(-\d+)?)+$", "", where)
    core = _normalize_finding_text(str((finding or {}).get("what") or "").split(" -> ")[0])
    key = where + "|" + " ".join(core.split()[:HASH_WORDS])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def mark_repeats(findings, seen, round_no):
    """(marked, repeats, seen): each finding as a copy with its `hash`, and `repeat_of` = the round that first raised the same finding when an
    earlier round did (`seen`: hash -> first round, the goal record's `review_finding_seen`, newest `SEEN_KEEP` kept). `repeats` counts the
    repeated ones. Pure: nothing here knows a model or a lane."""
    seen = dict(seen or {})
    marked, repeats = [], 0
    for f in findings or []:
        h = finding_hash(f)
        item = dict(f, hash=h)
        first = seen.get(h)
        if first is not None and int(first) < int(round_no):
            item["repeat_of"] = int(first)
            repeats += 1
        else:
            seen.setdefault(h, int(round_no))
        marked.append(item)
    if len(seen) > SEEN_KEEP:
        seen = dict(sorted(seen.items(), key=lambda kv: kv[1])[-SEEN_KEEP:])
    return marked, repeats, seen


def parse_arbiter_rulings(text):
    """[{finding, upheld, why}] from the arbiter's JSON, or None when it does not validate."""
    data = _extract_json_object(text)
    if not isinstance(data, dict):
        return None
    raw = data.get("rulings")
    if not isinstance(raw, list):
        return None
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        fid = str(item.get("id") or "").strip().upper()
        finding = str(item.get("finding") or "").strip()
        if not fid and not finding:
            continue
        out.append({"id": fid[:8], "finding": finding[:200], "upheld": bool(item.get("upheld")),
                    "why": str(item.get("why") or "").strip()[:400]})
    return out


def sev_key(finding):
    """The canonical severity of a finding, whichever language it was written in."""
    return SEVERITY_ALIAS.get(str((finding or {}).get("severity") or "").strip().lower(), "minor")


def verdict_by_rule(verdict, findings):
    """The verdict actually recorded and acted on - never the model's own word.

    rig-bridge-2026-09-28-review-that-converges: pie-js-12 had 446/446 green and two MINOR-only
    findings (a PROJECT-MAP.md timestamp, partly ticked task checkboxes), yet the reviewer's own
    verdict word was `changes` - four rounds and two automatic fix rounds spent on a review the
    merge rule's own intent ("no finding above minor") already called clean. `ok` iff no finding is
    above minor; `changes` otherwise.

    Only `ok`/`changes` *with real findings* are touched, and a `diagnosis` with a blocker or major finding becomes `changes`. `no_verdict` and a finding-less or minor-only `diagnosis` pass through
    exactly as the model said them - there is nothing here to grade a "wrong diagnosis" dispute or a
    prose-only non-answer against, and guessing at either would just be a second, different guess. An
    empty findings list on `changes` also passes through unchanged, by the same reasoning: a reviewer
    that asked for changes but returned no structured finding at all gave the rule nothing to weigh -
    treating "nothing to grade" as "graded clean" would turn a real, if unstructured, objection into
    an approval.
    """
    if verdict not in (VERDICT_OK, VERDICT_CHANGES, VERDICT_DIAGNOSIS) or not findings:
        return verdict
    above_minor = any(sev_key(f) in ("blocker", "major") for f in findings)
    if verdict == VERDICT_DIAGNOSIS:
        # "the diff and the task describe different things" is the strongest `changes` there is: with a blocker or major
        # finding it goes through the fix loop (1575f99c, a1f3492c got no round); with none it stays the owner's.
        return VERDICT_CHANGES if above_minor else verdict
    return VERDICT_CHANGES if above_minor else VERDICT_OK


def parse_findings(text):
    """The review's findings as a list: level, place, what to do.

    We read the ```findings``` block, one line per finding, fields separated by `|`. The prose is left to the
    person — it answers "why", and the block answers "what to do next", and sub-tasks come out of it.
    """
    body = str(text or "")
    chunk = ""
    if "```findings" in body:
        chunk = body.split("```findings", 1)[1]
        chunk = chunk.split("```", 1)[0]
    else:
        # The model may have forgotten the fence: we take the lines that look like a finding themselves (a patch's lines are not findings).
        chunk = body.split("```patch", 1)[0]
    out = []
    for raw in chunk.splitlines():
        line = raw.strip().strip("-*• ")
        if line.count("|") < 2:
            continue
        parts = [p.strip() for p in line.split("|")]
        level = SEVERITY_ALIAS.get(parts[0].lower(), "")
        if not level:
            continue
        # `blocker|major | path:line | ...` copied from a format line that used `|` as "or": the second
        # severity word is not the place (rig-prompts-2026-10-04-review-prompts-disagree-on-what-a-finding-is).
        while len(parts) > 3 and SEVERITY_ALIAS.get(parts[1].lower()):
            parts.pop(1)
        where = parts[1]
        what = " | ".join(parts[2:]).strip()
        if not what:
            continue
        out.append({"severity": level, "where": where[:120], "what": what[:400]})
    out = out[:20]
    for number, patch in text_patches(body).items():
        if 1 <= number <= len(out):
            out[number - 1] = with_patch(out[number - 1], patch)
    return out


def text_patches(text):
    """{N: diff} from the ```patch N``` blocks a review written as text carries: finding N's suggested fix (the tool's `patch` field, as text)."""
    found = {}
    for chunk in str(text or "").split("```patch")[1:]:
        head, _, rest = chunk.partition("\n")
        number = head.strip()
        if number.isdigit():
            found.setdefault(int(number), rest.split("```", 1)[0])
    return found


def findings_text(items, levels=None):
    """The findings in the form people read in the chat."""
    rows = [f for f in (items or []) if not levels or sev_key(f) in levels]
    lines = []
    for level in SEVERITIES:
        block = [f for f in rows if sev_key(f) == level]
        if not block:
            continue
        lines.append("*%s* (%d):" % (_i18n.t(SEVERITY_HUMAN[level]), len(block)))
        for item in block:
            where = item.get("where") or ""
            lines.append("• %s%s" % ((where + " — ") if where else "", item.get("what")))
    return _common.NL.join(lines)


def strip_machine_blocks(text):
    """Remove from a review's text what is addressed to a machine: the ```state```/```findings``` blocks and

    the last "VERDICT:" line. That is a protocol, not a review, and in the chat it reads as a remark.
    """
    body = str(text or "")
    out, skipping = [], False
    for line in body.split(_common.NL):
        flat = line.strip()
        if flat.startswith("```"):
            tag = flat.strip("`").strip().lower()
            if not skipping and tag.split(" ")[0] in ("state", "findings", "patch"):
                skipping = True
                continue
            if skipping:
                skipping = False
                continue
        if skipping:
            continue
        if flat.upper().startswith(("ВЕРДИКТ:", "VERDICT:")):
            continue
        out.append(line)
    return _common.NL.join(out).strip()


# We forgive the input: the state block is written by a model, and it could have written a word, a synonym, or Ukrainian.
STATE_TOKENS = {
    "ok": VERDICT_OK, "approve": VERDICT_OK, "approved": VERDICT_OK, "приймаю": VERDICT_OK,
    "accept": VERDICT_OK, "accepted": VERDICT_OK,
    "changes": VERDICT_CHANGES, "changes_requested": VERDICT_CHANGES, "fix": VERDICT_CHANGES,
    "правки": VERDICT_CHANGES,
    "diagnosis": VERDICT_DIAGNOSIS, "reject-diagnosis": VERDICT_DIAGNOSIS,
    "wrong_diagnosis": VERDICT_DIAGNOSIS, "діагноз": VERDICT_DIAGNOSIS,
}
SEVERITIES = ("blocker", "major", "minor")
# The words a model may write in the ```findings``` block, and the records written before 2026-09-06.
# `nit` is the static reviewer's own fourth word (rig-bridge-2026-09-28-review-that-converges,
# `REVIEW_STATIC_TOOL_SPEC` below) - below `minor` by the design's own wording ("blocker|major|minor|
# nit"), and `verdict_by_rule` only ever asks "is anything above minor", so folding it into `minor`
# here is the one place that has to know the fourth word exists at all.
SEVERITY_ALIAS = {"блокер": "blocker", "важливе": "major", "дрібне": "minor",
                  "blocker": "blocker", "major": "major", "minor": "minor", "nit": "minor"}
# What the person sees in the chat. One dictionary, one place of translation.
# severity level -> the catalogue id of the word a person reads (`findings_text` renders it)
SEVERITY_HUMAN = {"blocker": "findings.severity_blocker", "major": "findings.severity_major", "minor": "findings.severity_minor"}

# the verdict word of a review round that gave none (void round)
VERDICT_NONE = "no_verdict"

__all__ = ['BLOCKING', 'IMPROVEMENT_KINDS', 'MAX_IMPROVEMENTS', 'PATCH_AUTHORS_KEY', 'PATCH_CHARS', 'MAX_EDITS', 'build_patch', 'clean_edits', 'patch_authors', 'clean_patch', 'improvement_findings', 'patch_stats', 'text_patches', 'unapplied',
           'with_patch', 'without_patch', 'HASH_WORDS', 'SEEN_KEEP', 'SEVERITIES', 'SEVERITY_ALIAS', 'SEVERITY_HUMAN', 'STATE_TOKENS', 'VERDICT_CHANGES', 'VERDICT_DIAGNOSIS', 'VERDICT_NONE', 'VERDICT_OK', '_extract_json_object', '_normalize_finding_text', 'clean_test_line', 'finding_hash', 'findings_text', 'mark_repeats', 'parse_arbiter_rulings', 'parse_findings', 'parse_state', 'parse_static_review', 'sev_key', 'strip_machine_blocks', 'verdict_by_rule']
