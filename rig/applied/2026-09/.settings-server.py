# -*- coding: utf-8 -*-
"""The settings surface, server side: a schema the page renders, and one file for what the host remembers.

Built as `rig-panel-07` describes, starting with the section that has no secrets in it - appearance - because
it proves the two things the rest depends on: the page renders from a schema rather than from markup, and a
value whose `where` is `host` is written by the panel itself (same host, same ownership as `demos.json` and
`actions.log`, which it already writes).

The schema is the contract between the page and the server. Adding a setting is an entry here plus, when it
needs one, a line in the writer - not a new form.

`where` decides the write path, and this is the part that matters for what comes next:

* `browser` - lives in `localStorage`; the file only carries the **default** a new browser inherits;
* `host` - written into `/var/lib/review-server/settings.json` by the panel, right here;
* `gateway` - not written by the panel at all. It becomes an encrypted request the gateway pulls
  (`rig-panel-06`); until that exists, a `gateway` field is shown read-only with where it lives.
"""
import ast
import io

SERVER = "/usr/local/bin/review-server"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(SERVER, encoding="utf-8").read())

BLOCK = lf('''
SETTINGS_FILE = os.path.join(STATE_DIR, "settings.json")

# What the page renders. One entry per setting; the page has no knowledge of any particular field.
#   kind:   text | secret | number | choice | switch
#   where:  browser (localStorage, this file holds the default) | host (written here) | gateway (elsewhere)
# Labels are carried in both languages because the panel is bilingual everywhere else.
SETTINGS_SCHEMA = [
    {"section": "appearance", "key": "theme", "kind": "choice", "where": "browser",
     "uk": "Тема", "en": "Theme", "default": "dark",
     "choices": [{"value": "dark", "uk": "темна", "en": "dark"},
                 {"value": "light", "uk": "світла", "en": "light"},
                 {"value": "system", "uk": "як у системі", "en": "follow the system"}]},
    {"section": "appearance", "key": "density", "kind": "choice", "where": "browser",
     "uk": "Щільність", "en": "Density", "default": "comfortable",
     "choices": [{"value": "comfortable", "uk": "звичайна", "en": "comfortable"},
                 {"value": "compact", "uk": "щільна", "en": "compact"}]},
    {"section": "appearance", "key": "lang", "kind": "choice", "where": "host",
     "uk": "Мова за замовчуванням", "en": "Default language", "default": "uk",
     "hint_uk": "для нового браузера; поточний вибір лишається за тобою",
     "hint_en": "for a new browser; your own switch still wins",
     "choices": [{"value": "uk", "uk": "українська", "en": "Ukrainian"},
                 {"value": "en", "uk": "англійська", "en": "English"}]},
    {"section": "appearance", "key": "refresh", "kind": "number", "where": "browser",
     "uk": "Оновлення, секунд", "en": "Refresh, seconds", "default": 60, "min": 15, "max": 900,
     "hint_uk": "0 — не оновлювати автоматично", "hint_en": "0 - do not refresh on its own"},
]


def settings_read():
    """What the host remembers: defaults for `browser` settings and the values of `host` ones."""
    try:
        stored = json.load(io.open(SETTINGS_FILE, encoding="utf-8"))
    except Exception:                                              # noqa: BLE001 - absence means defaults
        stored = {}
    out = {}
    for item in SETTINGS_SCHEMA:
        out[item["key"]] = stored.get(item["key"], item.get("default"))
    return out, stored


def settings_write(values):
    """Apply what the browser sent. Returns (what changed, what was refused)."""
    _, stored = settings_read()
    known = {item["key"]: item for item in SETTINGS_SCHEMA}
    changed, refused = {}, {}
    for key, value in (values or {}).items():
        item = known.get(key)
        if not item:
            refused[key] = "no such setting"
            continue
        if item["where"] == "gateway":
            # Never written from here: it lives on the gateway host and travels as an encrypted request.
            refused[key] = "this one is applied on the gateway, not from the panel"
            continue
        if item["kind"] == "choice":
            allowed = [choice["value"] for choice in item.get("choices") or []]
            if value not in allowed:
                refused[key] = "not one of %s" % ", ".join(allowed)
                continue
        elif item["kind"] == "number":
            try:
                value = int(value)
            except (TypeError, ValueError):
                refused[key] = "not a number"
                continue
            if value != 0 and not (int(item.get("min", 0)) <= value <= int(item.get("max", 10 ** 9))):
                refused[key] = "outside %s..%s" % (item.get("min"), item.get("max"))
                continue
        elif item["kind"] == "switch":
            value = bool(value)
        if stored.get(key) != value:
            stored[key] = value
            changed[key] = value
    if changed:
        os.makedirs(STATE_DIR, exist_ok=True)
        io.open(SETTINGS_FILE, "w", encoding="utf-8").write(
            json.dumps(stored, ensure_ascii=False, indent=1))
    return changed, refused

''')

if "SETTINGS_SCHEMA" not in text:
    anchor = lf("\ndef note_action(")
    assert anchor in text, "the anchor moved"
    text = text.replace(anchor, BLOCK + anchor, 1)
    print("  the schema and the store are in")

# ---- GET
OLD = lf('''        if parts.path == "/api/dash/task":
            # One task file, opened by a click: it needs a query, and the table below takes no arguments.''')
NEW = lf('''        if parts.path == "/api/dash/settings":
            values, _ = settings_read()
            return self._json({"schema": SETTINGS_SCHEMA, "values": values})
        if parts.path == "/api/dash/task":
            # One task file, opened by a click: it needs a query, and the table below takes no arguments.''')
if '"/api/dash/settings"' not in text:
    assert OLD in text, "the GET routes moved"
    text = text.replace(OLD, NEW, 1)
    print("  GET /api/dash/settings added")

# ---- POST
OLD = lf('''        if parts.path == "/api/dash/task":
            if str(data.get("action") or "") != "dispatch":''')
NEW = lf('''        if parts.path == "/api/dash/settings":
            changed, refused = settings_write(data.get("values") or {})
            if changed:
                note_action("settings", ",".join(sorted(changed)), changed)
            return self._json({"ok": not refused, "changed": changed, "refused": refused},
                              200 if not refused else 400)

        if parts.path == "/api/dash/task":
            if str(data.get("action") or "") != "dispatch":''')
if "settings_write(data.get" not in text:
    assert OLD in text, "the POST routes moved"
    text = text.replace(OLD, NEW, 1)
    print("  POST /api/dash/settings added")

ast.parse(text)
io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)
print("  review-server parses")
