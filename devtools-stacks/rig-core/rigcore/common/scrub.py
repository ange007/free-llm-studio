"""`rigcore.common.scrub` - the one place raw provider text is made safe for a page.

A litellm exception carries the key it was called with (`Received API Key = sk-...`), and a room's `fail_detail`
is that exception verbatim. No page may show it. Five functions, all pure:

    mask_known(text, values)  the last guard on a whole answer or log line: the secrets in force, a bot token, a long `sk-` key

    scrub(text, limit)   the text with every key-shaped string replaced by `•••`, cut at a word (never inside one)
    plain(text, limit)   scrub, and no markdown left in it (`**bold**`, backticks, links): owner text is not a document
    fail_kind(text)      what went wrong, as a code the page words in its own language: `auth`, `quota`,
                         `rate_limit`, `timeout`, `max_steps` (the room used up its step limit), `model` (the gateway does not know the model asked for: the
                         rig's fault), `bad_request`, `restart` (the canvas restarted under the room), `provider_down` or `other`
    git_path(raw)        a path as git prints it when it quotes it (octal escapes), decoded

The panel shows `fail_kind` as a sentence and offers `scrub(...)` only folded, as "the raw text".
"""
import re

MASK = "•••"

# A key by its prefix (the providers this rig uses and the usual others), a bearer header, a `name = value` pair
# whose name says secret, and a long unbroken mixed token (an `.env` value of no known prefix: 28+ letters and
# digits, at least one of each - task ids have hyphens and never match).
_PREFIXED = re.compile(r"(?<![A-Za-z0-9])(?:sk|nvapi|gsk|xai|hf|ghp|gho|ghs|ghu|csk|pplx|fw|r8|xox[abprs])[-_][A-Za-z0-9_.\-]{3,}")
_GOOGLE = re.compile(r"AIza[A-Za-z0-9_\-]{8,}")
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=\-]{6,}")
_NAMED = re.compile(r"(?i)\b((?:api[_ -]?key|access[_ -]?key|secret|token|password|authorization)\s*(?:=|:)\s*)(['\"]?)[^\s'\",;]{4,}")
_LONG = re.compile(r"(?<![A-Za-z0-9])(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{28,}(?![A-Za-z0-9])")


def scrub(text, limit=None):
    """`text` with no key-shaped string in it, whitespace collapsed, cut at `limit` on a word boundary with `…`."""
    out = " ".join(str(text or "").split())
    out = _BEARER.sub("Bearer " + MASK, out)
    out = _NAMED.sub(lambda m: m.group(1) + m.group(2) + MASK, out)
    for shape in (_PREFIXED, _GOOGLE, _LONG):
        out = shape.sub(MASK, out)
    return clip(out, limit) if limit else out


# What a panel answer or an actions.log line is passed through on its way out: the secrets this host actually holds (exact
# match, so a commit sha or a model id is never touched), a Telegram bot token by its unmistakable shape, and a long `sk-` key.
_BOT_TOKEN = re.compile(r"(?<![A-Za-z0-9])[0-9]{6,}:[A-Za-z0-9_-]{30,}")
_SK_KEY = re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_.\-]{20,}")
_KNOWN_MIN = 12          # a shorter "secret" would mask ordinary words; none of this rig's keys is that short


def mask_known(text, values=()):
    """`text` with each of `values` (the secrets in force), any bot token and any long `sk-` key replaced by `•••`.
    Whitespace and length are kept, unlike `scrub`: this runs on a whole JSON body or a log line, not on one sentence."""
    out = str(text if text is not None else "")
    for value in sorted({str(v) for v in values if v and len(str(v)) >= _KNOWN_MIN}, key=len, reverse=True):
        out = out.replace(value, MASK)
    for shape in (_BOT_TOKEN, _SK_KEY):
        out = shape.sub(MASK, out)
    return out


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
_KINDS = (
    # Before every status-code rule: "maximum iterations limit (500)" is the room's own step limit, not an HTTP 500.
    ("max_steps", re.compile(r"(?i)maximum iterations|MaxIterationsReached|iteration limit")),
    ("auth", re.compile(r"(?i)authentication|unauthori[sz]ed|invalid[^.]{0,30}(?:token|api key|key)|\b401\b|\b403\b|permission denied")),
    ("quota", re.compile(r"(?i)quota|insufficient|credit|billing|payment|exceeded your current|\b402\b")),
    ("rate_limit", re.compile(r"(?i)rate[ _-]?limit|too many requests|\b429\b")),
    ("timeout", re.compile(r"(?i)time[d ]?[ -]?out|deadline exceeded|\b408\b|\b504\b")),
    ("model", re.compile(r"(?i)invalid model name|unknown model|no such model|model[ _]?not[ _]?found|model[^.\n]{0,40}(?:not found|does not exist)")),
    ("bad_request", re.compile(r"(?i)bad ?request|context[ _]?(?:window|length)|invalid[ _]request|\b400\b|\b422\b")),
    ("restart", re.compile(r"(?i)restart occurred|interrupted by (?:a )?restart")),
    ("provider_down", re.compile(r"(?i)service ?unavailable|internal ?server|overloaded|connection|mid-?stream|bad gateway|\b50[0-3]\b")),
)


def fail_kind(text):
    """The code for what a raw error says; `other` when it says nothing recognisable."""
    text = str(text or "")
    for kind, shape in _KINDS:
        if shape.search(text):
            return kind
    return "other"


def error(detail):
    """A room's failure as a page draws it: `{kind, raw}` (a code, and the scrubbed text for the fold); None when there is none."""
    detail = str(detail or "")
    return {"kind": fail_kind(detail), "raw": scrub(detail, 240)} if detail else None
