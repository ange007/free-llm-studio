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
class _RoleOfModel:
    """alias -> what it is for, read from the catalogue at lookup time (the language can change at runtime); behaves like a read-only dict."""
    ALIASES = ("plan", "review", "reasoning", "bulk", "plan-paid", "review-paid")

    def get(self, alias, default=None):
        return _i18n.t("tg.settings.tier_role." + alias) if alias in self.ALIASES else default

    def __getitem__(self, alias):
        if alias not in self.ALIASES:
            raise KeyError(alias)
        return self.get(alias)

    def __contains__(self, alias):
        return alias in self.ALIASES

    def __iter__(self):
        return iter(self.ALIASES)

    def __len__(self):
        return len(self.ALIASES)

    def keys(self):
        return list(self.ALIASES)

    def items(self):
        return [(a, self.get(a)) for a in self.ALIASES]


ROLE_OF_MODEL = _RoleOfModel()


def cmd_tools(chat_id, text, thread, cmd, rest):
    """The command `/tools`."""
    key = _text.bkey(chat_id, thread)
    want = rest.strip().lower()
    if not want:
        cur = _records.binding_tools(key)
        lines = [_i18n.t("tg.settings.tools_title", profile=cur), ""]
        for name, p in _dispatch.TOOL_PROFILES.items():
            mark = " ←" if name == cur else ""
            lines.append("%-9s %s%s" % (name, p["why"], mark))
            lines.append(_i18n.t("tg.settings.tools_tools", tools=", ".join(p["tools"])))
            lines.append(_i18n.t("tg.settings.tools_mcp", mcp=", ".join(p["mcp"]) or _i18n.t("tg.settings.none")))
        lines.append("")
        lines.append(_i18n.t("tg.settings.tools_change"))
        lines.append(_i18n.t("tg.settings.tools_cost_head"))
        lines.append(_i18n.t("tg.settings.tools_cost_list"))
        if _backend.cur_backend() != "canvas":
            lines.append("")
            lines.append(_i18n.t("tg.settings.tools_legacy1"))
            lines.append(_i18n.t("tg.settings.tools_legacy2"))
        _notify.say2(chat_id, thread, _common.NL.join(lines))
        return
    if want not in _dispatch.TOOL_PROFILES:
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.only", names=", ".join(_dispatch.TOOL_PROFILES)))
        return
    # a topic preference, not a property of a conversation: /new reads it when creating one
    if not (_records._bindings_of(key) or {}).get(key):
        with _state.LOCK:
            _records.put_binding(key, {"conversation_id": None, "last_ts": None, "named": False})
            _state.save_state(_state.STATE)
    _records.set_binding_tools(key, want)
    p = _dispatch.TOOL_PROFILES[want]
    _notify.say2(chat_id, thread, _common.NL.join([
        _i18n.t("tg.settings.tools_set", name=want, why=p["why"]),
        _i18n.t("tg.settings.tools_set_tools", tools=", ".join(p["tools"])),
        _i18n.t("tg.settings.tools_set_mcp", mcp=", ".join(p["mcp"]) or _i18n.t("tg.settings.none")),
        _i18n.t("tg.settings.tools_set_applies")]))


def cmd_backend(chat_id, text, thread, cmd, rest):
    """The command `/backend`."""
    key = _text.bkey(chat_id, thread)
    b = (_records._bindings_of(key) or {}).get(key)
    dropped = was = None
    want = rest.strip().lower()
    if not want:
        lines = [_i18n.t("tg.settings.backend_title", backend=(
            (b or {}).get("backend") or _config.DEFAULT_BACKEND))]
        lines.append("")
        for name, cfg in _config.BACKENDS.items():
            lines.append("%-7s %s (%s)" % (name, cfg["base"], cfg["label"]))
        lines.append("")
        lines.append(_i18n.t("tg.settings.backend_change"))
        lines.append(_i18n.t("tg.settings.backend_applies"))
        _notify.say2(chat_id, thread, _common.NL.join(lines))
        return
    if want not in _config.BACKENDS:
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.only", names=", ".join(_config.BACKENDS)))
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
    lines = [_i18n.t("tg.settings.backend_set", backend=want, base=_config.BACKENDS[want]["base"])]
    if b is not None and dropped:
        lines.append("")
        lines.append(_i18n.t("tg.settings.backend_kept", id=dropped[:8], was=was))
        lines.append(_i18n.t("tg.settings.backend_empty"))
    else:
        lines.append(_i18n.t("tg.settings.backend_new_here"))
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
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.need_conversation"))
        return
    args = [a.strip().lstrip("/").replace("workspace/", "") for a in rest.split() if a.strip()]
    if not args:
        cur = _records.binding_projects(key)
        lines = [_i18n.t("tg.settings.projects_current", projects=", ".join(cur) if cur else _i18n.t("tg.settings.projects_unset")), ""]
        lines.append(_i18n.t("tg.settings.projects_set_hint"))
        lines.append(_i18n.t("tg.settings.projects_clear_hint"))
        lines.append(_i18n.t("tg.settings.projects_available", projects=_commands._known_projects_hint()))
        _notify.say2(chat_id, thread, _common.NL.join(lines))
        return
    if args == ["-"]:
        _records.set_binding_projects(key, [])
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.projects_cleared"))
        return
    unknown = [a for a in args if a not in _git.known_projects()]
    if unknown:
        _notify.say2(chat_id, thread, _common.NL.join([
            _i18n.t("tg.settings.projects_unknown", names=", ".join(unknown)),
            _i18n.t("tg.settings.projects_available", projects=_commands._known_projects_hint())]))
        return
    _records.set_binding_projects(key, args)
    _notify.say2(chat_id, thread, _common.NL.join([
        _i18n.t("tg.settings.projects_current", projects=", ".join(args)), _i18n.t("tg.settings.projects_added")]))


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
        tail = (_common.NL + _common.NL + _i18n.t("tg.settings.tier_more", count=hidden) if hidden > 0 and want == "" else "")
        if want == "paid":
            tail = _common.NL + _common.NL + _i18n.t("tg.settings.paid_note")
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.tier_current",
                                              tier=_records.binding_tier(key) or _i18n.t("tg.settings.tier_default"))
                     + _common.NL + _common.NL + _common.NL.join(rows) + tail)
        return
    name = rest.strip().split()[0]
    if name not in names:
        # Printing all fifty-five aliases here is the wall of text the short list exists to avoid.
        _notify.say2(chat_id, thread, _common.NL.join([
            _i18n.t("tg.settings.tier_unknown", names=", ".join(TIER_ROLES)),
            _i18n.t("tg.settings.tier_unknown_more", count=len(names))]))
        return
    _records.set_binding_tier(key, name)
    msg = _i18n.t("tg.settings.tier_set", name=name)
    if b:
        try:
            r = _dispatch.switch_profile(b["conversation_id"], name)
            msg += _common.NL + _i18n.t("tg.settings.tier_switched", model=r.get("model") or name)
        except Exception as e:
            msg += _common.NL + _i18n.t("tg.settings.tier_not_switched", why=str(e)[:160])
    _notify.say2(chat_id, thread, msg)


def cmd_models(chat_id, text, thread, cmd, rest):
    """The command `/models`."""
    rows = _gateway.litellm_tiers()
    if not rows:
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.models_down"))
        return
    paid = [r for r in rows if r["costs"]]
    free = [r for r in rows if not r["costs"]]
    out = [_i18n.t("tg.settings.models_paid_title"), "%s" % _text.FENCE]
    for r in paid[:12]:
        cap = ("$%s/%s" % (r["budget"], r["period"])) if r.get("budget") else _i18n.t("tg.settings.models_no_cap")
        out.append("%-14s %-40s %s" % (r["alias"], r["model"][:40], cap))
    out.append(_text.FENCE)
    out.append("")
    out.append(_i18n.t("tg.settings.models_free_title"))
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
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.need_conversation"))
        return
    lst, active = _dispatch.profiles()
    want = rest.strip().lower()
    if not want or want in ("all", "paid"):
        if want == "all":
            shown, note = lst, ""
        elif want == "paid":
            shown = paid_profiles(lst)
            note = _common.NL + _common.NL + _i18n.t("tg.settings.paid_note")
        else:
            shown = [x for x in lst if x.get("name") in TIER_ROLES]
            note = _common.NL + _common.NL + _i18n.t("tg.settings.profile_more", count=len(lst) - len(shown))
        rows = ["/profile %-22s %s" % (x.get("name"), x.get("model")) for x in shown]
        _notify.say2(chat_id, thread,
             _i18n.t("tg.settings.profiles_title") + _common.NL + _common.NL + _common.NL.join(rows) + note)
        return
    name = rest.strip().split()[0]
    try:
        r = _dispatch.switch_profile(b["conversation_id"], name)
    except Exception as e:
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.profile_switch_failed", why=str(e)[:300]))
        return
    _notify.say2(chat_id, thread, _i18n.t("tg.settings.profile_set",
                                          name=r.get("name") or name, model=r.get("model") or "?", message=r.get("message") or ""))


def cmd_confirm(chat_id, text, thread, cmd, rest):
    """The command `/confirm`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.need_conversation"))
        return
    want = rest.strip().lower()
    if want not in POLICIES:
        _notify.say2(chat_id, thread,
             _i18n.t("tg.settings.confirm_help"))
        return
    try:
        _canvas.set_confirmation(b["conversation_id"], POLICIES[want])
    except Exception as e:
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.confirm_failed", why=str(e)[:300]))
        return
    _notify.say2(chat_id, thread, _i18n.t("tg.settings.confirm_set", policy=want))


def cmd_yes_no(chat_id, text, thread, cmd, rest):
    """The command `/yes` / `/no`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.need_conversation"))
        return
    try:
        _canvas.respond_confirmation(b["conversation_id"], cmd == "/yes", rest.strip())
    except Exception as e:
        _notify.say2(chat_id, thread, _i18n.t("tg.settings.respond_failed", why=str(e)[:300]))
        return
    _canvas.clear_pending(_text.bkey(chat_id, thread), chat_id,
                  _i18n.t("tg.settings.yes_granted") if cmd == "/yes" else _i18n.t("tg.settings.no_refused"))
    _notify.say2(chat_id, thread, _i18n.t("tg.settings.replied", answer=_i18n.t("tg.settings.answer_yes") if cmd == "/yes" else _i18n.t("tg.settings.answer_no")))


__all__ = ['POLICIES', 'ROLE_OF_MODEL', 'TIER_ROLES', 'cmd_backend', 'cmd_confirm', 'cmd_lang', 'cmd_models', 'cmd_profile', 'cmd_project', 'cmd_tier', 'paid_profiles', 'cmd_tools', 'cmd_yes_no']
