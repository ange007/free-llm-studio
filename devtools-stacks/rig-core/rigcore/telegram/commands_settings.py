"""`rigcore.telegram.commands_settings` - the commands that change what a topic costs and may touch: `/tools`, `/backend`, `/lang`,
`/project`, `/tier`, `/profile`, `/confirm`, `/yes` and `/no`, and `/models` (the tiers and their daily ceilings). Each is
`cmd_<word>(chat_id, text, thread, cmd, rest)`; `commands.COMMAND_HANDLERS` maps the word to it.

Layer 12, the Telegram package.
"""
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
import rigcore.common.laneroles as _laneroles
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import dispatch as _dispatch
from rigcore import gateway as _gateway
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.telegram.commands as _commands


# The roles a person chooses between. Everything else LiteLLM exposes is a link in a fallback chain:
# useful to the router, noise in a menu. `/tier all` still lists the lot.
# The tiers a person actually picks. Everything else is a link inside a fallback chain: real, reachable by
# name, and noise in a list you read on a phone.
TIER_ROLES = _laneroles.lanes("menu")             # the one reader of lane roles (`common.laneroles`)


def paid_profiles(profiles, rows=None):
    """The profiles whose lane the gateway lists and does not say is free in EVERY deployment (`ladder.lane_is_free`: the planner's price class on each row) -
    paid models live behind their own word: they cost money, so choosing one should be deliberate. Not a list of names: a lane's name proves nothing about its
    price. `rows`: `gateway.litellm_tiers()`, asked when not given; with no answer from the gateway there is no way to say which are paid, and none is listed."""
    rows = _gateway.litellm_tiers() if rows is None else rows
    listed = {_ladder.base_lane(r.get("alias")) for r in rows}
    return [x for x in profiles if _ladder.base_lane(x.get("name")) in listed and not _ladder.lane_is_free(rows, x.get("name"))]


POLICIES = {
    "never": {"kind": "NeverConfirm"},
    "always": {"kind": "AlwaysConfirm"},
    "risky": {"kind": "ConfirmRisky", "threshold": "MEDIUM", "confirm_unknown": True},
}

# what each alias is for; the model name alone does not say whether it plans or codes
ROLE_OF_MODEL = {
    "plan": "планування (найсильніша, безкоштовна)",
    "review": "рев\u2019ю коду",
    "reasoning": "щоденна робота, багато кроків",
    "bulk": "масова механічна робота",
    "plan-paid": "платний запас для планування",
    "review-paid": "платний запас для рев\u2019ю",
}


def cmd_tools(chat_id, text, thread, cmd, rest):
    """The command `/tools`."""
    key = _text.bkey(chat_id, thread)
    want = rest.strip().lower()
    if not want:
        cur = _records.binding_tools(key)
        lines = ["Набір інструментів топіка: **%s**" % cur, ""]
        for name, p in _dispatch.TOOL_PROFILES.items():
            mark = " ←" if name == cur else ""
            lines.append("%-9s %s%s" % (name, p["why"], mark))
            lines.append("          тули: %s" % ", ".join(p["tools"]))
            lines.append("          mcp:  %s" % (", ".join(p["mcp"]) or "немає"))
        lines.append("")
        lines.append("Змінити: /tools backend")
        lines.append("Схеми інструментів ідуть у КОЖНОМУ запиті, тож зайві коштують токенів:")
        lines.append("браузер ~2300, context7 ~1253, serverkit ~1043, websearch ~443.")
        if _backend.cur_backend() != "canvas":
            lines.append("")
            lines.append("Увага: цей топік на легасі, де набір спільний для всіх розмов —")
            lines.append("значення збережеться, але подіє лише в топіках на canvas.")
        _notify.say2(chat_id, thread, _common.NL.join(lines))
        return
    if want not in _dispatch.TOOL_PROFILES:
        _notify.say2(chat_id, thread, "Є лише: %s" % ", ".join(_dispatch.TOOL_PROFILES))
        return
    # a topic preference, not a property of a conversation: /new reads it when creating one
    if not (_records._bindings_of(key) or {}).get(key):
        with _state.LOCK:
            _records.put_binding(key, {"conversation_id": None, "last_ts": None, "named": False})
            _state.save_state(_state.STATE)
    _records.set_binding_tools(key, want)
    p = _dispatch.TOOL_PROFILES[want]
    _notify.say2(chat_id, thread, "Набір: **%s** — %s%sТули: %s%sMCP: %s%sДіє на нові розмови тут." % (
        want, p["why"], _common.NL, ", ".join(p["tools"]), _common.NL,
        ", ".join(p["mcp"]) or "немає", _common.NL))


def cmd_backend(chat_id, text, thread, cmd, rest):
    """The command `/backend`."""
    key = _text.bkey(chat_id, thread)
    b = (_records._bindings_of(key) or {}).get(key)
    dropped = was = None
    want = rest.strip().lower()
    if not want:
        lines = ["Бекенд цього топіка: **%s**" % (
            (b or {}).get("backend") or _config.DEFAULT_BACKEND)]
        lines.append("")
        for name, cfg in _config.BACKENDS.items():
            lines.append("%-7s %s (%s)" % (name, cfg["base"], cfg["label"]))
        lines.append("")
        lines.append("Змінити: /backend app або /backend canvas")
        lines.append("Діє на нові розмови в цьому топіку; наявна лишається там, де створена.")
        _notify.say2(chat_id, thread, _common.NL.join(lines))
        return
    if want not in _config.BACKENDS:
        _notify.say2(chat_id, thread, "Є лише: %s" % ", ".join(_config.BACKENDS))
        return
    with _state.LOCK:
        if b is None:
            _records.put_binding(key, {"conversation_id": None, "backend": want,
                                       "last_ts": None, "named": False})
        else:
            was = b.get("backend") or _config.DEFAULT_BACKEND
            dropped = b.get("conversation_id") if was != want else None
            b["backend"] = want
            if dropped:
                # the conversation lives on the old backend; keeping the id here would stream it
                b["conversation_id"] = None
                b["last_ts"] = None
                b["named"] = False
        _state.save_state(_state.STATE)
    _backend.use_backend(want)
    lines = ["Бекенд топіка: **%s** (%s)" % (want, _config.BACKENDS[want]["base"])]
    if b is not None and dropped:
        lines.append("")
        lines.append("Розмову `%s` лишив на **%s** — вона нікуди не зникла." % (dropped[:8], was))
        lines.append("Тут тепер порожньо: /new щоб почати нову, або /use <id> щоб підхопити "
                     "наявну на цьому бекенді.")
    else:
        lines.append("Нові розмови тут піднімаються там.")
    _notify.say2(chat_id, thread, _common.NL.join(lines))


def cmd_lang(chat_id, text, thread, cmd, rest):
    """The command `/lang`."""
    # Same idea as /backend just above: no argument reports the current choice, an argument sets
    # it. One global (set_lang()/lang()), not per-topic like /backend's binding - see the language
    # section's own docstring for why a per-chat language would be over-engineering here.
    want = rest.strip().lower()
    if not want:
        _notify.say2(chat_id, thread, _i18n.tr("lang_status", _i18n.lang(), _config.DEFAULT_LANG))
        return
    try:
        _i18n.set_lang(want)
    except ValueError:
        _notify.say2(chat_id, thread, _i18n.tr("lang_bad_value"))
        return
    _notify.say2(chat_id, thread, _i18n.tr("lang_set", want))


def cmd_project(chat_id, text, thread, cmd, rest):
    """The command `/project`."""
    key = _text.bkey(chat_id, thread)
    if not _records.binding(chat_id, thread):
        _notify.say2(chat_id, thread, "Спершу /active <id> або /new.")
        return
    args = [a.strip().lstrip("/").replace("workspace/", "") for a in rest.split() if a.strip()]
    if not args:
        cur = _records.binding_projects(key)
        lines = ["Проекти цієї розмови: %s" % (", ".join(cur) if cur else "не задано"), ""]
        lines.append("Задати: /project <назви через пробіл>, як у списку нижче")
        lines.append("Прибрати: /project -")
        lines.append("Доступні: " + _commands._known_projects_hint())
        _notify.say2(chat_id, thread, _common.NL.join(lines))
        return
    if args == ["-"]:
        _records.set_binding_projects(key, [])
        _notify.say2(chat_id, thread, "Контекст проектів прибрано.")
        return
    unknown = [a for a in args if a not in _git.known_projects()]
    if unknown:
        _notify.say2(chat_id, thread, "Невідомі: %s%sДоступні: %s" % (
            ", ".join(unknown), _common.NL, _commands._known_projects_hint()))
        return
    _records.set_binding_projects(key, args)
    _notify.say2(chat_id, thread, "Проекти цієї розмови: %s%sДодаю це в кожне повідомлення." % (
        ", ".join(args), _common.NL))


def cmd_tier(chat_id, text, thread, cmd, rest):
    """The command `/tier`."""
    key = _text.bkey(chat_id, thread)
    b = _records.binding(chat_id, thread)
    lst, _ = _dispatch.profiles()
    names = [x.get("name") for x in lst]
    want = rest.strip().lower()
    if not want or want in ("all", "paid"):
        if want == "all":
            shown = lst
        elif want == "paid":
            shown = paid_profiles(lst)
        else:
            shown = [x for x in lst if x.get("name") in TIER_ROLES]
        hidden = len(lst) - len(shown)
        rows = ["/tier %-22s %s" % (x.get("name"), x.get("model")) for x in shown]
        tail = ("%s%s(%d інших: /tier paid — платні, /tier all — усі, разом із ланками ланцюжків)"
                % (_common.NL, _common.NL, hidden) if hidden > 0 and want == "" else "")
        if want == "paid":
            tail = "%s%s(гроші витрачаються з першого виклику — стеля стоїть на кожній моделі)" % (_common.NL, _common.NL)
        _notify.say2(chat_id, thread, "Рівень цього топіка: %s%s%s%s%s" % (
            _records.binding_tier(key) or "як у розмови", _common.NL, _common.NL, _common.NL.join(rows), tail))
        return
    name = rest.strip().split()[0]
    if name not in names:
        # Printing all fifty-five aliases here is the wall of text the short list exists to avoid.
        _notify.say2(chat_id, thread, "Немає такого рівня. Основні: %s.%s`/tier paid` — платні, "
                              "`/tier all` — усі %d." % (", ".join(TIER_ROLES), _common.NL, len(names)))
        return
    _records.set_binding_tier(key, name)
    msg = "Рівень топіка: %s. Нові розмови тут будуть на ньому." % name
    if b:
        try:
            r = _dispatch.switch_profile(b["conversation_id"], name)
            msg += "%sПоточну теж перемкнув: %s" % (_common.NL, r.get("model") or name)
        except Exception as e:
            msg += "%sПоточну не перемкнув: %s" % (_common.NL, str(e)[:160])
    _notify.say2(chat_id, thread, msg)


def cmd_models(chat_id, text, thread, cmd, rest):
    """The command `/models`."""
    rows = _gateway.litellm_tiers()
    if not rows:
        _notify.say2(chat_id, thread, "LiteLLM не відповів або ключ не заданий.")
        return
    paid = [r for r in rows if r["costs"]]
    free = [r for r in rows if not r["costs"]]
    out = ["**Платні** (зі стелею на добу):", "%s" % _text.FENCE]
    for r in paid[:12]:
        cap = ("$%s/%s" % (r["budget"], r["period"])) if r.get("budget") else "без стелі"
        out.append("%-14s %-40s %s" % (r["alias"], r["model"][:40], cap))
    out.append(_text.FENCE)
    out.append("")
    out.append("**Безкоштовні**:")
    out.append(_text.FENCE)
    for r in free[:16]:
        role = ROLE_OF_MODEL.get(r["alias"] or "", "")
        out.append("%-14s %-40s %s" % (r["alias"], r["model"][:40], role))
    out.append(_text.FENCE)
    _notify.say2(chat_id, thread, _common.NL.join(out))


def cmd_profile(chat_id, text, thread, cmd, rest):
    """The command `/profile`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, "Спершу /active <id> або /new.")
        return
    lst, active = _dispatch.profiles()
    want = rest.strip().lower()
    if not want or want in ("all", "paid"):
        if want == "all":
            shown, note = lst, ""
        elif want == "paid":
            shown = paid_profiles(lst)
            note ="%s%s(гроші витрачаються з першого виклику — стеля стоїть на кожній моделі)" % (_common.NL, _common.NL)
        else:
            shown = [x for x in lst if x.get("name") in TIER_ROLES]
            note = ("%s%s(%d інших: /profile paid — платні, /profile all — усі, разом із ланками "
                    "ланцюжків)" % (_common.NL, _common.NL, len(lst) - len(shown)))
        rows = ["/profile %-22s %s" % (x.get("name"), x.get("model")) for x in shown]
        _notify.say2(chat_id, thread,
             "Профілі (натисни, щоб перемкнути цю розмову):%s%s%s%s" % (_common.NL, _common.NL, _common.NL.join(rows), note))
        return
    name = rest.strip().split()[0]
    try:
        r = _dispatch.switch_profile(b["conversation_id"], name)
    except Exception as e:
        _notify.say2(chat_id, thread, "Не перемкнулось: %s" % str(e)[:300])
        return
    _notify.say2(chat_id, thread, "Профіль: %s\nМодель: %s\n%s" % (
        r.get("name") or name, r.get("model") or "?", r.get("message") or ""))


def cmd_confirm(chat_id, text, thread, cmd, rest):
    """The command `/confirm`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, "Спершу /active <id> або /new.")
        return
    want = rest.strip().lower()
    if want not in POLICIES:
        _notify.say2(chat_id, thread,
             "Тип запиту на підтвердження:\n"
             "Зараз типово never — тому агент не питає нічого,"
             " і в вебінтерфейсі запитів теж не видно.' + chr(92) + 'n' + chr(92) + 'n"
             "/confirm never — нічого не питати\n"
             "/confirm risky — питати перед ризикованим\n"
             "/confirm always — питати перед кожною дією\n\n"
             "Далі відповідай /yes або /no.")
        return
    try:
        _canvas.set_confirmation(b["conversation_id"], POLICIES[want])
    except Exception as e:
        _notify.say2(chat_id, thread, "Не вдалось: %s" % str(e)[:300])
        return
    _notify.say2(chat_id, thread, "Політика підтверджень: %s" % want)


def cmd_yes_no(chat_id, text, thread, cmd, rest):
    """The command `/yes` / `/no`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, "Спершу /active <id> або /new.")
        return
    try:
        _canvas.respond_confirmation(b["conversation_id"], cmd == "/yes", rest.strip())
    except Exception as e:
        _notify.say2(chat_id, thread, "Не вдалось відповісти: %s" % str(e)[:300])
        return
    _canvas.clear_pending(_text.bkey(chat_id, thread), chat_id,
                  "✅ Дозволено." if cmd == "/yes" else "🚫 Відмовлено.")
    _notify.say2(chat_id, thread, "Відповів: %s" % ("підтверджено" if cmd == "/yes" else "відмовлено"))


__all__ = ['POLICIES', 'ROLE_OF_MODEL', 'TIER_ROLES', 'cmd_backend', 'cmd_confirm', 'cmd_lang', 'cmd_models', 'cmd_profile', 'cmd_project', 'cmd_tier', 'paid_profiles', 'cmd_tools', 'cmd_yes_no']
