"""`rigcore.gate.hygiene` - the hygiene gate: a branch's whole diff against its base, checked for
junk (generated files, secrets, mass deletes) at a room's ending, no model call (design section
4.2 - the first contended module, moved right after `common`). Not the notice gate (`gate_row`,
`gate_quiet`, `gate_flush`, ...), which despite the name is a different thing entirely and has not
moved yet - see the design's own section 1.1 warning."""
import calendar
import fnmatch
import json
import re
import shlex
from datetime import datetime

from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.i18n as _i18n
import rigcore.common.prompts as _prompts
import rigcore.common.settings as _settings
from rigcore import canvas as _canvas
from rigcore import records as _records
from rigcore import notify as _notify
from rigcore import git as _git
from rigcore import room as _room
import rigcore.gate.check as _check


# The generated-file notion of canvas-workspace/deny-generated-reads.py (`why_generated`), restated
# here because that hook is a stand-alone script the host cannot import: keep the two in step.
GENERATED_NAMES = ("_ide_helper*.php", ".phpstorm.meta.php", "*.min.js", "*.min.css")
GENERATED_DIRS = ("dist", "build", "vendor", "node_modules")


def path_is_generated(path, readignore=()):
    """Whether a repo-relative path is a built or vendored file: the read hook's builtin names and
    directories, any `examples/*.js` bundle, or a line of the project's `.freellm/readignore`."""
    parts = [p for p in str(path).replace("\\", "/").split("/") if p]
    base = parts[-1] if parts else ""
    if any(fnmatch.fnmatch(base, pat) for pat in GENERATED_NAMES):
        return True
    if any(d in parts[:-1] for d in GENERATED_DIRS):
        return True
    if base.endswith(".js") and "examples" in parts[:-1]:
        return True
    rel = "/".join(parts)
    for pat in (readignore or ()):
        if pat.endswith("/"):
            if rel.startswith(pat) or ("/" + pat) in ("/" + rel):
                return True
        elif fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(base, pat):
            return True
    return False


_C_ESCAPES = {"n": 10, "t": 9, '"': 34, "\\": 92, "a": 7, "b": 8, "f": 12, "r": 13, "v": 11}


def unquote_path(path):
    """A path as git prints it when it holds a non-ASCII or special character - in double quotes, octal bytes - back to the real name.
    A plain path comes back unchanged. Without this a junk file in `test-results/<non-ASCII name>/` is `"test-results/...` to the matcher:
    the directory part never matches `test-results/`, so the rig neither cleaned it nor recognised it (a1f3492c, 2026-10-10)."""
    path = str(path or "")
    if len(path) < 2 or path[0] != '"' or path[-1] != '"':
        return path
    body, out, i = path[1:-1], bytearray(), 0
    while i < len(body):
        c = body[i]
        if c != "\\" or i + 1 >= len(body):
            out += c.encode("utf-8")
            i += 1
            continue
        n = body[i + 1]
        if n in "01234567":
            j = i + 1
            while j < len(body) and j < i + 4 and body[j] in "01234567":
                j += 1
            out.append(int(body[i + 1:j], 8) & 255)
            i = j
        else:
            out.append(_C_ESCAPES.get(n, ord(n) if ord(n) < 128 else 63))
            i += 2
    return out.decode("utf-8", "replace")


def where_path(where):
    """The file part of a finding's `where` (`path:line`, `path:12-30`)."""
    return re.sub(r":\d+(-\d+)?$", "", str(where or "").strip())


def drop_junk_findings(findings, lines):
    """(kept, dropped): `findings` split by whether the finding names a path the hygiene junk set covers. Hygiene owns those - it removes
    the file, or holds the merge and tells the author once (`hygiene_auto_fix`) - so a review round is never spent on them."""
    kept, dropped = [], []
    for f in findings or []:
        path = where_path((f or {}).get("where"))
        (dropped if path and not is_plan_path(path) and path_is_junk(path, lines) else kept).append(f)
    return kept, dropped


def path_is_junk(path, lines):
    """Whether a repo-relative path matches the hygiene junk set (`git.hygiene_junk_lines`),
    gitignore-style: a trailing slash is a directory, no slash matches a basename at any depth."""
    parts = [p for p in str(path).replace("\\", "/").split("/") if p]
    base = parts[-1] if parts else ""
    rel = "/".join(parts)
    for pat in (lines or ()):
        if not pat or pat.startswith("!"):
            continue
        if pat.endswith("/"):
            if pat[:-1] in parts[:-1] or ("/" in pat[:-1] and ("/" + pat) in ("/" + rel)):      # a directory path (`.freellm/obs/`) anywhere in the path
                return True
        elif "/" in pat:
            if fnmatch.fnmatch(rel, pat):
                return True
        elif fnmatch.fnmatch(base, pat):
            return True
    return False


# a-branch-carries-junk-and-nobody-checks (rig-bridge-2026-09-27) -----------------------------------
# Layer 1 above (`junk_pathspecs`) keeps the fixed set out of a commit the bridge makes itself. This is
# layer 2: the branch's whole diff against its base, at the room's ending, no model call - because a
# commit made any other way (a rebase, a merge from elsewhere, a room whose deny-git-writes hook was
# bypassed) never goes through `git_commit_task` at all, and until now nothing after it ever looked.
# Seen live: five 600 MB `core.*` files in pie-js-12's tree; `screenshot.png`, `PLAN-phase1.md` and
# `CREDITS.md` at its root; pie-js-18's branch deleting 17,315 lines of asset packs and examples that
# only the LLM reviewer caught, after 4 rounds.
# A branch that edits what MEASURES it can loosen its own gate: the project's `.freellm/` rules (readignore, toolchain,
# hygiene, ...), a test runner's config, or the `scripts` a `package.json` runs. The gate reads all of those from the BASE
# (never from the branch); a diff that touches them is also flagged, for the reviewer and the owner, as an advisory finding
# (`ADVISORY_KINDS`): it never blocks the merge by itself and the room is never told to undo it - a person looks.
ADVISORY_KINDS = ("gate_config", "big_file", "main_litter")
GATE_CONFIG_NAMES = ("phpunit.xml*", "vitest.config.*", "vitest.workspace.*", "jest.config.*", "playwright.config.*", "analysis_options.yaml",
                     "dart_test.yaml")


def split_findings(findings):
    """(blocking, advisory): what blocks a merge and gets handed back to the room, and what is only flagged."""
    blocking = [f for f in (findings or []) if (f or {}).get("kind") not in ADVISORY_KINDS]
    return blocking, [f for f in (findings or []) if (f or {}).get("kind") in ADVISORY_KINDS]


def gate_config_findings(project, status_map, pkg_text=""):
    """Advisory findings for a diff that touches what the gate measures with. `status_map`: path -> A/M/D of the diff;
    `pkg_text`: the diff's added/modified `package.json` files as `@@FILE <path>`, the base's text, `@@BRANCH`, the branch's
    text (what `hygiene_scan_project` reads). A `package.json` is flagged only when its `scripts` differ (or the branch's
    cannot be read: unknown is not clean)."""
    found = []
    for path, status in sorted(status_map.items()):
        parts = path.replace("\\", "/").split("/")
        if ".freellm" in parts[:-1]:
            what = _i18n.t("gate.hygiene.gate_rules_changed")
        elif any(fnmatch.fnmatch(parts[-1], pat) for pat in GATE_CONFIG_NAMES):
            what = _i18n.t("gate.hygiene.test_config_changed")
        else:
            continue
        found.append({"project": project, "path": path, "kind": "gate_config", "status": status, "what": what})
    for chunk in str(pkg_text or "").split("@@FILE ")[1:]:
        path, _sep, body = chunk.partition("\n")
        before, _sep, after = body.partition("\n@@BRANCH\n")
        try:
            was = (json.loads(before).get("scripts") if before.strip() else None) or {}
        except (ValueError, AttributeError):
            was = {}
        try:
            now = (json.loads(after).get("scripts") or {}) if after.strip() else {}
            changed = now != was
        except (ValueError, AttributeError):
            changed = True
        if changed:
            found.append({"project": project, "path": path.strip(), "kind": "gate_config", "status": status_map.get(path.strip(), "M"),
                          "what": _i18n.t("gate.hygiene.scripts_changed")})
    return found


def big_file_limit():
    """The line count past which a source file the branch grew is flagged (setting `hygiene.big_file_lines`; 0 = off)."""
    try:
        return int(_settings.get("hygiene.big_file_lines"))
    except (KeyError, TypeError, ValueError):
        return BIG_FILE_LINES


def big_file_pattern():
    """The extended regex of the source extensions a size check looks at: code, not prose, styles or data."""
    return "(%s)$" % "|".join(re.escape(e) for e in SOURCE_EXTS if e not in BIG_FILE_SKIP_EXTS)


def big_file_findings(project, limit, status_map, grew, sizes_text, readignore_text=""):
    """Advisory findings, one per source file the branch added or grew that now has more than `limit` lines. `sizes_text` is the scan's
    `<lines><TAB><path>` rows, already limited to files over it; a generated or vendored path (`path_is_generated`, with the project's
    own `.freellm/readignore`) is skipped, and so is a file over the limit the branch only shortened or left the size of. A warning, never
    a block: a small model reads a file this size badly (rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context)."""
    ignore = [ln.strip() for ln in str(readignore_text or "").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    found = []
    for line in str(sizes_text or "").splitlines():
        count, _tab, raw = line.partition("\t")
        path = unquote_path(raw.strip())
        if not path or not count.strip().isdigit() or is_plan_path(path) or path_is_generated(path, ignore):
            continue
        status = status_map.get(path, "")
        if status != "A" and not grew.get(path):
            continue
        found.append({"project": project, "path": path, "kind": "big_file", "status": status, "lines": int(count),
                      "what": _i18n.t("gate.hygiene.big_file", n=int(count), limit=limit,
                                      how=_i18n.t("gate.hygiene.big_file_new" if status == "A" else "gate.hygiene.big_file_grown"))})
    return sorted(found, key=lambda f: -f["lines"])


# Where canvas-workspace/gitleaks-into-sandbox puts the binary, as agent-canvas sees it; RIG_GITLEAKS overrides it (tests).
GITLEAKS = "/opt/rig-tools/gitleaks"


def secret_findings(project, text):
    """(findings, trouble) from the scan's SECRETS section: one blocking `secret` per gitleaks hit, never carrying the value
    (`--redact`, and only the rule, the commit, the file and the line are kept). A scan that could not run is not a clean branch
    but not a finding either: `trouble` says why, for the log."""
    raw = str(text or "").strip()
    if raw == "NO_SCANNER":
        return [], "no gitleaks at %s: the branch's commits were not scanned for secrets" % GITLEAKS
    if "SCAN_FAILED" in raw or not raw:
        return [], "gitleaks failed: the branch's commits were not scanned for secrets"
    try:
        hits = json.loads(raw)
    except ValueError:
        return [], "gitleaks answered no JSON: the branch's commits were not scanned for secrets"
    found, seen = [], set()
    for hit in hits if isinstance(hits, list) else []:
        path, rule, line = str(hit.get("File") or ""), str(hit.get("RuleID") or "?"), int(hit.get("StartLine") or 0)
        if (path, rule, line) in seen:
            continue
        seen.add((path, rule, line))
        found.append({"project": project, "path": path, "kind": "secret", "line": line,
                      "what": _i18n.t("gate.hygiene.secret", rule=rule, line=line)})
    return found, ""


def big_file_note(findings, shown=6):
    """The card's lines for the `big_file` findings: a heading that says it blocks nothing, the biggest `shown` files, the rest counted."""
    items = [f for f in (findings or []) if f.get("kind") == "big_file"]
    if not items:
        return ""
    text = hygiene_findings_text(items[:shown])
    if len(items) > shown:
        text += _i18n.t("gate.hygiene.and_more", n=len(items) - shown)
    return _common.NL.join((_i18n.t("gate.hygiene.big_file_head"), text))


def is_plan_path(path):
    """A room's plan file where the skill and every hint tell it to keep one - the plan dir, and the legacy one the branch
    kept before the move (`prompts.is_plan_dir`): never junk. rig-prompts-2026-10-04-fix-texts-order-git-writes-the-hook-refuses."""
    rel = "/".join(p for p in str(path or "").replace("\\", "/").split("/") if p)
    return _prompts.is_plan_dir(rel)


def hygiene_scan_project(cid, project, branch):
    """One project's slice of the ending hygiene check: (findings, error-or-None).

    One shell round-trip does all of it:
      - `diff --name-status` for which paths were added, modified or deleted;
      - `diff --numstat`, with a binary row's actual size read via `cat-file -s` in the same pass
        (numstat itself only ever says `-` for a binary's line counts);
      - the added-or-modified paths piped through `git check-ignore --no-index`, with a temporary
        `core.excludesFile` built from `hygiene_junk_lines()` - the fixed set and the base's own
        `.gitignore` are both consulted by that single call, so "matches the junk set" and "the base
        already ignores it" come out as the one finding the acceptance groups them as.
    Root is the canonical checkout (stands on the base branch): its `.gitignore` is the base's, and it
    holds the same refs as the room's own tree, so `cat-file` reads the branch's blobs without needing
    it checked out anywhere.
    """
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    patfile_body = _common.NL.join(_git.hygiene_junk_lines(project=project, cid=cid))
    # Plain token substitution, not `%`-formatting: the script itself is full of literal `%s` (the
    # `printf` calls) and `$VAR` (shell), and stacking those against Python's own `%`/`.format()` is
    # exactly the kind of double-templating that silently eats one side's placeholders.
    template = (
        'PATFILE=$(mktemp); cat > "$PATFILE" <<\'HYGIENE_PATTERNS_EOF\'\n'
        '@PATFILE_BODY@\n'
        'HYGIENE_PATTERNS_EOF\n'
        'echo ===STATUS===; '
        # @RANGE@ is `git.diff_range()`: the merge-base form (base...branch), what the branch itself
        # changed. The two-dot form this used to carry compared trees, so a base that had moved on
        # showed as "junk added"/"files deleted" by the branch (research 2026-10-04).
        # @ROOT@ and @BRANCH@ are always double-quoted once substituted in: an unquoted `-C @ROOT@`
        # is fine on every Linux project path seen so far, but a Windows-style root (backslash
        # separators, as a test harness running on Windows produces) is exactly the kind of value an
        # unquoted shell word mangles - bash strips a backslash before a non-special character outside
        # quotes, so `C:\Users\x` becomes `C:Usersx` and every `-C` below silently opens nothing,
        # falling through to empty output rather than an error. Quoting costs nothing on the paths that
        # already worked and fixes the ones that did not (measured on Windows, 2026-09-27).
        'git -C "@ROOT@" diff --no-renames --name-status @RANGE@ 2>/dev/null; '
        'echo ===NUMSTAT===; '
        'git -C "@ROOT@" diff --no-renames --numstat @RANGE@ 2>/dev/null | '
        'while IFS=$\'\\t\' read -r a r p; do '
        'if [ "$a" = "-" ] && [ "$r" = "-" ]; then '
        'sz=$(git -C "@ROOT@" cat-file -s "@BRANCH@:$p" 2>/dev/null); '
        'printf "BIN\\t%s\\t%s\\n" "${sz:-0}" "$p"; '
        'else printf "TXT\\t%s\\t%s\\t%s\\n" "$a" "$r" "$p"; fi; done; '
        'echo ===IGNORED===; '
        'git -C "@ROOT@" diff --no-renames --name-only --diff-filter=AM @RANGE@ 2>/dev/null | '
        'git -C "@ROOT@" -c core.excludesFile="$PATFILE" check-ignore --no-index --stdin 2>/dev/null; '
        'echo ===SIZES===; @SIZES@'
        'echo ===READIGNORE===; git -C "@ROOT@" show "$BASE:.freellm/readignore" 2>/dev/null; '
        'echo ===PKG===; '
        # the base's and the branch's text of every package.json the diff adds or edits, for the `scripts` comparison
        'git -C "@ROOT@" diff --no-renames --name-only --diff-filter=AM @RANGE@ 2>/dev/null | grep -E "(^|/)package[.]json$" | '
        'while read -r p; do echo "@@FILE $p"; git -C "@ROOT@" show "$BASE:$p" 2>/dev/null; echo; echo "@@BRANCH"; '
        'git -C "@ROOT@" show "@BRANCH@:$p" 2>/dev/null; echo; done; '
        # the files the branch deleted that its own .gitignore newly ignores: the rig's commit took them out of the index on purpose
        # (`git.untrack_newly_ignored_cmd`, the same predicate `git.NEWLY_IGNORED_FN`), which is not a mass deletion
        'echo ===NEWIGN===; MB=$(git -C "@ROOT@" merge-base "@BRANCH@" "$BASE" 2>/dev/null); '
        'if [ -n "$MB" ]; then IGT=$(rig_ref_ignores "@ROOT@" "@BRANCH@"); '
        'git -C "@ROOT@" diff --no-renames --name-only --diff-filter=D @RANGE@ 2>/dev/null | '
        'rig_newly_ignored "$(git -C "@ROOT@" rev-parse --absolute-git-dir)" "$IGT" "$MB"; rm -rf "$IGT"; fi; '
        # gitleaks over what the merge lands (rig-gate-2026-10-31-a-branch-is-merged-without-a-secret-scan): a task merges as one squashed
        # commit (`merge.squash`), so the scan reads one unreferenced commit of the branch's tree on the merge-base - a key added and removed
        # again inside the branch never lands. The root stands on the base: its .gitleaks.toml/.gitleaksignore are the base's.
        'echo ===SECRETS===; GLK="${RIG_GITLEAKS:-@GITLEAKS@}"; if [ ! -x "$GLK" ]; then echo NO_SCANNER; '
        'elif SQ=$(git -C "@ROOT@" -c user.name=rig -c user.email=rig@free-llm.local commit-tree "@BRANCH@^{tree}" -p "$MB" '
        '-m "hygiene: the branch as its merge lands" 2>/dev/null) && [ -n "$MB" ]; then '
        '"$GLK" git "@ROOT@" --log-opts="-1 $SQ" -i "@ROOT@" --redact --no-banner --log-level error --exit-code 0 '
        '-f json -r - 2>/dev/null || echo SCAN_FAILED; else echo SCAN_FAILED; fi; '
        'echo ===END===; rm -f "$PATFILE"'
    )
    limit = big_file_limit()
    sizes_cmd = ""
    if limit > 0:                      # the line count of each added/edited source file at the branch's head, only those over the limit
        sizes_cmd = ('git -C "@ROOT@" diff --no-renames --name-only --diff-filter=AM @RANGE@ 2>/dev/null | grep -E "%s" | head -400 | '
                     'while IFS= read -r p; do n=$(git -C "@ROOT@" show "@BRANCH@:$p" 2>/dev/null | wc -l); '
                     '[ "${n:-0}" -gt %d ] && printf "%%s\\t%%s\\n" "$n" "$p"; done; ' % (big_file_pattern(), limit))
    template = template.replace("@SIZES@", sizes_cmd)
    template = template.replace('git -C "@ROOT@"', 'git -C "@ROOT@" -c core.quotepath=false')   # names stay names; `unquote_path` covers the rest
    body = (template.replace("@PATFILE_BODY@", patfile_body)
                    .replace("@GITLEAKS@", GITLEAKS)
                    .replace("@RANGE@", _git.diff_range("@BRANCH@"))
                    .replace("@ROOT@", root)
                    .replace("@BRANCH@", branch))
    script = _git.base_branch_cmd(root) + _git.NEWLY_IGNORED_FN + body
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 150}) or {}
    except Exception as e:                                        # noqa: BLE001
        return [], "%s: could not read the hygiene diff (%s)" % (project, str(e)[:80])
    text = str(out.get("stdout") or "")
    markers = ("===STATUS===", "===NUMSTAT===", "===IGNORED===", "===SIZES===", "===READIGNORE===", "===PKG===", "===NEWIGN===", "===SECRETS===",
               "===END===")
    sections = {}
    for i, mark in enumerate(markers[:-1]):
        start = text.find(mark)
        if start < 0:
            continue
        start += len(mark)
        end = text.find(markers[i + 1], start)
        sections[mark] = text[start:end if end >= 0 else None]

    status_map = {}
    for line in sections.get("===STATUS===", "").splitlines():
        bits = line.split("\t")
        if len(bits) < 2:
            continue
        status_map[unquote_path(bits[-1])] = bits[0][:1]
    # A removal the rig's commit made because the branch's .gitignore newly ignores the file is not a deletion of work (2026-10-28, cdec7488:
    # pie-js-untrack-example-bundles was refused as "mass deletion: 1" for the 7 bundles its own task untracked).
    for line in sections.get("===NEWIGN===", "").splitlines():
        path = unquote_path(line.strip())
        if status_map.get(path) == "D":
            status_map[path] = UNTRACKED_ON_PURPOSE

    # Counted, not just seen: a lone incidental edit beside a directory otherwise being gutted must
    # not read as "the branch touches this directory too" - measured live against pie-js-18's real
    # branch (rig-bridge-2026-09-27), whose one changed `packages/core/tsconfig.json` sat right next
    # to the 42 files it deleted from that same top-level `packages/` directory. A directory is
    # "touched" for this purpose only when the branch's own additions/edits there are at least as many
    # as what it deleted - a real rework, not a token change beside a wholesale removal.
    touched_counts = {}
    deleted = {}                                                  # top dir -> {"files": n, "lines": n}
    binaries = []
    grew = {}                                                     # path -> whether the branch added more lines than it removed
    for line in sections.get("===NUMSTAT===", "").splitlines():
        bits = line.split("\t")
        if not bits:
            continue
        top_dir = None
        if bits[0] == "BIN" and len(bits) >= 3:
            size = int(bits[1]) if bits[1].isdigit() else 0
            path = unquote_path(bits[2])
            top_dir = path.split("/", 1)[0]
            status = status_map.get(path, "")
            if status == "D":
                entry = deleted.setdefault(top_dir, {"files": 0, "lines": 0})
                entry["files"] += 1
            elif status in ("A", "M") and size > HYGIENE_BINARY_CAP:
                binaries.append((path, size))
            if status in ("A", "M"):
                touched_counts[top_dir] = touched_counts.get(top_dir, 0) + 1
        elif bits[0] == "TXT" and len(bits) >= 4:
            removed = int(bits[2]) if bits[2].isdigit() else 0
            path = unquote_path(bits[3])
            grew[path] = (int(bits[1]) if bits[1].isdigit() else 0) > removed
            top_dir = path.split("/", 1)[0]
            status = status_map.get(path, "")
            if status == "D":
                entry = deleted.setdefault(top_dir, {"files": 0, "lines": 0})
                entry["files"] += 1
                entry["lines"] += removed
            elif status in ("A", "M"):
                touched_counts[top_dir] = touched_counts.get(top_dir, 0) + 1

    findings = []
    ignored_paths = set()
    for line in sections.get("===IGNORED===", "").splitlines():
        path = unquote_path(line.strip())
        if not path or is_plan_path(path):
            continue
        ignored_paths.add(path)
        findings.append({"project": project, "path": path, "kind": "junk", "status": status_map.get(path, ""),
                         "what": _i18n.t("gate.hygiene.junk_added")})
    for path, size in binaries:
        findings.append({"project": project, "path": path, "kind": "binary",
                         "what": _i18n.t("gate.hygiene.binary", mb="%.1f" % (size / 1048576.0))})
    for top_dir, entry in sorted(deleted.items()):
        if touched_counts.get(top_dir, 0) >= entry["files"]:
            continue                        # a real rework of this directory, not a token edit beside it
        if entry["files"] > HYGIENE_MASS_DELETE_FILES or entry["lines"] > HYGIENE_MASS_DELETE_LINES:
            findings.append({"project": project, "path": top_dir, "kind": "mass_delete",
                             "what": _i18n.t("gate.hygiene.mass_delete", files=entry["files"], lines=entry["lines"])})
    # "new files at the project root that are not config the project already has a pattern for" -
    # screenshot.png, PLAN-phase1.md, CREDITS.md at pie-js-12's root matched none of the junk set nor
    # any project .gitignore, and nothing before this named them either.
    task_named = {name for name in _git.HYGIENE_TASK_AWARE if _git.hygiene_task_names_file(cid, name)}
    own_files = task_own_files(cid)
    for path, status in status_map.items():
        if status != "A" or "/" in path or path in ignored_paths or path in task_named:
            continue
        if path in root_declared(own_files):
            continue                        # the task's own `files:`/`new_files:` - its deliverable, not an unknown file
        if any(fnmatch.fnmatch(path, pat) for pat in HYGIENE_ROOT_CONFIG_ALLOW):
            continue
        findings.append({"project": project, "path": path, "kind": "root_file",
                         "what": _i18n.t("gate.hygiene.root_file")})
    findings.extend(gate_config_findings(project, status_map, sections.get("===PKG===", "")))
    findings.extend(big_file_findings(project, limit, status_map, grew, sections.get("===SIZES===", ""), sections.get("===READIGNORE===", "")))
    if "===SECRETS===" in sections:
        found, trouble = secret_findings(project, sections["===SECRETS==="])
        findings.extend(found)
        if trouble:
            _common.log("hygiene:", "%s: %s" % (project, trouble))
    return findings, None


def created_epoch(stamp):
    """Epoch seconds of a record's ISO `created` stamp (`2026-11-25T10:00:00.123Z`), 0 when it cannot be read."""
    try:
        return int(calendar.timegm(datetime.strptime(str(stamp or "")[:19], "%Y-%m-%dT%H:%M:%S").timetuple()))
    except ValueError:
        return 0


def main_litter_parse(text, since, allowed=()):
    """The root-level names in `text` (`<mtime>` TAB `<name>` lines: the untracked files of a project's main checkout) that appeared at or after `since`
    (epoch seconds), are not among `allowed` (a task's own declared files) and are not a known root config (`HYGIENE_ROOT_CONFIG_ALLOW`): sorted names.
    A file older than `since` was there before the room and is never listed; a name with a `/` is not a root file."""
    out = set()
    for line in str(text or "").splitlines():
        bits = line.split("\t", 1)
        if len(bits) != 2 or not bits[0].strip().isdigit():
            continue
        name = unquote_path(bits[1].strip())
        if not name or "/" in name or int(bits[0]) < int(since) or name in allowed:
            continue
        if any(fnmatch.fnmatch(name, pat) for pat in HYGIENE_ROOT_CONFIG_ALLOW):
            continue
        out.add(name)
    return sorted(out)


MAIN_LITTER_CMD = ('cd "%s" 2>/dev/null && git -c core.quotepath=false ls-files --others --exclude-standard 2>/dev/null | grep -v / | '
                   'while IFS= read -r f; do m=$(stat -c %%Y -- "$f" 2>/dev/null) && printf "%%s\\t%%s\\n" "$m" "$f"; done')


def main_litter_findings(cid, row, projects):
    """Report-only (audit 2026-11-25, rule 2): new untracked files at the root of each project's MAIN checkout that appeared since the room was created -
    a plan or a note written straight into the main checkout, not on the room's branch, so the branch diff never sees it. Advisory (`ADVISORY_KINDS`):
    never blocks, never deletes, and says "appeared while the room ran", not that the room wrote it. A file older than the room is not listed."""
    since = created_epoch((row or {}).get("created"))
    if not since:
        return []
    allowed = root_declared(task_own_files(cid))
    findings = []
    for project in projects or []:
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": MAIN_LITTER_CMD % ("%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)),
                                                                 "timeout": 60}) or {}
        except Exception as e:                                    # noqa: BLE001
            _common.log("hygiene:", "%s: could not read the main checkout (%s)" % (project, str(e)[:80]))
            continue
        for name in main_litter_parse(out.get("stdout"), since, allowed):
            findings.append({"project": project, "path": name, "kind": "main_litter", "what": _i18n.t("gate.hygiene.main_litter")})
    return findings


def task_own_files(cid):
    """The paths the room's task file declares (`files:` and `new_files:`): a file the task itself creates is never an
    "unknown file in the root" (vbb-10 s2, eslint-suppressions.json). The one place of that allow-list; [] for a chat task."""
    if not cid:
        return []
    try:
        facts = _check.task_facts(cid) or {}
    except Exception:                                             # noqa: BLE001
        return []
    return list(facts.get("files") or []) + list(facts.get("new_files") or [])


def root_declared(declared):
    """The root-level file names among a task's declared paths: an entry with no `/` after a leading `./` is dropped, taken exactly. A path in a directory
    (`src/config/settings.json`), a glob (`*`, `*.md`), a parent (`../.env`) and an absolute path (`/abs/.env`) never exempt a stray file at the root."""
    out = set()
    for entry in declared or []:
        name = str(entry or "").strip().replace("\\", "/")
        name = name[2:] if name.startswith("./") else name
        if name and "/" not in name and name not in (".", "..") and not any(ch in name for ch in "*?["):
            out.add(name)
    return out


def hygiene_summary_line(findings):
    """One line for a card or a log: how many of each kind."""
    if not findings:
        return _i18n.t("gate.hygiene.clean_nothing_extra")
    by_kind = {}
    for f in findings:
        k = (f or {}).get("kind") or "?"
        by_kind[k] = by_kind.get(k, 0) + 1
    labels = {"junk": _i18n.t("gate.hygiene.kind_junk"), "binary": _i18n.t("gate.hygiene.kind_binary"),
              "mass_delete": _i18n.t("gate.hygiene.kind_mass_delete"),
              "root_file": _i18n.t("gate.hygiene.kind_root_file"), "gate_config": _i18n.t("gate.hygiene.kind_gate_config"),
              "big_file": _i18n.t("gate.hygiene.kind_big_file"), "main_litter": _i18n.t("gate.hygiene.kind_main_litter"), "secret": _i18n.t("gate.hygiene.kind_secret")}
    parts = ["%s: %d" % (labels.get(k, k), n) for k, n in by_kind.items()]
    return "; ".join(parts)


def hygiene_findings_text(findings):
    """The findings in the form people read in the chat or the card."""
    lines = []
    for f in (findings or []):
        where = "%s/%s" % (f.get("project"), f.get("path")) if f.get("path") else f.get("project")
        lines.append("• %s — %s" % (where, f.get("what")))
    return _common.NL.join(lines)


def hygiene_card_publish(cid, findings, line):
    """The room's card record, the way the panel already reads it (`/api/card`): a `hygiene` key
    beside `preview`/`checks`, so a browser card can show "junk in the branch" from the same file without
    this bridge knowing anything about how it renders."""
    def change(store):
        store["hygiene"] = {
            "ok": not split_findings(findings)[0], "line": line,
            "items": [{"project": f.get("project"), "path": f.get("path"),
                      "kind": f.get("kind"), "what": f.get("what")} for f in (findings or [])],
        }
    try:
        _records.card_update(cid, change)
    except Exception as e:                                        # noqa: BLE001
        _common.log("hygiene:", "%s: could not update the card: %s" % (str(cid)[:8], str(e)[:80]))


def _scan_all(cid, projects, branch):
    findings = []
    for project in projects:
        got, err = hygiene_scan_project(cid, project, branch)
        findings.extend(got or [])
        if err:
            _common.log("hygiene:", err)
    return findings


# Extensions of files that are somebody's work: a path only the project's .gitignore (not the junk list) calls junk is
# never removed when it looks like source - the finding stays and the room is asked.
SOURCE_EXTS = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".php", ".go", ".rs", ".java", ".kt", ".c", ".cc",
               ".cpp", ".h", ".hpp", ".cs", ".rb", ".vue", ".svelte", ".sh", ".sql", ".css", ".scss", ".html", ".md")


BIG_FILE_LINES = 600                                             # the default of `hygiene.big_file_lines`
BIG_FILE_SKIP_EXTS = (".md", ".html", ".css", ".scss", ".sql")   # SOURCE_EXTS that are not code a model reads by outline


def autoclean_on(project):
    """Whether the rig may clean this project's branches: the rig-wide setting, then the project's own opt-out."""
    if not _settings.get("hygiene.autoclean"):
        return False
    return _git.hygiene_project_setting(project, "hygiene_autoclean") is not False


def clean_candidates(findings, lines):
    """The junk findings safe to remove: added by the branch (absent from its merge-base), or tracked artefacts it only edited (restored), not a room's plan, and
    either matching the junk list or, when only the project's .gitignore names it, not a source file."""
    out = []
    for f in findings or []:
        path = str(f.get("path") or "")
        if f.get("kind") != "junk" or not path or is_plan_path(path):
            continue
        if f.get("status") == "A" and (path_is_junk(path, lines) or not path.lower().endswith(SOURCE_EXTS)):
            out.append(path)
        elif f.get("status") == "M" and path_is_junk(path, lines) and not path.lower().endswith(SOURCE_EXTS):
            out.append(path)                      # a tracked artefact the branch edited: restored to the base's content
    return out


def _clean_script(root, branch, paths, patterns):
    """Shell that runs in the room's own tree: stand-on-branch and nothing-staged guards, `git rm --cached` of every
    path the base does not have (one it has goes back to its merge-base content), the missing ignore rules appended, one commit. Prints GONE:/FAIL:/HEAD: lines."""
    q = shlex.quote
    body = ['R=%s' % q(root), 'cd "$R" || exit 3',
            '[ "$(git branch --show-current)" = %s ] || { echo SKIP:branch; exit 0; }' % q(branch),
            'git diff --cached --quiet || { echo SKIP:staged; exit 0; }']
    for p in paths:
        # a path the base has is a tracked artefact the branch only edited: it goes back to the base's content
        body.append('if git cat-file -e "$BASE:"%s 2>/dev/null; then '
                    'if git checkout -q "$(git merge-base "$BASE" HEAD)" -- %s 2>/dev/null; then echo %s; else echo %s; fi; '
                    'elif git rm -q --cached -- %s 2>/dev/null; then echo %s; else echo %s; fi'
                    % (q(p), q(p), q('GONE:' + p), q('FAIL:' + p), q(p), q('GONE:' + p), q('FAIL:' + p)))
    for p, pat in patterns.items():
        body.append('if [ -z "$(git ls-files -- %s)" ] && ! git check-ignore -q -- %s; then '
                    '{ [ ! -s .gitignore ] || [ -z "$(tail -c1 .gitignore)" ] || echo >> .gitignore; '
                    'grep -qxF -- %s .gitignore 2>/dev/null || { echo %s >> .gitignore; echo %s; }; }; fi'
                    % (q(p), q(p), q(pat), q(pat), q('IGNORE:' + pat)))
    body.append('git add -- .gitignore 2>/dev/null; git diff --cached --quiet && exit 0')
    body.append('git -c user.name=rig -c user.email=rig@local commit -q -m %s && echo HEAD:$(git rev-parse --short HEAD)'
                % q("hygiene: remove junk"))
    return _git.base_branch_cmd(root) + "\n".join(body) + "\n"


def _rebind_approval(cid, before, project):
    """The rig's own clean-up commit only takes junk off the branch, so a review that approved the head before it still
    approves the head after it: without this the clean-up would make the approval stale ("a new review is needed") and a
    reviewed room would wait for a second review of a diff that got smaller."""
    after = str(_git.branch_head(cid, project, fresh=True) or "")
    if not before or not after or before == after:
        return
    row = _records.recall_goal(cid) or {}
    if row.get("review_ok") and row.get("review_ok_head") == before:
        row["review_ok_head"] = after
        _records.save_goal(cid, row)


def hygiene_clean_branch(cid, row, project, findings):
    """Take the junk the branch committed off the branch: a rig commit "hygiene: remove junk" in the room's own tree,
    then the missing ignore rules in the same commit. Never the owner's main checkout (a room without a tree of its
    own is skipped), never a file the base has, never a source file only the .gitignore names. Returns the removed
    paths (empty when nothing was done). A Ukrainian note goes on the card."""
    branch = (row or {}).get("branch")
    if not branch or not autoclean_on(project):
        return []
    lines = _git.hygiene_junk_lines(project=project, cid=cid)
    paths = clean_candidates(findings, lines)
    if not paths:
        return []
    root = _records.task_root(cid, project)
    if str(root).rstrip("/") == ("%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)).rstrip("/") or _git.is_project_root(root):
        _common.log("hygiene:", "%s: the room has no tree of its own - not cleaning" % project)
        return []
    patterns = {}
    if _git.hygiene_project_setting(project, "hygiene_gitignore") is not False:
        for p in paths:
            hit = next((l for l in lines if l and not l.startswith("!") and path_is_junk(p, [l])), None)
            if hit:
                patterns[p] = hit
    before = str(_git.branch_head(cid, project, fresh=True) or "")
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                              {"command": _clean_script(root, branch, paths, patterns), "timeout": 180}) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("hygiene:", "%s: could not clean the branch (%s)" % (project, str(e)[:80]))
        return []
    text = str(out.get("stdout") or "")
    gone = [l[5:] for l in text.splitlines() if l.startswith("GONE:")]
    added = sorted({l[7:] for l in text.splitlines() if l.startswith("IGNORE:")})
    if not gone or not any(l.startswith("HEAD:") for l in text.splitlines()):
        return []
    _rebind_approval(cid, before, project)
    note = _i18n.t("gate.hygiene.cleaned", n=len(gone), files=", ".join(gone[:8]) + (
        _i18n.t("gate.hygiene.and_more", n=len(gone) - 8) if len(gone) > 8 else ""))
    if added:
        note += _i18n.t("gate.hygiene.gitignore_added", files=", ".join(added))
    try:
        _notify.card_note(cid, note)
    except Exception as e:                                        # noqa: BLE001
        _common.log("hygiene:", "could not notify the card: %s" % str(e)[:80])
    _common.log("hygiene:", "%s: %s removed from the branch: %s" % (str(cid)[:8], project, ", ".join(gone[:5])))
    return gone


CLEAN_TRIES = 3                   # passes that retry a clean-up the room skipped before the finding stands


def hygiene_check(cid):
    """Compute (or reuse) the branch's hygiene findings against its base - one measurement per branch
    head, no model call, cached on the goal record exactly the way `gate_run` caches its own test
    result, so a steady branch is not re-diffed every few minutes. Returns (findings, summary_line).
    """
    row = _records.recall_goal(cid) or {}
    projects = _records.row_projects(row)
    branch = row.get("branch")
    if not projects or not branch:
        return [], ""
    head_now = ""
    try:
        head_now = str(_git.branch_head(cid, projects[0]) or "")
    except Exception:                                             # noqa: BLE001
        head_now = ""
    # a blocking record from older gate rules, or one whose clean-up was skipped, is measured again (a few tries)
    again = bool(split_findings(row.get("hygiene_findings"))[0]) and (
        row.get("hygiene_rules") != _config.GATE_RULES or int(row.get("hygiene_clean_tries") or 0) < CLEAN_TRIES)
    if head_now and row.get("hygiene_head") == head_now and not again:
        return row.get("hygiene_findings") or [], str(row.get("hygiene_line") or "")
    findings = _scan_all(cid, projects, branch)
    litter = main_litter_findings(cid, row, projects)             # advisory, about the main checkout: not part of the branch's rescan
    # The junk the rig can take off the branch itself is taken off BEFORE the merge gate judges it; only what
    # could not be removed stays a finding (one rescan, at the new head).
    if any(f.get("kind") == "junk" for f in findings):
        cleaned = [hygiene_clean_branch(cid, row, p, [f for f in findings if f.get("project") == p]) for p in projects]
        if any(c for c in cleaned):
            findings = _scan_all(cid, projects, branch)
            try:
                head_now = str(_git.branch_head(cid, projects[0], fresh=True) or "")
            except Exception:                                     # noqa: BLE001
                pass
    findings = findings + litter
    line = hygiene_summary_line(findings)
    row = _records.recall_goal(cid) or row
    left = any(autoclean_on(p) and clean_candidates([f for f in findings if f.get("project") == p],
                                                    _git.hygiene_junk_lines(project=p, cid=cid)) for p in projects)
    row["hygiene_clean_tries"] = (int(row.get("hygiene_clean_tries") or 0) + 1) if left else CLEAN_TRIES
    row["hygiene_rules"] = _config.GATE_RULES
    row["hygiene_findings"] = findings
    row["hygiene_line"] = line
    row["hygiene_head"] = head_now
    row["hygiene_at"] = datetime.utcnow().isoformat()
    _records.save_goal(cid, row)
    hygiene_card_publish(cid, findings, line)
    _common.log("hygiene:", "%s: %s" % (str(cid)[:8], line))
    return findings, line


def hygiene_gate(cid, row=None):
    """(ok, reason): whether the branch's hygiene findings block a merge - a merge condition the
    owner can overrule (`hygiene_overruled`, set the same way `overrule` already sets
    `review_overruled`). Not yet measured passes rather than blocks - unlike the test gate, this one
    has no separate "unmeasured" state of its own to report; `hygiene_check` already runs in the same
    ending pass as `gate_run`, right before either one is ever asked about, so by the time a real
    merge question is live this has almost always run at least once, and a truly stale record (a row
    from before this existed) is picked up the very next pass regardless.
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    if row.get("hygiene_overruled"):
        return True, _i18n.t("gate.hygiene.overruled")
    if not row.get("hygiene_head"):
        return True, _i18n.t("gate.hygiene.not_measured")
    if str(row.get("hygiene_accepted_head") or "") == str(row["hygiene_head"]):       # the owner's merge press took these files (`policy.owner_merge_allowed`)
        return True, _i18n.t("gate.hygiene.overruled")
    findings = split_findings(row.get("hygiene_findings"))[0]            # a flagged gate_config is for a person, not a block
    if not findings:
        return True, _i18n.t("gate.hygiene.clean")
    # The refusal is coded `mergecode.OUTSIDE` by `merge_gate` (re-measured by that code, never by these words). The paths are named:
    # the card shows them, and the owner's press merges them (`mergecode.OUTSIDE`).
    named = ", ".join("%s%s" % (("%s/" % f["project"]) if f.get("project") else "", f.get("path") or "?") for f in findings[:HYGIENE_NAMED])
    more = " +%d" % (len(findings) - HYGIENE_NAMED) if len(findings) > HYGIENE_NAMED else ""
    return False, "у гілці сміття (%d): %s - %s%s" % (len(findings), hygiene_summary_line(findings), named, more)


HYGIENE_NAMED = 6        # the files a hygiene refusal names on the card; the task page lists them all


def hygiene_fix_note(findings, base_of=None):
    """The room's fix items for the hygiene findings (R9): one numbered line per file, each with a command the
    git hook lets through (`rm`, `git show <base>:<path> > <path>`), never `git rm`/`git checkout`."""
    base_of = base_of or _git.base_branch_name
    items = []
    for f in (findings or []):
        try:
            base = base_of(f.get("project")) or ""
        except Exception:                                         # noqa: BLE001
            base = ""
        items.append(_prompts.hygiene_item(f.get("kind"), f.get("path"), base))
    return _prompts.numbered(items)


def hygiene_auto_fix(cid, row, findings):
    """Send the branch's hygiene findings back to the room as one finding - the same hand-off the
    verdict card's own "fix" button uses (`deliver_review`), bounded by the same round budget so
    hygiene alone cannot spend a room's whole run. Runs once per branch head.
    """
    row = row or {}
    branch = row.get("branch")
    findings = split_findings(findings)[0]
    if not branch or not findings:
        return False
    if _records.project_policy(_records.row_projects(row)) == "off":
        return False
    head = str(row.get("hygiene_head") or "")
    if head and row.get("hygiene_fix_head") == head:
        return False                                    # already sent for this head
    if _fixbudget.spent(row, "hygiene"):
        return False
    if not _room.deliver_review(cid, branch, hygiene_fix_note(findings)):
        return False
    fresh = _records.recall_goal(cid) or row
    n = _fixbudget.bump(fresh, "hygiene")
    fresh["hygiene_fix_head"] = head
    _records.save_goal(cid, fresh)
    try:
        _notify.card_note(cid, _i18n.t("gate.hygiene.fixes_requested", n=n, cap=_fixbudget.SIDE_CAP,
                                       summary=hygiene_summary_line(findings)))
    except Exception as e:                                        # noqa: BLE001
        _common.log("hygiene:", "could not notify the card: %s" % str(e)[:80])
    _common.log("hygiene:", "%s: findings handed over as one finding (%d), round %d/%d"
        % (str(cid)[:8], len(findings), n, _fixbudget.SIDE_CAP))
    return True


HYGIENE_BINARY_CAP = 1024 * 1024                 # 1 MB - "binaries over 1 MB" in the diff
UNTRACKED_ON_PURPOSE = "u"                       # a scan status: a deletion the branch's .gitignore newly ignores (`git.NEWLY_IGNORED_FN`)
HYGIENE_MASS_DELETE_FILES = 20                   # "more than 20 files ... removed"
HYGIENE_MASS_DELETE_LINES = 2000                 # "or more than 2,000 lines ... removed"
# "new files at the project root that are not config the project already has a pattern for" - a
# room's own `screenshot.png`, `PLAN-phase1.md`, `CREDITS.md` sitting beside `package.json` (pie-js-12,
# measured) match none of these, and are exactly what this list exists to let through as "yes, this is
# recognisable project config" and nothing else.
HYGIENE_ROOT_CONFIG_ALLOW = (
    "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
    "pubspec.yaml", "pubspec.lock", "analysis_options.yaml", "l10n.yaml", "build.yaml", ".metadata", "go.mod", "go.sum",
    "tsconfig*.json", "jsconfig.json",
    ".gitignore", ".gitattributes", ".editorconfig", ".npmrc", ".nvmrc", ".python-version",
    ".eslintrc*", ".prettierrc*", ".babelrc*", ".travis.yml", ".gitlab-ci.yml",
    "jest.config.*", "vite.config.*", "vitest.config.*", "vitest.setup.*", "webpack.config.*",
    "babel.config.*", "postcss.config.*", "tailwind.config.*", "rollup.config.*",
    "*.config.js", "*.config.ts", "*.config.mjs", "*.config.cjs",
    "README*", "LICENSE*", "CHANGELOG*", "CONTRIBUTING*",
    "Dockerfile", "docker-compose*.yml", "docker-compose*.yaml", "compose*.yaml", "compose*.yml",
    "Makefile", ".env.example",
    "requirements*.txt", "pyproject.toml", "setup.py", "setup.cfg",
    "Cargo.toml", "Cargo.lock", "go.mod", "go.sum",
)

__all__ = ['ADVISORY_KINDS', 'BIG_FILE_LINES', 'BIG_FILE_SKIP_EXTS', 'HYGIENE_BINARY_CAP', 'HYGIENE_MASS_DELETE_FILES', 'HYGIENE_MASS_DELETE_LINES', 'HYGIENE_ROOT_CONFIG_ALLOW', 'autoclean_on', 'big_file_findings', 'big_file_note', 'big_file_limit', 'big_file_pattern', 'clean_candidates', 'drop_junk_findings', 'gate_config_findings', 'hygiene_auto_fix', 'hygiene_card_publish', 'hygiene_check', 'hygiene_clean_branch', 'hygiene_findings_text', 'hygiene_fix_note', 'hygiene_gate', 'hygiene_scan_project', 'hygiene_summary_line', 'created_epoch', 'main_litter_findings', 'main_litter_parse', 'is_plan_path', 'path_is_generated', 'path_is_junk', 'root_declared', 'split_findings', 'task_own_files', 'unquote_path', 'where_path']
