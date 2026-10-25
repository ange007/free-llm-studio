"""`rigcore.panel.storages` - the panel's Storages page (`/storages`, design 2026-10-25 project sources and sync, 5; v2 step s9): the rclone
remotes the sync units and the projects "from a storage" use. The remotes live on the app host (`projstore.py`, rclone's own config there,
encrypted, its password sealed); this module draws rclone's form and passes the owner's answers through the one door (`projsync.host_call`).

THE FORM IS RCLONE'S. `providers` is `rclone config providers` as the app host trims it (kept STORE_TTL seconds); a type's form is its options,
read by the rules rclone's own configurator follows: an option hidden from the configurator is left out, `Advanced` is folded, `Required` is
marked, `IsPassword` / `Sensitive` go only through the secret door (the TLS listener), `Examples` are the choices (`Exclusive`: only those), and
an option or an example whose `Provider` filter (a comma list, `!` negates it) does not take the value chosen for the type's `provider` option
is not offered. After `create`, every question rclone asks back (`State` + `Option`) is drawn by the same renderer and answered with `answer`.
No provider and no type is named here (owner rule: universal logic only; a test holds it).

OAUTH. A question whose help names `rclone authorize ...` offers two ways, both ending in the same answer: the owner runs the command on a PC
with rclone and pastes the token, or presses "sign in through the app host" (`oauth-start` runs it there and returns the provider's sign-in
address), signs in, and pastes the address the browser then fails to open (`oauth-relay`: the app host replays it to its own listener and
answers rclone's question with the token itself; the token never reaches the panel).
"""
import re
import threading
import time

PROVIDER_OPTION = "provider"                    # rclone's convention: an option's `Provider` filter reads the type's option of this name
HIDE_CONFIGURATOR = 4                           # rclone's OptionHideConfigurator bit of `Hide`
STORE_TTL = 3600
SECRET_ACTIONS = ("storage-create", "storage-answer", "oauth-relay")      # they may carry a secret: the TLS listener only
_CACHE = {}
_LOCK = threading.Lock()


def _filter_takes(spec, chosen):
    """True when an option's `Provider` filter takes the chosen provider: empty takes all, `a,b` takes those, `!a,b` all but those."""
    spec = str(spec or "").strip()
    if not spec:
        return True
    negate = spec.startswith("!")
    names = {n.strip() for n in spec.lstrip("!").split(",") if n.strip()}
    return (chosen not in names) if negate else (chosen in names)


def type_list(providers):
    """[{name, description, prefix}] of the types the configurator offers, in rclone's order."""
    return [{"name": p.get("Name", ""), "description": p.get("Description", ""), "prefix": p.get("Prefix", "")}
            for p in providers or [] if not p.get("Hide") and p.get("Name")]


def option_field(option, chosen=""):
    """One option as the page's field: {name, help, required, secret, advanced, type, default, examples, exclusive}."""
    secret = bool(option.get("IsPassword") or option.get("Sensitive"))
    examples = [{"value": str(e.get("Value", "")), "help": str(e.get("Help", ""))}
                for e in option.get("Examples") or [] if _filter_takes(e.get("Provider"), chosen)]
    return {"name": option.get("Name", ""), "help": str(option.get("Help") or ""), "required": bool(option.get("Required")),
            "secret": secret, "password": bool(option.get("IsPassword")), "advanced": bool(option.get("Advanced")),
            "type": str(option.get("Type") or "string"), "default": "" if secret else str(option.get("DefaultStr") or ""),
            "examples": examples, "exclusive": bool(option.get("Exclusive")) and bool(examples)}


def form_spec(providers, kind, chosen=""):
    """The form of one type: [field], required ones first, then the rest in rclone's order, advanced last. `chosen` is the value picked for
    the type's `provider` option (when it has one), which filters the other options and their examples."""
    entry = next((p for p in providers or [] if p.get("Name") == kind), None)
    if entry is None:
        return []
    out = [option_field(o, chosen) for o in entry.get("Options") or []
           if not (int(o.get("Hide") or 0) & HIDE_CONFIGURATOR) and _filter_takes(o.get("Provider"), chosen)]
    return sorted(out, key=lambda f: (f["advanced"], not f["required"]))


def has_provider_choice(providers, kind):
    """True when the type has rclone's `provider` option: the page asks it first and draws the rest for the answer."""
    entry = next((p for p in providers or [] if p.get("Name") == kind), None)
    return bool(entry) and any(o.get("Name") == PROVIDER_OPTION for o in entry.get("Options") or [])


def question_view(answer):
    """A create / answer reply as the page draws it: done, or the next question as one field (plus the authorize command when it names one)."""
    option = (answer or {}).get("option") or {}
    view = {"ok": bool((answer or {}).get("ok")), "done": bool((answer or {}).get("done")), "state": (answer or {}).get("state", ""),
            "error": (answer or {}).get("error", ""), "problems": list((answer or {}).get("problems") or [])}
    if option:
        view["question"] = option_field(option)
        found = re.search(r'rclone authorize(?:[ \t]+"[^"\n]*")+', view["question"]["help"])
        view["authorize"] = found.group(0) if found else ""
    return view


# ---------------------------------------------------------------------------------------------------- the page's requests


def providers(door, fresh=False):
    """(the trimmed providers list, why): asked of the app host once an hour."""
    with _LOCK:
        hit = _CACHE.get("providers")
        if hit and not fresh and time.time() - hit[0] < STORE_TTL:
            return hit[1], ""
    got, why = door(["storage", "providers"])
    if got is None or not got.get("ok"):
        return [], why or "; ".join((got or {}).get("problems") or [])
    with _LOCK:
        _CACHE["providers"] = (time.time(), got.get("providers") or [])
    return got.get("providers") or [], ""


def storages_post(data, secure, door, used_by, refuse):
    """`POST /api/sync` storage-* / oauth-* actions -> (body, status). `door` is `projsync.host_call`, `used_by(name)` the units that use a
    storage (a used storage is not deleted), `refuse(code)` the page's refusal (`projsync`'s words)."""
    action, name = str(data.get("action") or ""), str(data.get("name") or "")
    if action in SECRET_ACTIONS and not secure:
        return refuse("tls")
    if action in ("storage-types", "storage-form"):
        listed, why = providers(door)
        if not listed:
            return refuse(why if why in ("no_key", "host") else "host")
        if action == "storage-types":
            return {"ok": True, "types": type_list(listed)}, 200
        kind, chosen = str(data.get("type") or ""), str(data.get("provider") or "")
        return {"ok": True, "fields": form_spec(listed, kind, chosen), "provider_choice": has_provider_choice(listed, kind)}, 200
    words = {"storage-list": ["storage", "list"], "storage-create": ["storage", "create"], "storage-answer": ["storage", "answer"],
             "storage-delete": ["storage", "delete", name], "storage-test": ["storage", "test", name], "oauth-start": ["storage", "oauth-start"],
             "oauth-relay": ["storage", "oauth-relay"]}.get(action)
    if words is None:
        return refuse("bad_action")
    payload = {k: data[k] for k in ("name", "type", "parameters", "state", "result", "help", "url") if k in data}
    got, why = door(words, payload=payload, timeout=900)
    if got is None:
        return refuse(why or "host")
    if action == "storage-list":
        got = dict(got, storages=[dict(r, used_by=used_by(r.get("name", ""))) for r in got.get("storages") or []])
    body = question_view(got) if action in ("storage-create", "storage-answer", "oauth-relay") else dict(got, ok=bool(got.get("ok")))
    return body, 200 if body.get("ok") else 409


__all__ = ["form_spec", "has_provider_choice", "providers", "question_view", "storages_post", "type_list"]
