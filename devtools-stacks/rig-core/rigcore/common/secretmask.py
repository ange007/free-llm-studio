"""`secretmask` - the one answer to "is this a secret, and how is it masked". Standard library only.

This file is `rigcore.common.secretmask` AND, byte for byte, `secretmask.py` beside every host script that has no rigcore (the gateway
host's `rig-unit-failed`, the app host's guards, `rig-notify` on every host): `devtools-stacks/rig-core/shared-copies.json` lists the
places and `tests/test_secretmask_2026_10_22.py` holds them equal. It is imported by bare name there, so it imports nothing of the rig.

    mask_text(text, values=())   `text` with each of `values` (the secrets in force) and every key-shaped string replaced by `•••`;
                            whitespace and length outside a hit are kept, so it is safe over a whole JSON body or a log line
    find(text)              the key-shaped strings in `text` (each cut at 24 characters): what the commit gate refuses
    SHAPES / PATTERNS       the table: (name, regex) pairs and the bare regexes. The CI greps, the commit gate and the maskers all read it
    PREFIXES                the key prefixes alone, for a reader that masks more loosely (`scrub`, which works on one sentence)

A shape is an unmistakable one: a provider's prefix plus the body length that provider issues, so a commit sha, a model id
(`xai-grok-4-fast`) or a script name (`sk-worktree-rooms`) is never touched. What the table cannot know is a secret that has no shape; those
are masked by value (`values`), which is why a caller that holds the gateway key, the bot token or the panel token passes them.

Why a table here and not in each script: eleven lists once stood in the rig (audit 2026-10-22, F5) and each missed what another had. The
panel's last guard lacked every provider shape but `sk-`, and `rig-notify` masked nothing.
"""
import re

MASK = "•••"
KNOWN_MIN = 12            # a shorter "secret" would mask ordinary words; none of this rig's keys is that short

# Key prefixes (each followed by `-` or `_`), for a reader that masks by prefix alone on short, free text.
PREFIXES = ("sk", "nvapi", "gsk", "xai", "hf", "ghp", "gho", "ghs", "ghu", "ghr", "csk", "pplx", "fw", "r8", "glpat", "xox[abprs]")

BOT_TOKEN = r"[0-9]{6,}:[A-Za-z0-9_\-]{30,}"      # `<bot id>:<35 characters>`; the panel's settings accept exactly this shape too
_B = r"(?<![A-Za-z0-9])"                                   # a key does not start inside a longer word: `task-`, `risk-` never match `sk-`
SHAPES = (
    # OpenAI, OpenRouter (`sk-or-v1-`), Anthropic (`sk-ant-api03-`), the gateway's own. Up to three short segments, then a run of 20+ characters
    # with no hyphen: the rig's task ids start `sk-run-...` and `sk-worktree-...` and are all short hyphenated words, so they never match.
    ("sk key", _B + r"sk-(?:[A-Za-z0-9]{1,12}-){0,3}[A-Za-z0-9_]{20,}[A-Za-z0-9_\-]*"),
    ("stripe key", _B + r"[spr]k_live_[A-Za-z0-9]{8,}"),
    ("nvidia key", _B + r"nvapi-[A-Za-z0-9_\-]{20,}"),
    ("groq key", _B + r"gsk_[A-Za-z0-9]{20,}"),
    ("xai key", _B + r"xai-[A-Za-z0-9]{20,}"),
    ("hugging face key", _B + r"hf_[A-Za-z0-9]{20,}"),
    ("github token", _B + r"gh[pousr]_[A-Za-z0-9]{20,}"),
    ("github pat", _B + r"github_pat_[A-Za-z0-9_]{20,}"),
    ("gitlab token", _B + r"glpat-[A-Za-z0-9_\-]{20,}"),
    ("cerebras / perplexity / fireworks / replicate key", _B + r"(?:csk-|pplx-|fw_|r8_)[A-Za-z0-9]{20,}"),
    ("slack token", _B + r"xox[abprs]-[A-Za-z0-9\-]{10,}"),
    ("google key", _B + r"AIza[A-Za-z0-9_\-]{20,}"),
    ("aws key id", _B + r"(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])"),
    ("bearer header", r"(?i:\bBearer)\s+[A-Za-z0-9._~+/=\-]{20,}"),
    ("telegram bot token", _B + BOT_TOKEN),
    # The header of a private key, the base64 lines after it (32+ characters each, so prose after a bare header is left alone; a JSON-escaped
    # `\n` counts as a line break and a quote ends the run) and the END line when it is there.
    ("private key block", r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:(?:\s|\\[nr])*[A-Za-z0-9+/=]{32,})*(?:(?:\s|\\[nr])*-----END [A-Z ]*PRIVATE KEY-----)?"),
)
PATTERNS = tuple(pattern for _name, pattern in SHAPES)       # bare regex strings, no capturing group: `re.findall` returns whole hits
_COMPILED = tuple(re.compile(pattern) for pattern in PATTERNS)
# The same table as ONE `grep -P` pattern, for the scans that read a tree (the CI check, the publish scripts): every shape but the bearer
# header, which is prose in a source file. `rig/key-shapes.pcre` and the two inline copies are held equal to it by tests/test_secretmask_2026_10_22.py.
GREP_PCRE = "|".join(pattern for name, pattern in SHAPES if name != "bearer header")


def mask_values(text, values=()):
    """`text` with each of `values` (exact match, at least `KNOWN_MIN` long, longest first) replaced by `MASK`."""
    out = str(text if text is not None else "")
    for value in sorted({str(v) for v in (values or ()) if v and len(str(v)) >= KNOWN_MIN}, key=len, reverse=True):
        out = out.replace(value, MASK)
    return out


def mask_shapes(text):
    """`text` with every key-shaped string replaced by `MASK`."""
    out = str(text if text is not None else "")
    for shape in _COMPILED:
        out = shape.sub(MASK, out)
    return out


def mask_text(text, values=()):
    """`text` with the secrets in force (`values`) and every key-shaped string replaced by `MASK`; whitespace and length outside a hit are kept."""
    return mask_shapes(mask_values(text, values))


def find(text):
    """The key-shaped strings in `text`, each cut at 24 characters: what the commit gate refuses (empty means none)."""
    text = str(text if text is not None else "")
    return [hit[:24] for shape in _COMPILED for hit in shape.findall(text)]


# Secret-shaped FILE names (design 2026-10-25 project sources and sync, 3.5): what a guard narrows to owner + group (never other users), what
# a sync to a third-party storage never carries, what a check lists as a finding when it is open to others. A name, not a path; fnmatch shapes.
FILE_SHAPES = (".env", ".env.*", "*.env", "*.key", "*.pem", "id_*", "keys.md")
# Names of those shapes that hold nothing secret: an example file, an ssh public key. A `*.key` stays in even when it is a public half (an
# oauth-public.key open to others can be REPLACED, and the app then trusts tokens somebody else signed).
FILE_NOT_SECRET = ("*example*", "*.pub")


def _name_glob(shapes):
    """One regex for a tuple of name shapes (`*` any run of characters, everything else literal)."""
    return re.compile("^(?:%s)$" % "|".join(re.escape(shape).replace(r"\*", ".*") for shape in shapes))


_SECRET_NAME, _NOT_SECRET_NAME = _name_glob(FILE_SHAPES), _name_glob(FILE_NOT_SECRET)


def is_secret_file(name):
    """True when the file NAME has a secret's shape (`FILE_SHAPES`) and is not an example or an ssh public key (`FILE_NOT_SECRET`)."""
    name = str(name or "")
    return bool(_SECRET_NAME.match(name)) and not _NOT_SECRET_NAME.match(name)
