"""`rigcore.panel.settings` - what the settings page shows and writes: a view of the registry
(`rigcore.common.settings`, the one owner of every value and of `/var/lib/rig/settings.json`), plus the three
things the registry does not own: /etc/rig.conf, the bridge's .env fields (the bot token, the pinned chat) and
the allowed-users list. Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move`.

`known_projects` deliberately did NOT move, even though it sits in the same physical block as the
functions that did: bridge.py still has its own, independent `known_projects()` (one of the design's
own 5 confirmed-diverged names between the two files, section 8: "reconciled one per commit, as fixes
with tests, not inside a move" - the same reasoning step 31 already gave for `crlf_only_dirt`).
Measured before committing: moving it made `tests/test_rigcore_layers.py::
test_every_name_defined_once_across_bridge_and_rigcore` fail ("panel/settings.py defines
'known_projects', which bridge.py still also defines") - that test has no notion of a legitimate,
independent same-named duplicate (unlike `rig/rigcore-move-check --source review-server`, which does
- see its own docstring). Left as review-server's own function; every reference here reads it lazily
through `_legacy_panel.known_projects()`."""
import hashlib
import io
import json
import os
import re
import time
import subprocess

from rigcore import _legacy_panel
import rigcore.common.clock as _clock
import rigcore.common.filestore as _fs
import rigcore.common.scrub as _scrub
import rigcore.common.secretmask as _secretmask
import rigcore.common.settings as _settings
import rigcore.common.text as _text
import rigcore.panel.stores as _stores
import rigcore.panel.notices as _notices
import rigcore.panel.rooms as _rooms

NOTIFY_BIN = os.environ.get("RIG_NOTIFY_BIN", "/usr/local/bin/rig-notify")


# What the page calls a registry kind. A `page` entry on the Setting overrides it (a text that is a choice).
_PAGE_KIND = {"choice": "choice", "int": "number", "float": "number", "bool": "switch", "text": "textarea",
              "time": "text", "ids": "text"}
# One page field per project and per project-scope key: its page key prefix and the registry key behind it.
_PROJECT_FIELDS = (("policy__", "project.level"), ("parallel__", "project.parallel_rooms"),
                   ("safe__", "project.parallel_safe"), ("priority__", "project.priority"), ("fixes__", "project.review_fixes"))


def registry_schema():
    """The registry's rig-wide keys as the page's schema entries. Page-only fields (section, widget, placeholder,
    heading) ride in `Setting.page`; nothing is declared twice."""
    out = []
    for item in _settings.SETTINGS:
        if item.scope == "project":
            continue
        entry = {"key": item.key, "kind": _PAGE_KIND[item.kind], "where": "browser" if item.scope == "browser" else "host",
                 "uk": item.uk, "en": item.en, "default": item.default, "reload": item.reload}
        for name in ("hint_uk", "hint_en", "confirm_uk", "confirm_en"):
            if getattr(item, name):
                entry[name] = getattr(item, name)
        if item.confirm_at is not None:
            entry["confirm_at"] = item.confirm_at
        if item.kind in ("int", "float") and item.min is not None:
            entry.update(min=item.min, max=item.max)
        if item.choices:
            entry["choices"] = [{"value": value, "uk": uk, "en": en} for value, uk, en in item.choices]
        entry.update(item.page)
        for name in ("head_uk", "head_en", "placeholder_uk"):
            if getattr(item, name):
                entry[name] = getattr(item, name)
        if item.placeholder_en:
            entry["placeholder"] = item.placeholder_en
        out.append(entry)
    return out
def project_policy_schema():
    """Four schema entries per known project - the automation level, the parallel-room limit, the parallel-safe
    flag and the priority - from the registry's project keys. A project created after this page loaded is not among them until
    the next load: the policy is decided here, never read off whatever a branch happens to contain."""
    out = []
    for project in _legacy_panel.known_projects():
        for prefix, key in _PROJECT_FIELDS:
            item = _settings.BY_KEY[key]
            entry = {"section": "projects", "key": prefix + project, "kind": _PAGE_KIND[item.kind], "where": "project",
                     "project": project, "policy_field": key.split(".", 1)[1], "default": item.default,
                     "uk": project if item.kind == "choice" else "%s: %s" % (item.uk.lower(), project),
                     "en": project if item.kind == "choice" else "%s: %s" % (item.en.lower(), project)}
            if item.choices:
                entry["choices"] = [{"value": value, "uk": uk, "en": en} for value, uk, en in item.choices]
            if item.min is not None:
                entry.update(min=item.min, max=item.max)
            out.append(entry)
    return out
def settings_schema():
    """What the page renders: the registry, the fields the registry does not own, and one set per project."""
    return registry_schema() + _legacy_panel.SETTINGS_ELSEWHERE + project_policy_schema()
def rig_conf_get(name, fallback=""):
    """One value out of /etc/rig.conf, with the precedence `rigconf.get` gives it.

    The environment wins here too, and it has to: if this page reported the file's value while the
    readers were seeing an override, it would be confidently wrong about the only thing it is for.
    The reader and the writer of the file are both `rigconf`, so they cannot drift apart.
    """
    return _legacy_panel.rigconf.get(name, fallback)
def rig_conf_write(values):
    """Set keys in /etc/rig.conf, leaving every other line exactly as it was.

    The file is prose, each value carries the comment that explains it, and other programs source it:
    `rigconf` is the one writer, it quotes what it writes, and it refuses a name that is assigned twice.
    """
    changed, refused, changes = {}, {}, {}
    for key, value in (values or {}).items():
        name = _legacy_panel.RIG_CONF_KEYS.get(key)
        if not name:
            refused[key] = "not a /etc/rig.conf setting"
            continue
        value = str(value).strip()
        # This value lands inside a model's brief, so it is a code or a name (`uk`, `en`, `deutsch`), not a sentence.
        if value and not re.match("^[A-Za-z][A-Za-z0-9 _-]{0,39}$", value):
            refused[key] = "a language is a short code or name - letters, digits, spaces, - and _"
            continue
        if rig_conf_get(name) == value:
            continue
        changes[name] = value
        changed[key] = value
    if not changes:
        return changed, refused

    error = _legacy_panel.rigconf.set_values(changes)
    if error:
        return {}, {"the file": error}
    return changed, refused
def settings_read():
    """(the value of every page field, the raw store). A registry key is whatever `get()` says is in force."""
    out = {}
    for item in settings_schema():
        if item.get("secret"):
            # A secret has no value in an outbound answer, ever. The page is told `present` and a
            # length by `settings_answer`; the value itself only ever travels inbound.
            continue
        if item.get("where") == "project":
            out[item["key"]] = _settings.get("project." + item["policy_field"], item["project"])
        elif item["key"] in _settings.BY_KEY:
            out[item["key"]] = _settings.get(item["key"])
        else:
            out[item["key"]] = item.get("default")
    return out, _settings.read_store()
def settings_write(values, who="panel"):
    """Apply what the browser sent, in one write to the registry. Returns (what changed, what was refused)."""
    known = {item["key"]: item for item in settings_schema()}
    changed, refused, plain, per_project, back = {}, {}, {}, {}, {}
    destinations = None
    for key, value in (values or {}).items():
        item = known.get(key)
        if not item:
            refused[key] = "no such setting"
            continue
        if item["where"] == "project":
            registry_key = "project." + item["policy_field"]
            per_project.setdefault(item["project"], {})[registry_key] = value
            back[(item["project"], registry_key)] = key
        elif key in _settings.BY_KEY:
            if item.get("choices_from") == "notice_destinations":
                destinations = destinations or [choice["value"] for choice in _notices.notice_destinations()]
                if value not in destinations:
                    refused[key] = "not one of %s" % ", ".join(destinations)
                    continue
            plain[key] = value
            back[(None, key)] = key
        else:
            # `gateway` is applied on the gateway and travels as an encrypted request; `bridge` is
            # written by `messenger_apply` into the bridge's own .env. Either way this is not the
            # door, and a secret must not have a second one.
            refused[key] = "this one is not written through here - it is applied on the %s" % item["where"]
    writes = ([(None, plain)] if plain else []) + list(per_project.items())
    for project, asked in writes:
        done, why = _settings.write(asked, who, project)
        changed.update({back[(project, key)]: value for key, value in done.items()})
        refused.update({back.get((project, key), key): reason for key, reason in why.items()})
    return changed, refused
def settings_undo(key, who="panel"):
    """Put a registry key back to what its newest change replaced. Returns (what changed, what was refused)."""
    return _settings.undo(key, who)
def settings_answer():
    """The one answer the settings page renders from.

    Two things a literal schema cannot carry. The messenger's chat list is whatever the bridge has
    learned, so `choices_from` is resolved here; and a secret is served as `present` plus a length,
    never as a value - which is what makes grepping the served page for the token find nothing.
    """
    values, stored_now = settings_read()
    said = dash_messenger()
    # rig-panel-2026-09-24: with no bot token and no stored choice, the honest default is the panel alone.
    if not said.get("token_present") and not stored_now.get("platform"):
        values["platform"] = "none"
    # The one value that lives in the bridge's .env rather than in settings.json.
    values["chat"] = (said.get("allowed") or [""])[0]
    # Not from .env: a running bridge cannot see that file at all. See `users_write`.
    values["allowed_users"] = ", ".join(said.get("allowed_users") or [])
    for key, name in _legacy_panel.RIG_CONF_KEYS.items():
        values[key] = rig_conf_get(name)
    schema = []
    for item in settings_schema():
        item = dict(item)
        if item.get("choices_from") == "notice_destinations":
            item.pop("choices_from")
            item["choices"] = _notices.notice_destinations()
        if item.pop("choices_from", "") == "bridge_chats":
            item["choices"] = [dict(value="", **_text.both_languages("panel.settings.bridge_chat.unpinned"))]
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
            **{item.key: item.owner for item in _settings.SETTINGS if item.owner},
            # What actually reads each value, per field, because who reads it decides whether
            # setting it does anything. The four appearance keys had "nothing reads this yet" under
            # them, which stopped being true the moment panel.js started falling back to them.
            "theme": "panel.js applyAppearance() on all four pages - this is the default a browser "
                     "with nothing stored starts from",
            "density": "panel.js applyAppearance() on all four pages - the default for a fresh "
                       "browser",
            "lang": "panel.js, as the language a browser starts in until it uses the EN/UK switch",
            "refresh": "panel.js refreshSeconds(), which drives the dashboard's refresh timer",
            "filter": "the review page, as the chip it opens on when this browser has not picked one",
            "platform": reads.get("platform", ""),
            "token": reads.get("token", ""),
            "chat": reads.get("chat", ""),
            "allowed_users": "the bridge reads it live - allowed_users() in bridge.py, on every "
                             "privileged button and command, with nothing restarted",
            "default_lang": "the brief of a room dispatched from this panel, and only there - "
                            "dispatch_task() through brief_language()",
            "notify_chat": "rig-notify on every host (litellm-usage-push carries this file to the gateway "
                           "and the hypervisor every 15 min): the one chat or topic a notice goes to",
            "notify_models": "rig-notify, category models: model-guard, model-repair, model-refusals, "
                             "model-health, quality-index-build, model-watch-notify",
            "notify_holds": "rig-notify, category holds: canvas-lane-follow",
            "notify_rooms": "rig-notify, category rooms: room-outcome-audit, rig-autodispatch, rig-idle-alarm, "
                            "shared-checkout-write-watch, oh-conversation-monitor",
            "notify_reviews": "the bridge's gate (tg() in bridge.py): verdict and merge cards, the notes "
                              "under them, merge outcomes - and rig-notify, category reviews",
            "notify_worktrees": "rig-notify, category worktrees: sk-worktree-rooms",
            "notify_overseer": "rig-notify, category overseer: rig-overseer",
            "notify_sites": "rig-notify, category sites: site-watch",
            "notify_updates": "rig-notify, category updates: rig-update, stack-update, rig-hv-pull",
            "notify_routing": "rig-notify, category routing: model-daily-cap, model-autoroute, model-plan, "
                              "litellm-unpin",
            "notify_infra": "rig-notify, category infra: rig-unit-failed, litellm-engine-watch, "
                            "litellm-snapshot, litellm-reload, rig-vhost-nfs-guard, rig-pvestatd-probe, "
                            "rig-mega-mount-guard, rig-gateway-watch, rig-host-memory, mega-revert-watch",
            "notify_security": "rig-notify, category security: rig-carry-tools (a key-shaped string)",
            "quiet_hours": "rig-notify on every host: Telegram waits for one digest; critical goes through",
            "quiet_from": "rig-notify, HH:MM Europe/Kyiv",
            "quiet_to": "rig-notify, HH:MM Europe/Kyiv",
            "starting_instruction": "every room this panel dispatches - dispatch_task() - and every room "
                                    "the Telegram bridge dispatches - starting_instruction() in "
                                    "rigcore.dispatch, off the registry's own store",
        },
        "notice": {"goes_to": said.get("goes_to") or "", "pinned": bool(said.get("pinned"))},
        "history": _settings.history(20),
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
    out = {item.key: values.get(item.key) for item in _settings.SETTINGS if item.page.get("section") == "appearance"}
    # rig-panel-70: the gate, told to panel.js once at first paint through the channel that already
    # exists rather than through a second one. Not a setting - nothing in the registry carries this
    # key, so `setting()` never reaches it and the settings page never offers it; it is a fact about
    # how this host is configured, and the page is told it the same way it is told the theme.
    out["rooms"] = _rooms.rooms_present()
    # 2026-10-06: the three links out of the top bar come from /etc/rig.conf and nowhere else. They were
    # `http://canvas.local/canvas/` and `http://code.local` written into panel.js, which put a link to a
    # code-server on every rig, installed or not (it is installed by hand), and gave a rig whose canvas sits
    # elsewhere a dead link. A key that is absent or empty is "nothing to link to"; panel.js drops the link.
    # The canvas link is also dropped when the rooms half is off - that is panel.js's own gate.
    out["gateway_ui"] = rig_conf_get("GATEWAY_UI_URL", "").strip()
    out["canvas_ui"] = rig_conf_get("CANVAS_UI_URL", "").strip()
    out["code_ui"] = rig_conf_get("CODE_URL", "").strip()
    # The owner's time zone, an IANA name (`RIG_TZ`, else this host's own): panel.js reads every clock time and every calendar day in it
    # through `Intl.DateTimeFormat`, never in the browser's zone and never in a fixed offset - the offset of Kyiv moves on 2026-10-25.
    out["tz"] = _clock.zone_name()
    return out
def bridge_chats():
    """The chats the bridge has learned, so a destination can be picked rather than typed.

    A binding key is either a chat (`-1004363991898`) or a chat and a topic inside it
    (`-1004363991898:8624`); the topic carries the name a person would recognise.
    """
    state = _stores.bridge_state()
    if not state:
        return []                                                  # nothing to pick from
    found = {}
    for key, row in (state.get("bindings") or {}).items():
        chat = str(key).split(":")[0]
        entry = found.setdefault(chat, {"id": chat, "topics": [], "projects": []})
        name = str((row or {}).get("topic_name") or "").strip()
        if ":" in str(key) and name:
            entry["topics"].append(name[:60])
        for project in ((row or {}).get("projects") or []):
            if project not in entry["projects"]:
                entry["projects"].append(str(project))
    return sorted(found.values(), key=lambda row: row["id"])
def bridge_users():
    """The ids allowed to act, read the way the bridge reads them."""
    said = _fs.read_json(_legacy_panel.BRIDGE_USERS_FILE, {}, dict)                   # absence means "not set"
    return [str(user).strip() for user in (said.get("users") or []) if str(user).strip()]
def users_write(ids):
    """Write the allowlist where the bridge reads it. "" on success, else what went wrong.

    0644, unlike the token beside it: the bridge runs as another uid inside its container and has to be
    able to read this. That is safe in a way the token is not - a Telegram user id is a name, not a
    credential, and this file grants nothing to whoever reads it. It is the same reason this one value
    may travel back to the browser while the token never does.
    """
    body = json.dumps({"users": ids, "written": int(time.time()),
                       "by": "review-server, the settings page"}, ensure_ascii=False, indent=1)
    temporary = _legacy_panel.BRIDGE_USERS_FILE + ".panel-tmp"
    try:
        os.makedirs(os.path.dirname(_legacy_panel.BRIDGE_USERS_FILE), exist_ok=True)
        with io.open(temporary, "w", encoding="utf-8", newline=_legacy_panel.NEWLINE) as handle:
            handle.write(body + _legacy_panel.NEWLINE)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o644)
        os.replace(temporary, _legacy_panel.BRIDGE_USERS_FILE)
    except OSError as error:
        return str(error)[:120]
    return ""
def dash_messenger():
    """What the messenger is set to, without ever handing back the token."""
    stored = _settings.read_store()
    token = _legacy_panel.env_get(_legacy_panel.BRIDGE_ENV, "TG_BOT_TOKEN")
    named = [part.strip() for part in (_legacy_panel.env_get(_legacy_panel.BRIDGE_ENV, "TG_ALLOWED_CHATS") or "").split(",")
             if part.strip()]
    learned = bridge_chats()
    # The same resolution `model-watch-notify` does, so the page shows where a notice would really go.
    goes_to = str(stored.get("notify_chat") or "") or _notices.notice_default_chat() or \
        (named[0] if named else (learned[0]["id"] if learned else ""))
    return {
        "token_present": bool(token),
        "token_len": len(token),
        "chats": learned,
        "allowed": named,
        "allowed_users": bridge_users(),
        "goes_to": goes_to,
        "pinned": bool(named),
        "platform": str(stored.get("platform") or ("telegram" if token else "none")),
        # Three, not four. `reviews` was removed: no script on this host sends review cards, so the
        # switch gated nothing. Each of these three names a script that reads it.
        "events": {name: bool(stored.get("notify_" + name, True))
                   for name in _notices.NOTIFY_EVENTS},
        "reads": _legacy_panel.MESSENGER_READERS,
        "env_file": _legacy_panel.BRIDGE_ENV,
    }
def known_secret_values():
    """The secrets this host holds right now (gateway key, bot token, panel token, the IDE key, the management key), for
    `scrub.mask_known`: what an answer or an actions.log line is passed through on its way out. A source that cannot be read is skipped."""
    out = []
    for read in (lambda: _legacy_panel.litellm_key(), lambda: _legacy_panel.panel_token(), lambda: _legacy_panel.ide_key_value(),
                 lambda: _legacy_panel.room_keys.token(),    # the restricted management key this host asks the gateway with
                 lambda: _legacy_panel.env_get(_legacy_panel.BRIDGE_ENV, "TG_BOT_TOKEN")):
        try:
            out.append(read())
        except Exception:                                      # noqa: BLE001 - a guard never fails the answer it guards
            continue
    return out


def secret_tag(value):
    """What may be said about a value that is not to be printed: its length and the start of its md5."""
    value = str(value or "")
    return "%d characters, md5 %s" % (len(value), hashlib.md5(value.encode("utf-8")).hexdigest()[:8])


def tls_address(host_header, port):
    """`https://<the host the request was sent to>:<port>`, or "" - the address to name when a secret was sent in clear.
    The Host header is the caller's own, so only characters of a host name or an address survive."""
    host = re.sub(r"[^A-Za-z0-9.\-\[\]:]", "", str(host_header or ""))[:80]
    host = host[:host.find("]") + 1] if host.startswith("[") else host.split(":")[0]
    return "https://%s:%d" % (host, int(port)) if host else ""


def _hide(text, token):
    """`text` with the bot token and anything key-shaped taken out (an upstream error can quote the URL it called)."""
    text = str(text)
    return _scrub.mask_known(text.replace(token, "<token>") if token else text, [token])


def messenger_test(data, caller=None):
    """Send one message and report what Telegram said about it."""
    token = _legacy_panel.env_get(_legacy_panel.BRIDGE_ENV, "TG_BOT_TOKEN")
    where = str(data.get("chat") or "") or dash_messenger()["goes_to"]
    if not token:
        return {"ok": False, "error": "no TG_BOT_TOKEN in " + _legacy_panel.BRIDGE_ENV}, 409
    if not where:
        return {"ok": False, "error": "no chat to send to - pick one first"}, 409
    text = ("panel test: the settings page sent this to check that the messenger answers. "
            "Nothing is wrong.")
    # One door for Telegram: the message goes out through rig-notify (the sender every host has), not a raw POST of its own.
    # A bare chat that is the rig's forum is its General, so it becomes the rig topic.
    rig = str(_settings.get("rig_topic") or "")
    if rig and ":" not in where and rig.split(":")[0] == where:
        where = rig
    try:
        done = subprocess.run([NOTIFY_BIN, "--self-test", "--json", "--source", "panel-settings", "--to", where, text],
                              capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, LITELLM_ENV=_legacy_panel.BRIDGE_ENV))
        said = json.loads((done.stdout.strip().splitlines() or ["{}"])[-1])
    except Exception as error:                                 # noqa: BLE001 - a test is not a crash
        _legacy_panel.note_action("messenger test", "chat (%s)" % secret_tag(where),
                                  {"ok": False, "error": _hide(error, token)[:120]}, caller=caller)
        return {"ok": False, "error": _hide(error, token)[:160]}, 200
    if said.get("telegram") == "sent":
        _legacy_panel.note_action("messenger test", "chat (%s)" % secret_tag(where), {"ok": True}, caller=caller)
        ids = said.get("message_ids") or []
        return {"ok": True, "said": "delivered to the chat (%s) as message %s" % (secret_tag(where), ids[0] if ids else "?")}, 200
    body = _hide(said.get("detail") or said.get("telegram") or "no answer", token)
    _legacy_panel.note_action("messenger test", "chat (%s)" % secret_tag(where), {"ok": False, "error": body[:120]}, caller=caller)
    return {"ok": False, "error": "Telegram answered: %s" % body[:160]}, 200
def messenger_apply(data, caller=None, secure=False, secure_url=""):
    """Save what the tools read, or send one message and report what came back.

    A bot token is taken only from a request that arrived on the TLS listener (`secure`); on the plain port it is
    refused before anything is written, and the answer names `secure_url`. Nothing here ever says a secret back."""
    action = str(data.get("action") or "save")
    if action == "test":
        return messenger_test(data, caller=caller)
    if action != "save":
        return {"ok": False, "error": "action must be save or test"}, 400

    did, changes = [], {}
    token = str(data.get("token") or "").strip()
    if token and not secure:
        said = _text.both_languages("panel.settings.token_needs_https" if secure_url else "panel.settings.token_no_https",
                                    url=secure_url)
        _legacy_panel.note_action("messenger save REFUSED", "settings",
                                  {"ok": False, "error": "a token arrived on the plain listener (%d characters)" % len(token)},
                                  caller=caller)
        return {"ok": False, "error": said["en"], "error_uk": said["uk"], "https": secure_url}, 400
    if token:
        # Shape only. Telegram is the authority on whether a token works, and the test button asks it.
        if not re.fullmatch(_secretmask.BOT_TOKEN, token):
            return {"ok": False, "error": "that does not look like a bot token (digits:secret)"}, 400
        changes["TG_BOT_TOKEN"] = token
        did.append("TG_BOT_TOKEN replaced (%d characters)" % len(token))
    if "chat" in data:
        chat = str(data.get("chat") or "").strip()
        if chat and not re.match("^-?[0-9]+$", chat):
            return {"ok": False, "error": "a chat id is a number, optionally negative"}, 400
        changes["TG_ALLOWED_CHATS"] = chat
        did.append(("TG_ALLOWED_CHATS pinned (%s)" % secret_tag(chat)) if chat
                   else "TG_ALLOWED_CHATS cleared - the notifier falls back to the learned chat")
    if "allowed_users" in data:
        asked = str(data.get("allowed_users") or "")
        ids = [part.strip() for part in asked.replace(";", ",").replace(chr(10), ",").split(",")
               if part.strip()]
        wrong = [number for number, one in enumerate(ids, 1) if not re.match("^[0-9]{3,}$", one)]
        if wrong:
            # The place in the list, never the text: whatever was typed there may be a token pasted into the wrong box.
            return {"ok": False, "error": "a Telegram user id is digits - entry %d is not" % wrong[0]}, 400
        seen_ids, kept = set(), []
        for one in ids:
            if one not in seen_ids:
                seen_ids.add(one)
                kept.append(one)
        failed = users_write(kept)
        if failed:
            _legacy_panel.note_action("messenger save", _legacy_panel.BRIDGE_USERS_FILE, {"ok": False, "error": failed}, caller=caller)
            return {"ok": False, "error": failed}, 500
        did.append(("who may act: %d listed, in effect from the next message" % len(kept)) if kept
                   else "who may act: cleared - every member of an allowed chat may act again")
    if changes:
        failed = _legacy_panel.env_set(_legacy_panel.BRIDGE_ENV, changes)
        if failed:
            _legacy_panel.note_action("messenger save", _legacy_panel.BRIDGE_ENV, {"ok": False, "error": failed}, caller=caller)
            return {"ok": False, "error": failed}, 500

    # The platform and the event switches stay on this host, next to the panel's other state, and are
    # read by the three notifiers before each sends. `MESSENGER_READERS` names them and the page prints
    # that per field, so a reader can see what a switch actually reaches.
    notice = {}
    if data.get("platform"):
        # Refused rather than stored: a value none of the three readers understands would silence them
        # by accident, and "it is set and nothing arrives" is the failure this page exists to prevent.
        asked = str(data["platform"])[:20]
        if asked not in ("telegram", "ntfy", "none"):
            return {"ok": False, "error": "platform must be telegram, ntfy or none"}, 400
        notice["platform"] = asked
        did.append("platform = " + asked)
    for name in _notices.NOTIFY_EVENTS:
        asked = (data.get("events") or {}).get(name)
        if isinstance(asked, bool):
            notice["notify_" + name] = asked
            did.append("notify_%s = %s" % (name, "on" if asked else "off"))
    if notice:
        _, refused = _settings.write(notice, "panel")
        if refused:
            return {"ok": False, "error": str(refused)[:120]}, 500
    # What changed, never what it changed to where that is a secret.
    _legacy_panel.note_action("messenger save", "settings", {"ok": True, "did": did}, caller=caller)
    return {"ok": True, "did": did or ["nothing to change"]}, 200
__all__ = ['bridge_chats', 'bridge_users', 'dash_messenger', 'known_secret_values', 'messenger_apply', 'messenger_test', 'panel_defaults', 'project_policy_schema', 'registry_schema', 'rig_conf_get', 'rig_conf_write', 'secret_tag', 'settings_answer', 'settings_read', 'settings_schema', 'settings_undo', 'settings_write', 'tls_address', 'users_write']
