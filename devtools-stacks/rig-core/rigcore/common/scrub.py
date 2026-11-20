"""`rigcore.common.scrub` - the one place raw provider text is made safe for a page.

A litellm exception carries the key it was called with (`Received API Key = sk-...`), and a room's `fail_detail`
is that exception verbatim. No page may show it. Five functions, all pure:

    mask_known(text, values)  the last guard on a whole answer or log line: the secrets in force and every key shape of `secretmask`
                         (the one table of what is secret-shaped; `scrub` and the commit gate read it too)

    scrub(text, limit)   the text with every key-shaped string replaced by `•••`, cut at a word (never inside one)
    plain(text, limit)   scrub, and no markdown left in it (`**bold**`, backticks, links): owner text is not a document
    fail_kind(text)      what went wrong, as a code the page words in its own language: `auth`, `quota`,
                         `rate_limit`, `timeout`, `max_steps` (the room used up its step limit), `model` (the gateway does not know the model asked for: the
                         rig's fault), `bad_request`, `restart` (the canvas restarted under the room), `provider_down` or `other`
    hit_step_limit(code, detail)  True when an end is the room's own step limit (`fail_kind` says `max_steps`)
    git_path(raw)        a path as git prints it when it quotes it (octal escapes), decoded

The panel shows `fail_kind` as a sentence and offers `scrub(...)` only folded, as "the raw text".
"""
import re

import rigcore.common.secretmask as _mask

MASK = _mask.MASK

# What `scrub` masks beyond `secretmask`'s shapes (those are the unmistakable ones, and `scrub` applies them too, through `mask_known`'s
# table): a key by its prefix alone (the prefixes are `secretmask.PREFIXES`; here on a short sentence of provider text, so a body of 3
# characters is enough), a bearer header, a `name = value` pair whose name says secret, and a long unbroken mixed token (an `.env` value
# of no known prefix: 28+ letters and digits, at least one of each - task ids have hyphens and never match).
_PREFIXED = re.compile(r"(?<![A-Za-z0-9])(?:%s)[-_][A-Za-z0-9_.\-]{3,}" % "|".join(_mask.PREFIXES))
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=\-]{6,}")
_NAMED = re.compile(r"(?i)\b((?:api[_ -]?key|access[_ -]?key|secret|token|password|authorization)\s*(?:=|:)\s*)(['\"]?)[^\s'\",;]{4,}")
_LONG = re.compile(r"(?<![A-Za-z0-9])(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{28,}(?![A-Za-z0-9])")


def scrub(text, limit=None):
    """`text` with no key-shaped string in it, whitespace collapsed, cut at `limit` on a word boundary with `…`."""
    out = " ".join(str(text or "").split())
    out = _BEARER.sub("Bearer " + MASK, out)
    out = _NAMED.sub(lambda m: m.group(1) + m.group(2) + MASK, out)
    out = _mask.mask_shapes(out)
    for shape in (_PREFIXED, _LONG):
        out = shape.sub(MASK, out)
    return clip(out, limit) if limit else out


def mask_known(text, values=()):
    """`text` with each of `values` (the secrets in force) and every key-shaped string (`secretmask.SHAPES`: every provider's key, a
    bot token, a bearer header, a private key) replaced by `•••`. It is the last guard of a panel answer, an actions.log line, a review
    packet and the state bundle. Whitespace and length are kept, unlike `scrub`: this runs on a whole JSON body or a log line, not on
    one sentence."""
    return _mask.mask_text(text, values)


_MARKDOWN = re.compile(r"\*\*|__|`+")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")


def plain(text, limit=None):
    """`scrub(text)` with its markdown taken out, cut at a word when `limit` is given."""
    out = _MARKDOWN.sub("", _LINK.sub(r"\1", scrub(text)))
    return clip(out, limit) if limit else out


_GIT_ESCAPE = re.compile(r"\\([0-7]{3}|.)", re.S)
_GIT_SIMPLE = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}


def git_path(raw):
    r"""A path as git prints it when the name holds bytes it quotes (`"a/\320\262"`, octal escapes): the real path."""
    text = str(raw or "")
    if "\\" not in text:
        return text
    if len(text) > 1 and text[0] == text[-1] == '"':
        text = text[1:-1]
    out, last = bytearray(), 0
    for hit in _GIT_ESCAPE.finditer(text):
        out += text[last:hit.start()].encode("utf-8")
        code = hit.group(1)
        out += bytes([int(code, 8) & 255]) if len(code) == 3 and code.isdigit() else _GIT_SIMPLE.get(code, code).encode("utf-8")
        last = hit.end()
    out += text[last:].encode("utf-8")
    return out.decode("utf-8", "replace")


def clip(text, limit):
    """`text` cut at the last word (or sentence end) inside `limit`, with `…`; whole when it fits."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    stop = max(cut.rfind(". "), cut.rfind("; "))
    if stop < limit // 2:
        stop = cut.rfind(" ")
    return (cut[:stop] if stop > 0 else cut).rstrip(" ,;:-") + "…"


# First match wins. The order matters: an invalid key says "invalid" and must not read as a bad request, a 429
# that says "quota" is a spent allowance, not a passing rate limit, and an unknown model is a gateway fault that
# the litellm exception wraps in a BadRequestError.
# A gateway 404 that names its model group (or a model that does not exist): the model behind a lane was removed upstream. A 404 for a
# missing conversation comes from the canvas and names neither. One shape for `fail_kind`'s `model` code and for `infra_fault.lane_fault`.
MODEL_GONE_SRC = (r"(?is:notfounderror.{0,400}?(?:model group|model[_ ]not[_ ]found|model\b.{0,40}(?:does not exist|not found))|"
                  r"received model group.{0,400}?\b404\b)")
MODEL_GONE = re.compile(MODEL_GONE_SRC)

_KINDS = (
    # Before every status-code rule: "maximum iterations limit (500)" is the room's own step limit, not an HTTP 500.
    ("max_steps", re.compile(r"(?i)maximum iterations|MaxIterationsReached|iteration limit")),
    ("auth", re.compile(r"(?i)authentication|unauthori[sz]ed|invalid[^.]{0,30}(?:token|api key|key)|\b401\b|\b403\b|permission denied")),
    ("quota", re.compile(r"(?i)quota|insufficient|credit|billing|payment|exceeded your current|\b402\b")),
    ("rate_limit", re.compile(r"(?i)rate[ _-]?limit|too many requests|\b429\b")),
    ("timeout", re.compile(r"(?i)time[d ]?[ -]?out|deadline exceeded|\b408\b|\b504\b")),
    ("model", re.compile(r"(?i)invalid model name|unknown model|no such model|model[ _]?not[ _]?found|model[^.\n]{0,40}(?:not found|does not exist)|" + MODEL_GONE_SRC)),
    ("bad_request", re.compile(r"(?i)bad ?request|context[ _]?(?:window|length)|invalid[ _]request|\b400\b|\b422\b")),
    # `interrupted-by-host`: `common.lastevent`'s error event for a room the host stopped (`common.hoststop.HOST_STOP`)
    ("restart", re.compile(r"(?i)restart occurred|interrupted by (?:a )?restart|interrupted-by-host")),
    # `high demand` is a provider's 503 text; a failed summarization call (the condenser's own LLM call) is the lane's or gateway's, not the project's.
    ("provider_down", re.compile(r"(?i)service ?unavailable|internal ?server|overloaded|high demand|connection|remote end closed|mid-?stream|bad gateway|\b50[0-3]\b|summari[sz]ation[^.\n]{0,20}fail")),
)

# The router is short of a lane (a model group it does not hold right now): the `model` code says "a model is missing", these say the
# missing one is a LANE of the running router, which a wait or a reload cures. "No deployments available for selected model" is not
# here: it is an LLMRateLimitError, a provider cooldown that can run for days, answered by another model (`supervise.stall`).
LANE_MISSING_MARKS = ("proxymodelnotfounderror", "invalid model name passed in model", "there are no healthy deployments for this model")
# A room's context ran out: the request is longer than the model's window. The answer is to condense (`supervise.stall`), and a room stuck after it
# moves to a rung with a larger window (`handover.context_trouble`).
CONTEXT_MARKS = ("context window", "context length", "maximum context", "too long", "token count", "prompt is too long", "reduce the length")
# A provider's allowance is spent (not a passing per-minute limit): the one rule the rig reads, `infra_fault.lane_fault`. The core's gateway
# keeps its own reading of a spent balance (`quota_gate.learn_balance`, separate repository); this is the rig's side of the same text.
SPENT = re.compile(r"exceeded your current quota|insufficient[ _]quota|insufficient[ _](balance|credit|funds)|out of credits", re.I)
WAIT = re.compile(r"per[ _-]?min(ute)?\b|retry[ _-]?(in|after|delay)|try again in|PerMinute", re.I)


def fail_kind(text):
    """The code for what a raw error says; `other` when it says nothing recognisable."""
    text = str(text or "")
    for kind, shape in _KINDS:
        if shape.search(text):
            return kind
    return "other"


def says_lane_missing(text):
    """True when an error says the room's lane is absent from the running router right now (`LANE_MISSING_MARKS`)."""
    low = str(text or "").lower()
    return any(mark in low for mark in LANE_MISSING_MARKS)


def allowance_spent(text):
    """True when an error says a provider's allowance is spent, and not that it asks for a wait (`SPENT` without `WAIT`)."""
    text = str(text or "")
    return bool(SPENT.search(text)) and not WAIT.search(text)


def hit_step_limit(code, detail=""):
    """True when a room's end (`code` and `detail` of its error event, or a panel row's `fail_code`) is its own step limit: the one reading of `max_steps`."""
    return fail_kind("%s %s" % (code or "", detail or "")) == "max_steps"


def error(detail):
    """A room's failure as a page draws it: `{kind, raw}` (a code, and the scrubbed text for the fold); None when there is none."""
    detail = str(detail or "")
    return {"kind": fail_kind(detail), "raw": scrub(detail, 240)} if detail else None
