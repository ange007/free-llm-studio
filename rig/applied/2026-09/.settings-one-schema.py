#!/usr/bin/env python3
"""One schema behind every section of the settings page, and a default a fresh browser inherits.

Two measurements forced this, both on the panel host (LXC 109) on 2026-09-09/10.

1. The messenger section was **not** rendered from the schema. `SETTINGS_SCHEMA` in review-server held
   four appearance entries and nothing else; the messenger's three fields and three switches were a
   hand-written `FIELDS = [...]` array inside `PAGE_SETTINGS`'s own script, with its own renderer, its
   own value lookup and its own save. `rig-panel-07-settings-surface` rules that out in one line:
   "each section rendered from a schema, not from hand-written markup" and "a setting added to the
   schema appears in the page with no other code change".

2. The server-side appearance default was written and never read. `/var/lib/review-server/settings.json`
   held `{"lang":"uk","refresh":60,"theme":"dark","density":"comfortable", ...}`, and `panel.js` read:

       const theme = localStorage.getItem(LOCAL_PREFIX + "theme") || "dark";
       document.documentElement.dataset.density = localStorage.getItem(...) || "comfortable";
       const raw = localStorage.getItem(LOCAL_PREFIX + "refresh");  // null -> 60
       let lang = localStorage.getItem("reviewLang") || "uk";

   Four hard-coded literals and no reference to the file, so a browser with an empty localStorage
   started at the factory setting no matter what the operator had saved. Measured by clearing
   localStorage on this panel: theme/density/refresh/lang all came back as the literals.

What this changes:
  * `SETTINGS_SCHEMA` gains the messenger section - platform, token (secret), chat (choices resolved
    from the bridge's learned bindings), and the three event switches;
  * `settings_read()` never returns a secret's value, and `settings_write()` refuses any `where` it
    does not own, so a token has exactly one way in (`messenger_apply`, into the bridge's .env, 0600);
  * `settings_answer()` is the one answer the page renders from: schema, values, `present`+length for
    secrets, the per-field reader line, and where a notice would go;
  * `PAGE_SETTINGS` loses both hand-written renderers and gets one, driven by `where`;
  * `page_body()` writes the host's appearance defaults into every page as `panel-defaults`, and
    `panel.js` uses them as the fallback under localStorage - so a fresh browser inherits them on the
    first paint, with no extra request.

Idempotent, asserts on both ends of every edit, `ast.parse` before installing, `.bak-<slug>` beside
each file.
"""
import ast
import io
import os
import shutil
import sys

# Overridable only so the same script can be rehearsed against copies before it touches the live tools.
TARGET = os.environ.get("REVIEW_SERVER", "/usr/local/bin/review-server")
PANEL_JS = os.environ.get("PANEL_JS", "/usr/local/share/review-panel/panel.js")
SLUG = "settings-one-schema"

# ---------------------------------------------------------------------------- review-server

SCHEMA_MESSENGER = '''    # ---------------------------------------------------------------------- messenger
    #
    # Rendered from this list like everything else on the page. It used to be a hand-written
    # `FIELDS = [...]` array inside the page's own script with its own renderer beside it, which is
    # exactly what this task's acceptance line rules out: one mechanism, not three forms.
    #
    # `where` decides the write path and nothing else does: `host` lands in settings.json through
    # `settings_write`, `bridge` in the bridge's own .env through `messenger_apply`. The token is the
    # only `secret` here, and a secret never travels outbound - `settings_read` drops it and the page
    # is told `present` and a length instead.
    {"section": "messenger", "key": "platform", "kind": "choice", "where": "host",
     "uk": "Платформа", "en": "Platform", "default": "telegram",
     "hint_uk": "`нікуди` — це справжній варіант: тоді жоден зі трьох сценаріїв не надсилає нічого",
     "hint_en": "`none` is a real option: all three scripts then send nothing at all",
     "choices": [{"value": "telegram", "uk": "telegram", "en": "telegram"},
                 {"value": "ntfy", "uk": "ntfy", "en": "ntfy"},
                 {"value": "none", "uk": "нікуди", "en": "none"}]},
    {"section": "messenger", "key": "token", "kind": "secret", "where": "bridge", "secret": True,
     "uk": "Токен бота", "en": "Bot token", "placeholder": "123456789:AA…",
     "hint_uk": "пишеться в .env містка з правами 0600, у дзеркало не потрапляє "
                "і назад у браузер не повертається; порожнє поле лишає наявний токен",
     "hint_en": "written to the bridge's .env 0600; it does not reach the mirror and it never comes "
                "back to the browser. An empty box leaves the stored one alone"},
    {"section": "messenger", "key": "chat", "kind": "choice", "where": "bridge",
     "uk": "Чат", "en": "Chat", "default": "", "choices_from": "bridge_chats",
     "hint_uk": "список — це те, що місток уже вивчив, тому чат вибирають, а не набирають",
     "hint_en": "the list is what the bridge has already learned, so a chat is picked and not typed"},
    {"section": "messenger", "key": "notify_models", "kind": "switch", "where": "host",
     "default": True, "head_uk": "Що надсилати", "head_en": "What to send",
     "uk": "перевірки моделей", "en": "model checks"},
    {"section": "messenger", "key": "notify_holds", "kind": "switch", "where": "host",
     "default": True, "uk": "тримання смуг", "en": "lane holds"},
    {"section": "messenger", "key": "notify_rooms", "kind": "switch", "where": "host",
     "default": True, "uk": "підсумки кімнат", "en": "room outcomes"},
]
'''

READ_SKIPS_SECRETS = '''    out = {}
    for item in SETTINGS_SCHEMA:
        if item.get("secret"):
            # A secret has no value in an outbound answer, ever. The page is told `present` and a
            # length by `settings_answer`; the value itself only ever travels inbound.
            continue
        out[item["key"]] = stored.get(item["key"], item.get("default"))
    return out, stored
'''

WRITE_REFUSES = '''        if item["where"] not in ("browser", "host"):
            # `gateway` is applied on the gateway and travels as an encrypted request; `bridge` is
            # written by `messenger_apply` into the bridge's own .env. Either way this is not the
            # door, and a secret must not have a second one.
            refused[key] = ("this one is not written through here - it is applied on the %s"
                            % item["where"])
            continue
'''

SETTINGS_ANSWER = '''

def settings_answer():
    """The one answer the settings page renders from.

    Two things a literal schema cannot carry. The messenger's chat list is whatever the bridge has
    learned, so `choices_from` is resolved here; and a secret is served as `present` plus a length,
    never as a value - which is what makes grepping the served page for the token find nothing.
    """
    values, _ = settings_read()
    said = dash_messenger()
    # The one value that lives in the bridge's .env rather than in settings.json.
    values["chat"] = (said.get("allowed") or [""])[0]
    schema = []
    for item in SETTINGS_SCHEMA:
        item = dict(item)
        if item.pop("choices_from", "") == "bridge_chats":
            item["choices"] = [{"value": "",
                                "uk": "не закріплювати — брати перший вивчений",
                                "en": "do not pin - use the first learned chat"}]
            for chat in said.get("chats") or []:
                # The topic names are what a person recognises; the id is what Telegram wants.
                name = str(chat.get("id") or "")
                if chat.get("topics"):
                    name += " — " + (" · ".join(chat["topics"]))[:70]
                if chat.get("projects"):
                    name += " (" + ", ".join(chat["projects"]) + ")"
                item["choices"].append({"value": chat.get("id"), "uk": name, "en": name})
        schema.append(item)
    reads = dict(said.get("reads") or {})
    return {
        "schema": schema,
        "values": values,
        # A length, not a value: "is this the token I think it is" needs no more than that.
        "secrets": {"token": {"present": bool(said.get("token_present")),
                              "len": int(said.get("token_len") or 0)}},
        "reads": {
            "platform": reads.get("platform", ""),
            "token": reads.get("token", ""),
            "chat": reads.get("chat", ""),
            "notify_models": "model-watch-notify reads notify_models before it sends",
            "notify_holds": "canvas-lane-follow reads notify_holds before it sends",
            "notify_rooms": "room-outcome-audit reads notify_rooms before it sends",
        },
        "notice": {"goes_to": said.get("goes_to") or "", "pinned": bool(said.get("pinned"))},
    }


def panel_defaults():
    """The defaults a browser with nothing stored should start from, written into every page.

    Measured: `applyAppearance()` in panel.js read localStorage and fell back to the literals `dark`,
    `comfortable` and 60, and `lang` fell back to `uk`. So settings.json held an appearance default
    that no fresh browser ever read - the operator set the theme and the next browser started at the
    factory setting. Carried in the document rather than fetched, so the first paint is already right
    and there is no flash of the wrong theme.
    """
    values, _ = settings_read()
    return {item["key"]: values.get(item["key"]) for item in SETTINGS_SCHEMA
            if item.get("section") == "appearance" and not item.get("secret")}

'''

PAGE_BODY = '''def page_body(text):
    """A page with its token, its key pin and the host's appearance defaults in it.

    All three markers are replaced at serve time. The pin has to reach the page from the document,
    not from the same answer that carries the key: that is what makes it a pin rather than a
    restatement. The defaults are in the document for a different reason - a browser that has to
    fetch them paints the factory theme first and corrects itself afterwards.
    """
    return (text
            .replace(TOKEN_MARK, panel_token())
            .replace(PIN_MARK, PROVIDER_KEY_PIN)
            .replace(DEFAULTS_MARK, html.escape(json.dumps(panel_defaults(), ensure_ascii=False),
                                                quote=True))).encode()
'''

META = ('<meta name="panel-token" content="__PANEL_TOKEN__">\n'
        '<meta name="panel-defaults" content="__PANEL_DEFAULTS__">\n')

PAGE_JS = r'''// ---------------------------------------------------------------- one renderer, every section
//
// There is no markup per setting on this page. `/api/dash/settings` serves `SETTINGS_SCHEMA` with the
// dynamic choices already resolved - the messenger's chat list is whatever the bridge has learned -
// and, for anything marked secret, `present` plus a length instead of a value. Adding a setting is a
// schema entry and nothing else, which is this task's acceptance line.
//
// `where` picks the write path, and it is the only thing the two sections disagree about:
//   browser  localStorage on this origin; the host keeps the default a fresh browser inherits
//   host     POST /api/dash/settings   -> /var/lib/review-server/settings.json
//   bridge   POST /api/dash/messenger  -> /opt/stacks/oh-telegram/.env, 0600, never read back
//   gateway  refused here: it is applied on the gateway, as an encrypted request (see /providers)
//
// What the page still knows per section: its two heading keys, whether it has a test button, and
// whether it prints where a notice would go. Not one of its fields.
const SECTIONS = [
  {name: "appearance", head: "appearance", sub: "appearanceSub"},
  {name: "messenger", head: "messenger", sub: "messengerSub", notice: true, test: true},
];

let DATA = {schema: [], values: {}, secrets: {}, reads: {}, notice: {}};

const labelOf = item => (lang === "uk" ? item.uk : item.en) || item.key;
const hintOf = item => (lang === "uk" ? item.hint_uk : item.hint_en) || "";
const headOf = item => (lang === "uk" ? item.head_uk : item.head_en) || "";
const served = item => (DATA.values[item.key] !== undefined ? DATA.values[item.key] : item.default);

// What the control shows: this browser's own choice when it has one, and the host's value when it has
// not. For a `browser` setting that second term is the whole point of the server-side default.
function valueOf(item){
  if(item.where === "browser"){
    const stored = localStorage.getItem(LOCAL_PREFIX + item.key);
    if(stored !== null && stored !== "") return item.kind === "number" ? Number(stored) : stored;
  }
  return served(item);
}

function controlOf(item){
  const now = valueOf(item);
  if(item.kind === "choice"){
    const want = String(now === undefined || now === null ? "" : now);
    return "<select data-key='" + esc(item.key) + "'>" + (item.choices || []).map(choice =>
      "<option value='" + esc(choice.value) + "'" +
      (String(choice.value) === want ? " selected" : "") + ">" +
      esc(lang === "uk" ? choice.uk : choice.en) + "</option>").join("") + "</select>";
  }
  if(item.kind === "secret"){
    // Rendered without a value, always - the answer never carried one. An empty box on save means
    // "leave what is there", so a redraw cannot clear a working token.
    const said = DATA.secrets[item.key] || {};
    return "<input type=password data-key='" + esc(item.key) + "' autocomplete=off placeholder='" +
      esc(said.present ? t("tokenReplace") : (item.placeholder || "")) + "'>";
  }
  if(item.kind === "switch"){
    return "<label class=switch><input type=checkbox data-key='" + esc(item.key) + "'" +
      (now ? " checked" : "") + "><span>" + esc(labelOf(item)) + "</span></label>";
  }
  if(item.kind === "number"){
    return "<input type=number data-key='" + esc(item.key) + "' value='" +
      esc(String(now === undefined || now === null ? "" : now)) + "'>";
  }
  return "<input type=text data-key='" + esc(item.key) + "' value='" +
    esc(String(now === undefined || now === null ? "" : now)) + "'>";
}

// Who reads a value decides whether setting it does anything, so the page says it per field rather
// than in one disclaimer at the bottom.
function fieldOf(item){
  const said = DATA.secrets[item.key];
  const state = said ? (said.present ? t("tokenPresent", {n: said.len}) : t("tokenAbsent")) : "";
  const hint = hintOf(item), head = headOf(item), reader = (DATA.reads || {})[item.key];
  // A switch carries its label inside its own control, so it is not printed twice.
  const top = item.kind === "switch" ? "" :
    "<label>" + esc(labelOf(item)) + "<span class=where>" + esc(item.where) + "</span>" +
    (state ? " <span class=where>" + esc(state) + "</span>" : "") + "</label>";
  return (head ? "<div class=field><label>" + esc(head) + "</label></div>" : "") +
    "<div class=field>" + top + controlOf(item) +
    (hint ? "<div class=hint>" + esc(hint) + "</div>" : "") +
    "<div class=hint>" + esc(reader ? t("readBy", {who: reader}) : t("noReader")) + "</div>" +
    "</div>";
}

function readOf(item){
  const node = document.querySelector("#" + item.section + " [data-key='" + item.key + "']");
  if(!node) return undefined;
  if(item.kind === "switch") return node.checked;
  if(item.kind === "number") return Number(node.value);
  return node.value;
}

async function saveSection(name){
  const items = (DATA.schema || []).filter(item => item.section === name);
  const host = {}, bridge = {};
  let here = 0;
  items.forEach(item => {
    const now = readOf(item);
    if(now === undefined) return;
    if(item.where === "browser"){
      localStorage.setItem(LOCAL_PREFIX + item.key, String(now));
      here += 1;
      return;
    }
    if(item.kind === "secret"){
      if(now) bridge[item.key] = now;                 // empty means "leave the stored one alone"
      return;
    }
    // Only what changed travels, so the actions.log line says what changed and nothing besides.
    if(String(now) === String(served(item))) return;
    if(item.where === "host") host[item.key] = now;
    else if(item.where === "bridge") bridge[item.key] = now;
  });

  const said = [];
  let ok = true;
  if(Object.keys(host).length){
    const answer = await post("/api/dash/settings", {values: host});
    ok = ok && !!answer.ok;
    said.push(answer.ok ? Object.keys(answer.changed || {}).join(", ") + " → " + t("savedBoth")
                        : JSON.stringify(answer.refused || answer.error));
  }
  if(Object.keys(bridge).length){
    const answer = await post("/api/dash/messenger", Object.assign({action: "save"}, bridge));
    ok = ok && !!answer.ok;
    said.push(answer.ok ? (answer.did || []).join("; ") : String(answer.error));
  }
  if(here) said.push(t("savedLocal"));
  if(!said.length) said.push(t("nothingToSave"));
  const text = said.join(" · ");
  toast(text, ok ? "" : "bad");
  applyAppearance();
  // A redraw, because `present/absent` and whether the chat is pinned are answers and not guesses -
  // and it replaces the element this was written into, so it is written again afterwards.
  await draw();
  const box = $(name + "-said");
  if(box) box.textContent = text;
}

// A messenger that is configured and silent is the failure worth catching here rather than at 3 a.m.
async function testSection(name){
  const box = $(name + "-said");
  box.textContent = t("msgSending");
  const chat = document.querySelector("#messenger [data-key='chat']");
  const answer = await post("/api/dash/messenger", {action: "test", chat: chat ? chat.value : ""});
  box.textContent = answer.ok ? answer.said : String(answer.error);
  toast(box.textContent, answer.ok ? "" : "bad");
}

async function draw(){
  DATA = await get("/api/dash/settings");
  SECTIONS.forEach(section => {
    $("h-" + section.name).innerHTML = t(section.head) + " <span>" + t(section.sub) + "</span>";
    const items = (DATA.schema || []).filter(item => item.section === section.name);
    // Where a notice would really go, resolved the way the notifier resolves it.
    const notice = (section.notice && DATA.notice)
      ? "<div class=row><b>" + esc(t("chatGoes", {chat: DATA.notice.goes_to || t("none")})) +
        "</b> <span class='pill " + (DATA.notice.pinned ? "run" : "wait") + "'>" +
        esc(DATA.notice.pinned ? t("chatPinned") : t("chatFallback")) + "</span></div>"
      : "";
    $(section.name).innerHTML = notice + items.map(fieldOf).join("") +
      "<div class=field><button class='pill btn' data-save='" + esc(section.name) + "'>" +
        esc(t("save")) + "</button>" +
      (section.test ? " <button class='pill btn' data-test='" + esc(section.name) + "'>" +
        esc(t("msgTest")) + "</button>" : "") +
      " <span class=sub id=" + esc(section.name) + "-said></span></div>";
  });
  document.querySelectorAll("[data-save]").forEach(button => {
    button.onclick = () => saveSection(button.dataset.save);
  });
  document.querySelectorAll("[data-test]").forEach(button => {
    button.onclick = () => testSection(button.dataset.test);
  });
}

async function boot(){
  applyAppearance();
  drawTopbar();
  try {
    await draw();
  } catch(error){
    SECTIONS.forEach(section => {
      $(section.name).innerHTML = "<div class=err>" + esc(error) + "</div>";
    });
  }
}
'''

# ---------------------------------------------------------------------------- panel.js

DEFAULTS_JS = r'''// ---------------------------------------------------------------- where a default comes from
//
// Three terms, in order: this browser's own choice, then the host's default, then the factory
// setting. The middle one was missing - `applyAppearance()` read localStorage and fell back to the
// literals `dark`, `comfortable` and 60, and `lang` fell back to `uk`, so
// /var/lib/review-server/settings.json held an appearance default that no fresh browser ever read.
// The defaults arrive in the document (`page_body` writes them in), not from a fetch, so the first
// paint is already right.
const LOCAL_PREFIX = "dash.";
const FACTORY = {theme: "dark", density: "comfortable", refresh: 60, lang: "uk"};
const PANEL_DEFAULTS = (() => {
  const meta = document.querySelector("meta[name=panel-defaults]");
  try {
    return JSON.parse((meta && meta.content) || "{}") || {};
  } catch(error){
    return {};                                       // a broken default is not worth a broken page
  }
})();

// Not called `mine`: two functions on the providers page declare a local `const mine`, and a helper
// this file's own functions rely on must not be shadowable by a page that never calls it.
function setting(key){
  const stored = localStorage.getItem(LOCAL_PREFIX + key);
  if(stored !== null && stored !== "") return stored;
  const said = PANEL_DEFAULTS[key];
  return (said === undefined || said === null || said === "") ? FACTORY[key] : said;
}

// The language switch keeps its own key, which predates the prefix and is carried across the
// hand-over to the https origin under that name.
let lang = localStorage.getItem("reviewLang") || PANEL_DEFAULTS.lang || FACTORY.lang;
'''

APPEARANCE_JS = '''function applyAppearance(){
  const theme = setting("theme");
  const dark = theme === "dark" || (theme === "system" && window.matchMedia &&
    window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.documentElement.dataset.density = setting("density");
}

function refreshSeconds(){
  const value = Number(setting("refresh"));
  return Number.isFinite(value) ? value : FACTORY.refresh;
}
'''


def cut(lines, first, last, expect_first, expect_last, replacement):
    """Replace lines[first-1 .. last-1] after checking both ends say what they should."""
    got_first, got_last = lines[first - 1].rstrip("\n"), lines[last - 1].rstrip("\n")
    assert got_first.strip() == expect_first.strip(), \
        "line %d is %r, not %r" % (first, got_first, expect_first)
    assert got_last.strip() == expect_last.strip(), \
        "line %d is %r, not %r" % (last, got_last, expect_last)
    lines[first - 1:last] = [replacement] if isinstance(replacement, str) else replacement


def install(path, text, checked):
    if checked:
        ast.parse(text)
    backup = path + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    temporary = path + ".tmp-" + SLUG
    with io.open(temporary, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    shutil.copymode(path, temporary)
    os.replace(temporary, path)
    print("patched %s: %d lines, backup at %s" % (path, text.count("\n"), backup))


def do_server():
    body = io.open(TARGET, encoding="utf-8").read()
    if "def settings_answer(" in body:
        print("review-server: already patched (settings_answer is in place)")
        return
    assert "DEFAULTS_MARK" not in body and "panel_defaults" not in body, "half-patched review-server"
    lines = body.splitlines(True)
    assert len(lines) == 5798, \
        "expected the 5798-line review-server this was written against, got %d" % len(lines)

    # Bottom up, so the line numbers above each edit stay true.
    cut(lines, 5457, 5458,
        'values, _ = settings_read()',
        'return self._json({"schema": SETTINGS_SCHEMA, "values": values})',
        '            return self._json(settings_answer())\n')

    cut(lines, 4027, 4027, '<meta name="panel-token" content="__PANEL_TOKEN__">',
        '<meta name="panel-token" content="__PANEL_TOKEN__">', META)

    # Everything from the first hand-written renderer to the end of boot(): two renderers, two value
    # lookups and two saves become one of each.
    cut(lines, 3846, 4018, 'function heads(){', '}', PAGE_JS)

    cut(lines, 3839, 3839, 'lastResults: "the gateway\'s last answers",',
        'lastResults: "the gateway\'s last answers",',
        '    lastResults: "the gateway\'s last answers",\n'
        '    nothingToSave: "nothing to save - every field already says what it says",\n')

    cut(lines, 3822, 3822, 'lastResults: "останні відповіді шлюзу",',
        'lastResults: "останні відповіді шлюзу",',
        '    lastResults: "останні відповіді шлюзу",\n'
        '    nothingToSave: "нічого зберігати — усі поля вже такі, як показано",\n')

    cut(lines, 3767, 3767, '<meta name="panel-token" content="__PANEL_TOKEN__">',
        '<meta name="panel-token" content="__PANEL_TOKEN__">', META)

    cut(lines, 3177, 3177, '<meta name="panel-token" content="__PANEL_TOKEN__">',
        '<meta name="panel-token" content="__PANEL_TOKEN__">', META)

    cut(lines, 2173, 2179, 'def page_body(text):',
        'return text.replace(TOKEN_MARK, panel_token()).replace(PIN_MARK, PROVIDER_KEY_PIN).encode()',
        PAGE_BODY)

    cut(lines, 2145, 2145, 'PIN_MARK = "__PROVIDER_KEY_PIN__"', 'PIN_MARK = "__PROVIDER_KEY_PIN__"',
        'PIN_MARK = "__PROVIDER_KEY_PIN__"\n'
        '# The host\'s appearance defaults, written into the document so a fresh browser has them\n'
        '# before its first paint rather than one fetch later.\n'
        'DEFAULTS_MARK = "__PANEL_DEFAULTS__"\n')

    # `settings_answer` and `panel_defaults` go after `settings_write`, which is where the rest of the
    # settings machinery is. They call `dash_messenger`, defined further down, at request time.
    cut(lines, 2110, 2111, 'return changed, refused', '',
        '    return changed, refused\n' + SETTINGS_ANSWER)

    cut(lines, 2083, 2086,
        'if item["where"] == "gateway":',
        'continue', WRITE_REFUSES)

    cut(lines, 2067, 2070, 'out = {}', 'return out, stored', READ_SKIPS_SECRETS)

    cut(lines, 2058, 2058, ']', ']', SCHEMA_MESSENGER)

    # The review page last, because it is the lowest line number: all four pages need the defaults,
    # and all four call `applyAppearance()`.
    cut(lines, 656, 656, '<meta name="panel-token" content="__PANEL_TOKEN__">',
        '<meta name="panel-token" content="__PANEL_TOKEN__">', META)

    install(TARGET, "".join(lines), checked=True)


def do_panel_js():
    body = io.open(PANEL_JS, encoding="utf-8").read()
    if "PANEL_DEFAULTS" in body:
        print("panel.js: already patched (PANEL_DEFAULTS is in place)")
        return
    lines = body.splitlines(True)
    assert len(lines) == 603, \
        "expected the 603-line panel.js this was written against, got %d" % len(lines)

    cut(lines, 147, 160, 'function applyAppearance(){', '}', APPEARANCE_JS)

    cut(lines, 145, 145, 'const LOCAL_PREFIX = "dash.";', 'const LOCAL_PREFIX = "dash.";',
        '// LOCAL_PREFIX, FACTORY, PANEL_DEFAULTS and setting() are defined above, because `lang`\n'
        '// needs them at the top of this file.\n')

    cut(lines, 95, 95, 'let lang = localStorage.getItem("reviewLang") || "uk";',
        'let lang = localStorage.getItem("reviewLang") || "uk";', DEFAULTS_JS)

    install(PANEL_JS, "".join(lines), checked=False)


def main():
    do_server()
    do_panel_js()
    return 0


if __name__ == "__main__":
    sys.exit(main())
