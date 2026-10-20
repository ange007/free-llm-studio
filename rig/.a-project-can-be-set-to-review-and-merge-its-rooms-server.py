#!/usr/bin/env python3
"""The per-project auto-review/auto-merge policy: storage, the settings page, the two new card actions.

docs/TASKS/proposed/rig-panel-2026-09-26-a-project-can-be-set-to-review-and-merge-its-rooms-by-itself.md:
"the switch must not be a file in the project's repository ... it is a per-project setting on the
panel's own settings page, stored on devtools beside the other panel settings." This is that storage
and that page, on the review-server side; the bridge-side patches (the fix loop, the auto-merge pass)
read the same file, mirrored into their own /data the way `panel-settings.json` already is.

Three levels, one per project: `off` (as today), `auto-review` (the default - the fix loop plus a ready
verdict), `auto-merge`. Reuses the settings page's own stated design rather than adding a second one:
"Adding a setting is a schema entry and nothing else" (this file's own comment, above `SECTIONS`) - a
per-project level is one dynamically generated schema entry per known project (`kind: "choice"`,
`where: "project"`), so the existing generic renderer, `saveSection()` and `/api/dash/settings` carry it
with two small, targeted changes (route `where: "project"` to its own file instead of settings.json;
accept it in `saveSection`'s bucket selection) rather than a bespoke page.

Also extends `/api/decide`'s action whitelist with the two actions the bridge-side auto-merge patch
adds (`automerge_stop`, the card's own "stop" button; `revert`, the post-merge undo) - the same
whitelist a manual `merge`/`fix`/etc. already goes through, so the panel accepts them the same way.

Run on devtools as root: python3 this.py [/usr/local/bin/review-server]
Restart: systemctl restart review-server; check with systemctl status review-server.
"""
import ast
import hashlib
import os
import sys
import tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/review-server"
BAK = PATH + ".bak-a-project-can-be-set-to-review-and-merge-its-rooms-server"
MARK = "a-project-can-be-set-to-review-and-merge-its-rooms"

ANCHOR_SCHEMA_END = '''     "hint_en": "Appended to every new room's system prompt - both a room this panel dispatches and one "
                "the Telegram bridge does. Never touches the task's own brief. Empty adds nothing. Takes "
                "effect on the next room dispatched - no restart needed."},
]


RIG_CONF = os.environ.get("RIG_CONF", "/etc/rig.conf")'''

NEW_SCHEMA_END = '''     "hint_en": "Appended to every new room's system prompt - both a room this panel dispatches and one "
                "the Telegram bridge does. Never touches the task's own brief. Empty adds nothing. Takes "
                "effect on the next room dispatched - no restart needed."},
]


# a-project-can-be-set-to-review-and-merge-its-rooms: the per-project switch, stored beside
# settings.json but never inside it - a project's own level is not one flat value, it is one per
# project this rig knows of, so it lives in its own file and is mirrored to the bridge the same way.
PROJECT_POLICY_FILE = os.path.join(STATE_DIR, "project-policy.json")
PROJECT_POLICY_LEVELS = ("off", "auto-review", "auto-merge")
PROJECT_POLICY_DEFAULT = "auto-review"


def known_projects():
    """Every project this rig knows of - the same two-deep walk `dash_tasks()` already uses, with one
    addition: a directory only. `dash_tasks()` can afford to list a stray file too, because it is
    filtered a moment later by whether `docs/TASKS` exists under it; a policy dropdown has no such
    second filter, and AGENTS.md itself names the leftovers at this level that are not projects
    (`git/`, `*_files.txt`, `composer.json`/`composer.lock`, `README-mega-sync.md`) - every one of
    them a file, not a directory, so `isdir` alone is enough to keep them off this page.

    Walking `/mnt/mega` cost 14.4s in full (measured in `dash_tasks`); the projects sit at two known
    depths, directly under the root and under `libs/`/`components/`, so this never walks deeper.
    """
    out = []
    try:
        names = sorted(os.listdir(PROJECTS_ROOT))
    except OSError:
        return out
    for name in names:
        if name.startswith("."):
            continue
        if not os.path.isdir(os.path.join(PROJECTS_ROOT, name)):
            continue
        out.append(name)
        if name in ("libs", "components"):
            try:
                out += ["%s/%s" % (name, child) for child in sorted(os.listdir(
                    os.path.join(PROJECTS_ROOT, name)))
                    if not child.startswith(".")
                    and os.path.isdir(os.path.join(PROJECTS_ROOT, name, child))]
            except OSError:
                continue
    return out


def project_policy_read():
    """Every project's own level. Absence, for any one project, means `auto-review` - the default."""
    try:
        stored = json.load(io.open(PROJECT_POLICY_FILE, encoding="utf-8"))
    except Exception:                                              # noqa: BLE001 - absence means the default
        stored = {}
    return stored if isinstance(stored, dict) else {}


def mirror_project_policy_to_bridge(stored):
    """project-policy.json, copied where the bridge's container can read it - the same door
    `mirror_settings_to_bridge` already opened for the rest of the panel's settings. Best-effort: a
    failed copy is logged, the save on this side is not undone by it."""
    target = os.path.join(os.path.dirname(BRIDGE_STATE), "project-policy.json")
    try:
        with io.open(target + ".tmp", "w", encoding="utf-8") as handle:
            json.dump(stored, handle, ensure_ascii=False, indent=1)
        os.chmod(target + ".tmp", 0o644)
        os.replace(target + ".tmp", target)
    except OSError as error:
        print("  [!!] the bridge's copy of the project policy was not written: %s" % str(error)[:120],
              flush=True)


def project_policy_schema():
    """One schema entry per known project - a project created after this page loaded is not among
    them until the next load, which is exactly the point: the level is decided here, never read off
    whatever a branch happens to contain."""
    out = []
    for project in known_projects():
        out.append({
            "section": "projects", "key": "policy__%s" % project, "kind": "choice", "where": "project",
            "project": project, "default": PROJECT_POLICY_DEFAULT, "uk": project, "en": project,
            "choices": [
                {"value": "off", "uk": "вимкнено", "en": "off"},
                {"value": "auto-review", "uk": "авторев'ю (типово)", "en": "auto-review (default)"},
                {"value": "auto-merge", "uk": "автозлиття", "en": "auto-merge"},
            ],
        })
    return out


def settings_schema():
    """SETTINGS_SCHEMA plus one live entry per project (rig-panel-2026-09-26): the level that decides
    whether a room's `changes` verdict runs the fix loop by itself, and whether an `ok` one merges by
    itself - stored beside the panel's other settings, never in the project's own tree."""
    return SETTINGS_SCHEMA + project_policy_schema()


RIG_CONF = os.environ.get("RIG_CONF", "/etc/rig.conf")'''

ANCHOR_READ = '''    out = {}
    for item in SETTINGS_SCHEMA:
        if item.get("secret"):
            # A secret has no value in an outbound answer, ever. The page is told `present` and a
            # length by `settings_answer`; the value itself only ever travels inbound.
            continue
        out[item["key"]] = stored.get(item["key"], item.get("default"))
    return out, stored'''

NEW_READ = '''    policy = project_policy_read()
    out = {}
    for item in settings_schema():
        if item.get("secret"):
            # A secret has no value in an outbound answer, ever. The page is told `present` and a
            # length by `settings_answer`; the value itself only ever travels inbound.
            continue
        if item.get("where") == "project":
            out[item["key"]] = policy.get(item["project"], item.get("default"))
            continue
        out[item["key"]] = stored.get(item["key"], item.get("default"))
    return out, stored'''

ANCHOR_WRITE_HEAD = '''def settings_write(values):
    """Apply what the browser sent. Returns (what changed, what was refused)."""
    _, stored = settings_read()
    known = {item["key"]: item for item in SETTINGS_SCHEMA}
    changed, refused = {}, {}
    for key, value in (values or {}).items():
        item = known.get(key)
        if not item:
            refused[key] = "no such setting"
            continue
        if item["where"] not in ("browser", "host"):'''

NEW_WRITE_HEAD = '''def settings_write(values):
    """Apply what the browser sent. Returns (what changed, what was refused)."""
    _, stored = settings_read()
    policy = project_policy_read()
    policy_changed = [False]
    known = {item["key"]: item for item in settings_schema()}
    changed, refused = {}, {}
    for key, value in (values or {}).items():
        item = known.get(key)
        if not item:
            refused[key] = "no such setting"
            continue
        if item["where"] == "project":
            if value not in PROJECT_POLICY_LEVELS:
                refused[key] = "not one of %s" % ", ".join(PROJECT_POLICY_LEVELS)
                continue
            project = item["project"]
            if policy.get(project, PROJECT_POLICY_DEFAULT) != value:
                if value == PROJECT_POLICY_DEFAULT:
                    policy.pop(project, None)                      # the default needs no entry at all
                else:
                    policy[project] = value
                changed[key] = value
                policy_changed[0] = True
            continue
        if item["where"] not in ("browser", "host"):'''

ANCHOR_WRITE_TAIL = '''            failed = starting_instruction_write(str(stored.get("starting_instruction") or ""))
            if failed:
                note_action("starting instruction NOT mirrored to bridge", BRIDGE_INSTRUCTION_FILE, failed)
    return changed, refused'''

NEW_WRITE_TAIL = '''            failed = starting_instruction_write(str(stored.get("starting_instruction") or ""))
            if failed:
                note_action("starting instruction NOT mirrored to bridge", BRIDGE_INSTRUCTION_FILE, failed)
    if policy_changed[0]:
        os.makedirs(STATE_DIR, exist_ok=True)
        io.open(PROJECT_POLICY_FILE, "w", encoding="utf-8").write(
            json.dumps(policy, ensure_ascii=False, indent=1))
        mirror_project_policy_to_bridge(policy)
    return changed, refused'''

ANCHOR_ANSWER = '''    schema = []
    for item in SETTINGS_SCHEMA:
        item = dict(item)'''

NEW_ANSWER = '''    schema = []
    for item in settings_schema():
        item = dict(item)'''

ANCHOR_HTML = '''  <section>
    <h2 id=h-dispatch></h2>
    <div class=card id=dispatch><div class=sk style="width:60%"></div></div>
  </section>
</main>'''

NEW_HTML = '''  <section>
    <h2 id=h-dispatch></h2>
    <div class=card id=dispatch><div class=sk style="width:60%"></div></div>
  </section>

  <section>
    <h2 id=h-projects></h2>
    <div class=card id=projects><div class=sk></div></div>
  </section>
</main>'''

ANCHOR_DICT_UK = '''    dispatch: "Диспетчеризація", dispatchSub: "стартова інструкція для кожної нової кімнати",'''
NEW_DICT_UK = '''    dispatch: "Диспетчеризація", dispatchSub: "стартова інструкція для кожної нової кімнати",
    projects: "Проекти", projectsSub: "авторев'ю (типово) чи автозлиття для власних кімнат проекту",'''

ANCHOR_DICT_EN = '''    dispatch: "Dispatch", dispatchSub: "a standing instruction for every new room",'''
NEW_DICT_EN = '''    dispatch: "Dispatch", dispatchSub: "a standing instruction for every new room",
    projects: "Projects", projectsSub: "auto-review (default) or auto-merge for a project's own rooms",'''

ANCHOR_SECTIONS = '''const SECTIONS = [
  {name: "appearance", head: "appearance", sub: "appearanceSub"},
  {name: "messenger", head: "messenger", sub: "messengerSub", notice: true, test: true},
  {name: "rig", head: "rig", sub: "rigSub"},
  {name: "dispatch", head: "dispatch", sub: "dispatchSub"},
];'''

NEW_SECTIONS = '''const SECTIONS = [
  {name: "appearance", head: "appearance", sub: "appearanceSub"},
  {name: "messenger", head: "messenger", sub: "messengerSub", notice: true, test: true},
  {name: "rig", head: "rig", sub: "rigSub"},
  {name: "dispatch", head: "dispatch", sub: "dispatchSub"},
  {name: "projects", head: "projects", sub: "projectsSub"},
];'''

ANCHOR_SAVE = '''    if(item.where === "host") host[item.key] = now;
    else if(item.where === "bridge") bridge[item.key] = now;
    else if(item.where === "rig") rig[item.key] = now;'''

NEW_SAVE = '''    if(item.where === "host" || item.where === "project") host[item.key] = now;
    else if(item.where === "bridge") bridge[item.key] = now;
    else if(item.where === "rig") rig[item.key] = now;'''

ANCHOR_DECIDE = '''            if action not in ("merge", "park", "overrule", "fix", "task", "minors", "reviewer", "preview"):'''
NEW_DECIDE = ('''            if action not in ("merge", "park", "overrule", "fix", "task", "minors", "reviewer", '''
              '''"preview", "automerge_stop", "revert"):''')

ANCHOR_TR_UK = ('''a_preview:"підняти прев'ю", a_continue:"продовжити +N", '''
                '''a_requeue:"у чергу", a_abandon:"видалити",''')
NEW_TR_UK = ('''a_preview:"підняти прев'ю", a_automerge_stop:"зупинити", a_revert:"скасувати злиття", '''
             '''k_automerge:"автозлиття", a_continue:"продовжити +N", '''
             '''a_requeue:"у чергу", a_abandon:"видалити",''')

ANCHOR_TR_EN = ('''a_preview:"raise the preview", a_continue:"continue +N", '''
                '''a_requeue:"back to the queue", a_abandon:"delete",''')
NEW_TR_EN = ('''a_preview:"raise the preview", a_automerge_stop:"stop", a_revert:"revert the merge", '''
             '''k_automerge:"auto-merge", a_continue:"continue +N", '''
             '''a_requeue:"back to the queue", a_abandon:"delete",''')

EDITS = [
    (ANCHOR_SCHEMA_END, NEW_SCHEMA_END),
    (ANCHOR_READ, NEW_READ),
    (ANCHOR_WRITE_HEAD, NEW_WRITE_HEAD),
    (ANCHOR_WRITE_TAIL, NEW_WRITE_TAIL),
    (ANCHOR_ANSWER, NEW_ANSWER),
    (ANCHOR_HTML, NEW_HTML),
    (ANCHOR_DICT_UK, NEW_DICT_UK),
    (ANCHOR_DICT_EN, NEW_DICT_EN),
    (ANCHOR_SECTIONS, NEW_SECTIONS),
    (ANCHOR_SAVE, NEW_SAVE),
    (ANCHOR_DECIDE, NEW_DECIDE),
    (ANCHOR_TR_UK, NEW_TR_UK),
    (ANCHOR_TR_EN, NEW_TR_EN),
]


def main():
    text = open(PATH, encoding="utf-8").read()
    if MARK in text:
        print("already installed, nothing to do (md5 %s)" % hashlib.md5(text.encode()).hexdigest()[:8])
        return
    for old, new in EDITS:
        count = text.count(old)
        if count != 1:
            sys.exit("anchor miss (%d matches): %r" % (count, old[:80]))
        text = text.replace(old, new, 1)
    ast.parse(text)
    if not os.path.exists(BAK):
        with open(PATH, encoding="utf-8") as src, open(BAK, "w", encoding="utf-8") as out:
            out.write(src.read())
    mode = os.stat(PATH).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(PATH), prefix=".review-server.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    check = open(PATH, encoding="utf-8").read()
    if (check.count(MARK) < 1 or "def project_policy_schema" not in check
            or "def settings_schema" not in check or "automerge_stop" not in check):
        sys.exit("post-install assertion failed")
    ast.parse(check)
    print("installed, md5 %s" % hashlib.md5(check.encode()).hexdigest()[:8])


if __name__ == "__main__":
    main()
