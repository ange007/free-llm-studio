# -*- coding: utf-8 -*-
"""The one answer to "which provider is this".

A route string (`nvidia_nim/x`), a host (`integrate.api.nvidia.com`), an `api_base`, a basket name (`nim`) and a
registry id (`nvidia_nim`) all name a provider; the gateway's tools each used to carry their own table of those
names. Every table is derived here from `providers-registry.json` - the file that already says, per provider, its
`id`, `allowance` (the basket), `prefix`, `api_base`, `env` and `access` - so a provider added to the registry is
known everywhere at once and nothing in code tests a provider's name.

The registry is shipped data that an install replaces. A host's own providers (and its corrections to a shipped one) live in
`providers-registry.local.json` beside it (`overlay_path`; `PROVIDER_REGISTRY_LOCAL` names another place): `read_registry` lays it
over the shipped file by `id` (`merge_registry`), `load` and so every lookup below see the merged registry, and so does every tool
that reads the registry file directly through `read_registry`. No install writes the overlay.

Registry fields read (all optional but `id`):
  allowance      the basket the policy, the usage snapshot and the catalogue know it by (default: the id)
  aliases        names the account was filed under before it was renamed (`openrouter-free`): READ as this account, never written.
                 The registry is the one table of them, so the period between a deploy that renames an account and the
                 `allowance-rename --apply` that moves its stored records breaks nothing, and a fresh install has none
  prefix        the LiteLLM prefix, `nvidia_nim/`
  route_prefix   the prefix the planner WRITES where it is not `prefix` (the generate API of a local runtime has no
                 tool calls, so a deployment is written under its chat prefix); a `prefix` row is rewritten to it
  api_base       its endpoint; the host is a key. `env_derived` values (a base built from an account id) count too
  hosts          more hosts that serve it, where `api_base` does not say (a native SDK has no base)
  access         `local` marks the local floor (see `is_local`)
  owns_bare_prefix  the entry a generic-prefix route with no endpoint is filed under (the subscription lane)
  store_basket   the name the bench and probe stores file a route under, where it is not the basket
  adapter        what a local runtime needs: `num_ctx`, `output_reserve`, `params`, `env_alias`; what an endpoint asks of every call: `session_header`
                 (the header that carries a conversation's session id) and `user_agent` (true: the rig's own; or the text)

A prefix word (`openai`) shared by several entries names none of them: only a host can. A host two entries share
names neither. A registry that cannot be read is a loud error (`RegistryError`) the first time a name is asked:
a wrong basket spends the wrong allowance, so there is no silent fallback. Once read, the last good copy is kept if
the file later becomes unreadable. Stdlib only: the gateway's callbacks and every tool import this one file.
"""
import json
import os
import time

# The OpenAI-compatible SDK name: the prefix of every provider with no SDK of its own. It names no provider.
GENERIC_PREFIX = "openai"
HERE = os.path.dirname(os.path.abspath(__file__))


class RegistryError(RuntimeError):
    """The provider registry is missing or unreadable."""


def registry_path():
    """`PROVIDER_REGISTRY` or `LITELLM_REGISTRY`, else the live file, else the one beside this module (a checkout)."""
    explicit = os.environ.get("PROVIDER_REGISTRY") or os.environ.get("LITELLM_REGISTRY")   # the former is the provider-* tools' name
    if explicit:
        return explicit
    for base in ("/etc/litellm", HERE):
        path = os.path.join(base, "providers-registry.json")
        if os.path.isfile(path):
            return path
    return "/etc/litellm/providers-registry.json"


OVERLAY_NAME = "providers-registry.local.json"


def overlay_path(registry=None):
    """The host's own additions to the registry: `PROVIDER_REGISTRY_LOCAL`, else `providers-registry.local.json` beside the
    registry file (`/etc/litellm` on a host). The shipped registry is data an install replaces; this file is the host's, and no
    install writes it, so a provider a host added survives the next install."""
    explicit = os.environ.get("PROVIDER_REGISTRY_LOCAL")
    if explicit:
        return explicit
    return os.path.join(os.path.dirname(registry or registry_path()), OVERLAY_NAME)


def merge_registry(shipped, local):
    """`shipped` with the host's `local` registry laid over it. Both are parsed registries (`{"providers": [...], ...}`).

    Providers are matched by `id`: a local entry with an id the shipped registry has replaces those of its fields it names (the
    other fields stay: a host that only corrects an `api_base` writes `{"id": ..., "api_base": ...}`); any other id is appended,
    in the local file's order. Any other top-level key (`caps`) merges one level deep, the local value winning."""
    out = dict(shipped or {})
    for key, value in (local or {}).items():
        if key == "providers":
            continue
        out[key] = {**out[key], **value} if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    rows = [dict(row) if isinstance(row, dict) else row for row in (shipped or {}).get("providers") or []]
    index = {row["id"]: place for place, row in enumerate(rows) if isinstance(row, dict) and row.get("id")}
    for entry in (local or {}).get("providers") or []:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        if entry["id"] in index:
            rows[index[entry["id"]]] = {**rows[index[entry["id"]]], **entry}
        else:
            index[entry["id"]] = len(rows)
            rows.append(dict(entry))
    out["providers"] = rows
    return out


def read_registry(path=None):
    """The parsed registry at `path` (default: `registry_path()`) with the host's overlay laid over it - what every reader of the
    registry file takes instead of `json.load` of it, so the host's additions are seen by every tool alike. Raises what
    `json.load` raises (`OSError`, `ValueError`) for the shipped file, and `ValueError` for an overlay that is present but not a
    registry: an addition that silently vanished would be a wrong basket spent."""
    path = path or registry_path()
    with open(path, encoding="utf-8") as handle:
        shipped = json.load(handle)
    local_path = overlay_path(path)
    try:
        with open(local_path, encoding="utf-8") as handle:
            local = json.load(handle)
    except FileNotFoundError:
        return shipped
    except (OSError, ValueError) as error:
        raise ValueError("the host's registry overlay %s cannot be read: %s" % (local_path, error))
    if not isinstance(local, dict) or not isinstance(shipped, dict):
        raise ValueError("the host's registry overlay %s is not a registry (an object with `providers`)" % local_path)
    return merge_registry(shipped, local)


def _stamp(path):
    try:
        info = os.stat(path)
        return (info.st_mtime_ns, info.st_size)
    except OSError:
        return None


def host_of(url):
    """The bare lower-case host (and port) of an endpoint, a bare host, or ''. `os.environ/X` is no host."""
    text = str(url or "").strip().lower()
    if not text or text.startswith("os.environ/"):
        return ""
    if "//" in text:
        text = text.split("//", 1)[1]
    text = text.split("/", 1)[0].split("?", 1)[0]
    return text.rsplit("@", 1)[-1]


# Headers an endpoint requires come from the registry entry that serves it (`adapter`), not from a table here: `session_header` names the
# header that carries a conversation's session id, `user_agent` (true, or the string to send) asks for the rig's own user agent
# rather than an SDK's. Asked of the ADDRESS, not of a provider label: a label only exists for a deployment the planner generated, while a
# hand-written `model_list` entry, a pinned head and a direct call from a probe have only a URL (`View.at`: the exact `api_base`, the longest
# one the URL starts with, else the host). `ox-alpha` (hand-written) spent three days calling `https://opencode.ai/zen/go/v1` with no
# session header - 51 `missing x-opencode-session` failures, 2026-09-10..13 - and 2026-10-18 `model-context-bench --tools-only` got
# `HTTP 400 Missing ...` from a direct call that sent none, so the tool gate could never measure a model on that host.
# The value `serving_headers` gives a session header is the FIXED one of the entry, kept in the file `<entry id>-session` beside the gateway
# config: the value of a caller with no conversation key. A request that has one gets its own (`session_header.py`).
HEADER_FALLBACK = "rig"      # the value where the file is unreadable: an opaque id, shared by every caller on this box
USER_AGENT_NAME, USER_AGENT_VERSION = "free-llm-rig", "1.0"      # what `adapter.user_agent: true` sends


def _config_dir():
    """The directory the gateway's stores sit in: `LITELLM_DIR`, else beside `LITELLM_CONFIG`, else `/etc/litellm`."""
    explicit = os.environ.get("LITELLM_DIR")
    if explicit:
        return explicit
    config = os.environ.get("LITELLM_CONFIG")
    return os.path.dirname(config) if config else "/etc/litellm"


def _header_value(filename):
    try:
        with open(os.path.join(_config_dir(), filename), encoding="utf-8") as handle:
            return handle.read().strip() or HEADER_FALLBACK
    except OSError:
        return HEADER_FALLBACK


def session_header(entry):
    """The name of the header that carries a session id for `entry` (registry `adapter.session_header`), or ''."""
    return str(((entry or {}).get("adapter") or {}).get("session_header") or "").strip()


def user_agent(entry):
    """The user agent `entry` asks the rig to send (registry `adapter.user_agent`: true for the rig's own, or the text), or ''."""
    asked = ((entry or {}).get("adapter") or {}).get("user_agent")
    if asked is True:
        return "%s/%s" % (USER_AGENT_NAME, USER_AGENT_VERSION)
    return str(asked).strip() if isinstance(asked, str) else ""


def fixed_session(entry):
    """The one session id every caller shares where it has no conversation key of its own (the file `<id>-session`)."""
    return _header_value("%s-session" % (entry or {}).get("id"))


def entry_serving(url):
    """The registry entry serving an endpoint address (an `api_base`, a request URL or a bare host), or None; a registry that cannot be read is no entry."""
    try:
        return load().at(url) if url else None
    except RegistryError:
        return None


def serving_headers(url):
    """The headers the endpoint at `url` requires, or {} when it requires none: the session header with its fixed value, and the user agent."""
    entry = entry_serving(url)
    wanted = {}
    if session_header(entry):
        wanted[session_header(entry)] = fixed_session(entry)
    if user_agent(entry):
        wanted["User-Agent"] = user_agent(entry)
    return wanted


def _allowance(entry):
    return str(entry.get("allowance") or entry.get("id") or "")


def aliases_of(entry):
    """The former names of an entry (`aliases`), as a tuple of non-empty strings."""
    raw = (entry or {}).get("aliases")
    return tuple(str(a) for a in raw if str(a or "").strip()) if isinstance(raw, (list, tuple)) else ()


def _word(value):
    return str(value or "").strip().rstrip("/")


class View(object):
    """Every lookup table, built once from the parsed registry."""

    def __init__(self, data):
        self.entries = [e for e in ((data or {}).get("providers") or []) if isinstance(e, dict) and e.get("id")]
        if not self.entries:
            raise RegistryError("the provider registry lists no providers")
        self.by_name = {}
        for entry in self.entries:                     # an allowance wins over another entry's id
            self.by_name.setdefault(_allowance(entry), entry)
        for entry in self.entries:
            self.by_name.setdefault(str(entry["id"]), entry)
        for entry in self.entries:                     # a former name never shadows a live one
            for alias in aliases_of(entry):
                self.by_name.setdefault(alias, entry)
        words, hosts, bases = {}, {}, {}
        for entry in self.entries:
            base = str(entry.get("api_base") or "").rstrip("/")
            if base:
                bases.setdefault(base, []).append(entry)
            for key in ("prefix", "route_prefix"):
                word = _word(entry.get(key))
                if word and entry not in words.setdefault(word, []):
                    words[word].append(entry)
            found = {host_of(entry.get("api_base"))}
            found |= {host_of(value) for value in (entry.get("env_derived") or {}).values()}
            found |= {host_of(value) for value in (entry.get("hosts") or [])}
            for host in found - {""}:
                hosts.setdefault(host, []).append(entry)
        self.generic = {GENERIC_PREFIX} | {word for word, rows in words.items() if len(rows) > 1}
        self.by_word = {word: rows[0] for word, rows in words.items() if word not in self.generic}
        self.bare_owner = next((e for e in self.entries if e.get("owns_bare_prefix")), None)
        # A host two entries share names neither - except for the one that owns the generic prefix (two plans of one vendor on one
        # host: the older, subscription lane keeps the answer a host alone has always given; the other is told by its exact endpoint).
        self.by_host = {host: rows[0] if len(rows) == 1 else next((e for e in rows if e is self.bare_owner), None)
                        for host, rows in hosts.items()}
        self.by_host = {host: row for host, row in self.by_host.items() if row is not None}
        self.by_base = {base: rows[0] for base, rows in bases.items() if len(rows) == 1}   # exact, `os.environ/X` included

    def at(self, base):
        """The entry serving this endpoint: its exact `api_base` (two providers can share a host), else the longest `api_base` the
        URL starts with (a request URL, `.../chat/completions`), else its host."""
        text = str(base or "").strip().rstrip("/")
        found = self.by_base.get(text)
        if found is None:
            under = [b for b in self.by_base if text.startswith(b + "/")]
            found = self.by_base[max(under, key=len)] if under else None
        return found or self.by_host.get(host_of(text))


_STATE = {"path": None, "stamp": None, "view": None, "at": 0.0}
RECHECK_SECONDS = 1.0     # the file is stat()ed at most this often: a planner run asks for a name 10^5 times


def reset():
    """Forget the cached view (a test that rewrites the registry in place)."""
    _STATE.update(path=None, stamp=None, view=None, at=0.0)


def load(path=None):
    """The `View` of the registry, re-read when the file changes. Raises `RegistryError` when it never was readable."""
    path = path or registry_path()
    now = time.monotonic()
    if _STATE["view"] is not None and _STATE["path"] == path and now - _STATE["at"] < RECHECK_SECONDS:
        return _STATE["view"]
    _STATE["at"] = now
    try:
        info = os.stat(path)
        stamp = (info.st_mtime_ns, info.st_size, _stamp(overlay_path(path)))      # the host's overlay changes the view too
    except OSError as error:
        if _STATE["view"] is not None and _STATE["path"] == path:
            return _STATE["view"]
        raise RegistryError("the provider registry %s cannot be read: %s" % (path, error))
    if _STATE["view"] is not None and _STATE["path"] == path and _STATE["stamp"] == stamp:
        return _STATE["view"]
    try:
        view = View(read_registry(path))
    except (OSError, ValueError) as error:
        if _STATE["view"] is not None and _STATE["path"] == path:
            return _STATE["view"]
        raise RegistryError("the provider registry %s cannot be read: %s" % (path, error))
    _STATE.update(path=path, stamp=stamp, view=view)
    return view


def entry_of(name, bare=False):
    """The registry entry a basket, id, host, api_base or route names, else None.

    Tried in order: an exact allowance or id; the host of an endpoint; the route's prefix word when only one entry
    carries it, or when it is itself a basket name; and, with `bare`, a generic prefix goes to the entry that owns it.
    """
    text = str(name or "").strip()
    if not text:
        return None
    view = load()
    entry = view.by_name.get(text) or view.at(text)
    if entry is not None:
        return entry
    word = text.split("/", 1)[0]
    entry = view.by_word.get(word) or view.by_name.get(word)
    if entry is None and bare and word in view.generic:
        return view.bare_owner if word == GENERIC_PREFIX else None
    return entry


def entry_of_params(params, bare=False, exact=False):
    """The entry a deployment's `litellm_params` spend: its endpoint first (twenty providers share `openai/`), then
    its route. `exact` matches the `api_base` as the registry writes it, not by host: the reading of a written
    config or a spend-log row, where a request URL (`.../chat/completions`) is not the endpoint."""
    params = params or {}
    base = params.get("api_base")
    view = load()
    entry = (view.by_base.get(str(base).strip().rstrip("/")) if exact else view.at(base)) if base else None
    return entry if entry is not None else entry_of(params.get("model"), bare)


def basket_of(name, bare=False):
    """The basket (allowance) a route, host, id or basket names, or None."""
    entry = entry_of(name, bare)
    return _allowance(entry) if entry else None


def basket_of_params(params, bare=False, exact=False):
    entry = entry_of_params(params, bare, exact)
    return _allowance(entry) if entry else None


def deployment_basket(params):
    """The allowance a written deployment spends: its exact `api_base`'s, else its route prefix's. A generic prefix with
    no endpoint gives ''; a prefix the registry does not know stays as written."""
    found = basket_of_params(params, exact=True)
    if found:
        return found
    head = str((params or {}).get("model") or "").split("/", 1)[0]
    return "" if is_generic(head) else head


def store_basket_of(name, bare=False):
    """The name the bench and probe stores file this route under: its basket, unless the entry says otherwise."""
    entry = entry_of(name, bare)
    return str(entry.get("store_basket") or _allowance(entry)) if entry else None


def store_basket_of_params(params, bare=True):
    """The name the bench and probe stores file a DEPLOYMENT under, from its `litellm_params`: the provider whose registry endpoint its `api_base` is.

    The endpoint decides, never the model string: twenty providers route through the generic prefix `openai/`, and `store_basket_of('openai', bare=True)`
    is the one that owns it (the subscription lane), so a deployment of any other provider read by its string was filed under that one. A deployment
    whose endpoint the registry does not list and whose prefix is generic names no provider (None). With no `api_base` at all, `bare` lets a generic
    prefix go to the entry that owns it, which is what the registry says of a route with no endpoint."""
    params = params or {}
    base = str(params.get("api_base") or "").strip()
    entry = load().at(base) if base else None
    if entry is None:
        if base and is_generic(params.get("model")):
            return None
        entry = entry_of(str(params.get("model") or "").partition("/")[0], bare)
    return str(entry.get("store_basket") or _allowance(entry)) if entry else None


def is_generic(word):
    """True for a prefix that names no provider (`openai`, or any shared by several registry entries)."""
    return str(word or "").split("/", 1)[0] in load().generic


def prefix_of(name):
    """The LiteLLM prefix WORD a basket's deployments carry (`nvidia_nim` for `nim`), or None when it has none of its
    own (it is served through the generic prefix, or the name is unknown)."""
    entry = entry_of(name)
    word = _word(entry.get("route_prefix") or entry.get("prefix")) if entry else ""
    return word if word and word not in load().generic else None


def route_prefix(name):
    """The prefix, with its slash, the planner writes in front of a model id for this basket; '' when unknown."""
    entry = entry_of(name)
    return str(entry.get("route_prefix") or entry.get("prefix") or "") if entry else ""


def route_prefixes():
    """Every prefix the planner writes, in registry order, without repeats."""
    seen = []
    for entry in load().entries:
        value = str(entry.get("route_prefix") or entry.get("prefix") or "")
        if value and value not in seen:
            seen.append(value)
    return seen


def env_of(name):
    """The first environment variable holding the key of this provider, or None (a local runtime has no key)."""
    entry = entry_of(name)
    if not entry or entry.get("secret") is False:
        return None
    return (entry.get("env") or [None])[0]


def base_of(name):
    """The `api_base` a deployment of this basket must carry: the endpoint, where the prefix is a generic one that
    names no endpoint of its own; else None (the SDK brings its own)."""
    entry = entry_of(name)
    if not entry or not entry.get("api_base"):
        return None
    word = _word(entry.get("route_prefix") or entry.get("prefix"))
    return str(entry["api_base"]) if word in load().generic else None


def names_of(name):
    """Every spelling of one provider: the name given, its basket, its id, its former names (`aliases`) and its prefix words."""
    text = str(name or "")
    entry = entry_of(text)
    found = {text}
    if entry:
        found |= {_allowance(entry), str(entry["id"])} | set(aliases_of(entry))
        found |= {_word(entry.get(key)) for key in ("prefix", "route_prefix")} - load().generic
    return {n for n in found if n}


def account_names(name):
    """The names one account is filed under: its basket, its registry id (`nim`, `nvidia_nim`) and its former names (`aliases`);
    {name} when unknown."""
    entry = entry_of(name)
    return {_allowance(entry), str(entry["id"]), *aliases_of(entry)} if entry else {str(name)}


def alias_table(registry=None):
    """`{former name: allowance}` of every entry's `aliases` - the one table `allowance-rename` renames by. `registry` is a parsed
    registry (default: the live one). An alias that is also a live name is not an alias and is left out."""
    view = View(registry) if registry is not None else load()
    live = {_allowance(e) for e in view.entries} | {str(e["id"]) for e in view.entries}
    return {alias: _allowance(entry) for entry in view.entries for alias in aliases_of(entry) if alias not in live}


def names_of_params(params):
    """Every name a deployment can be filed under: its exact `api_base`'s basket and id, and its route prefix's
    spellings (a generic prefix such as `openai` names none)."""
    params = params or {}
    entry = load().by_base.get(str(params.get("api_base") or "").strip().rstrip("/"))
    found = account_names(_allowance(entry)) if entry else set()
    head = str(params.get("model") or "").split("/", 1)[0]
    if head and not is_generic(head):
        found |= names_of(head)
    return {name for name in found if name}


def same_account(first, second):
    """True when two names are one account: the basket and the registry id of one entry, or the same name."""
    one, two = entry_of(first), entry_of(second)
    return str(first) == str(second) or (one is not None and one is two)


def is_local(name, api_base=None):
    """True when the route, basket or endpoint is served by this machine (registry `access: local`)."""
    entry = load().at(api_base) if api_base else None
    entry = entry if entry is not None else entry_of(name)
    return bool(entry) and entry.get("access") == "local"


def local_entries():
    return [e for e in load().entries if e.get("access") == "local"]


def local_entry_of(name):
    """The local registry entry a route or basket names, else None."""
    entry = entry_of(name)
    return entry if entry is not None and entry.get("access") == "local" else None


def adapter(name):
    """The `adapter` object of an entry; {} when it has none."""
    entry = entry_of(name)
    found = entry.get("adapter") if entry else None
    return found if isinstance(found, dict) else {}


def free_marked(name, model):
    """True when `model` ends with the free marker the provider's catalogue states (registry `adapter.catalog.free_marker`): the vendor's own word
    that the model costs nothing, whatever the account's meter says."""
    marker = str((adapter(name).get("catalog") or {}).get("free_marker") or "")
    return bool(marker) and str(model or "").endswith(marker)


def written_route(model):
    """`model` under the prefix the planner writes for its provider (`ollama/x` -> `ollama_chat/x`), else unchanged."""
    text = str(model or "")
    for entry in load().entries:
        old, new = str(entry.get("prefix") or ""), str(entry.get("route_prefix") or "")
        if old and new and old != new and text.startswith(old):
            return new + text[len(old):]
    return text


def free_band(name):
    """True when the account has a free daily band beside its paid balance: a quota meter of its registry entry says `free_only`
    (OpenRouter's `:free` models count against their own requests a day, the priced ones against the credit). Data, never a name:
    the account used to be told apart by a `-free` suffix on its basket (`openrouter-free`), which named a band as if it were an account."""
    quota = ((adapter(name) or {}).get("quota") or {})
    meters = quota.get("meters") if isinstance(quota, dict) else None
    return any(isinstance(m, dict) and m.get("free_only") for m in meters or [])


# ------------------------------------------------------------------------------------------------ renamed accounts
# An account can be renamed (`openrouter-free` -> `openrouter`): the registry keeps the old name under `aliases`, these functions read
# data that still carries it as the account it names, and `allowance-rename` writes it down under the new one with the same rules.
def _alias_pattern(table):
    """A regex matching an alias as a whole name: not part of a longer word or hyphenated name (`openrouter-free` is not in
    `openrouter-free-x`), but found in `openrouter-free|model`, `direct:openrouter-free` and `(openrouter-free)`."""
    import re
    return re.compile(r"(?<![\w-])(%s)(?![\w-])" % "|".join(re.escape(a) for a in sorted(table, key=len, reverse=True)))


def rename_text(text, table=None):
    """`text` with every alias named in it spelt as the account's allowance. `table` is `alias_table()` (the live registry's) by default."""
    table = alias_table() if table is None else table
    if not table or not isinstance(text, str):
        return text
    return _alias_pattern(table).sub(lambda found: table[found.group(1)], text)


def merge_values(kept, other, stats=None):
    """Two values filed under one name: dicts merge key by key (`kept` wins a clash, `other` fills what is missing), lists take what the
    other has that `kept` lacks, anything else is `kept`'s. `stats` (a dict) counts the keys both had (`clashes`)."""
    if isinstance(kept, dict) and isinstance(other, dict):
        out = dict(kept)
        for key, value in other.items():
            if key in out:
                if stats is not None and not isinstance(out[key], (dict, list)):
                    stats["clashes"] = stats.get("clashes", 0) + 1
                out[key] = merge_values(out[key], value, stats)
            else:
                out[key] = value
        return out
    if isinstance(kept, list) and isinstance(other, list):
        return list(kept) + [item for item in other if item not in kept]
    return kept


def rename_tree(data, table=None, text=False, stats=None):
    """`data` (parsed JSON or YAML) with every alias spelt as the account's allowance - a new structure, `data` itself is not touched.

    Always: a dict key or a string equal to an alias. With `text`: an alias named inside any string or key (`alias|model`,
    `direct:alias`, a sentence). Two keys that become one are merged (`merge_values`, the key that already carried the allowance
    wins) and counted in `stats["merged"]`. No alias in the registry gives `data` back as it is."""
    table = alias_table() if table is None else table
    if not table:
        return data
    pattern = _alias_pattern(table) if text else None

    def name(value):
        if not isinstance(value, str):
            return value
        if value in table:
            return table[value]
        return pattern.sub(lambda found: table[found.group(1)], value) if pattern else value

    def walk(node):
        if isinstance(node, dict):
            out = {}
            for key, value in node.items():
                new_key, new_value = name(key), walk(value)
                if new_key in out:
                    if stats is not None:
                        stats["merged"] = stats.get("merged", 0) + 1
                    # a key spelt the new way already in the file beats the one this run renamed onto it
                    out[new_key] = merge_values(out[new_key], new_value, stats) if key != new_key else merge_values(new_value, out[new_key], stats)
                else:
                    out[new_key] = new_value
            return out
        if isinstance(node, list):
            kept, produced = [], set()
            for original in node:
                item = walk(original)
                if isinstance(item, str) and item != original:
                    produced.add(item)
                if isinstance(item, str) and item in produced and item in kept:     # a name that became one already listed
                    if stats is not None:
                        stats["merged"] = stats.get("merged", 0) + 1
                    continue
                kept.append(item)
            return kept
        return name(node)

    return walk(data)


def count_aliases(text, table=None):
    """How many times `text` names an alias as a whole name (what `rename_text` would change)."""
    table = alias_table() if table is None else table
    return len(_alias_pattern(table).findall(text)) if table and isinstance(text, str) else 0
