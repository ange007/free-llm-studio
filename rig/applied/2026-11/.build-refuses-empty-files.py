# -*- coding: utf-8 -*-
"""Refuse to publish an empty file, and quote the clean-host run that found one.

`make-core.sh` copied `model-bootstrap` as **0 bytes** and finished with "ready: nothing private survived
the build". Nothing private had, and nothing useful either: the mirror's copy had been truncated by a sync,
the Windows copy alongside it was empty too, and the gateway had never had the tool installed - so the only
surviving copy was in a previous build under /tmp.

The install on a clean container is what surfaced it, in the one step that needs that tool:

    == the routes
       nothing measured yet - writing a starter config from what the providers claim
    [!!] no config was produced. /usr/local/bin/model-bootstrap --show says why

`model-bootstrap --show` printed nothing at all, because there was nothing to run. A build check that looks
for secrets and not for emptiness will publish this again, so the pre-publication check gains one question:
is any file we are about to ship empty? Empty is never correct here - every path in the manifest is a tool,
a unit or a document.

The same run's second half goes into SETUP-CORE.md, because the page has to answer "what happens if I run
it twice" with output rather than a promise.
"""
import io

BUILD = "/mnt/mega/free-llm/rig/make-core.sh"
text = io.open(BUILD, encoding="utf-8").read().replace("\r\n", "\n")

ANCHOR = "-- pre-publication check --"
GUARD = '''-- pre-publication check --"

# Empty is never correct: every path in the manifest is a tool, a unit or a document. A sync truncated
# `model-bootstrap` to zero bytes and the build shipped it, saying "ready" - the failure only appeared on a
# clean host, in the one install step that runs it.
empty="$(find "$TO" -type f -size 0 -not -name '.gitignore' 2>/dev/null | sed "s|$TO/||")"
if [ -n "$empty" ]; then
    echo "   [!!] empty file(s) in the build - the source copy is truncated, not the build:"
    echo "$empty" | sed 's/^/        /'
    echo "        restore them before publishing; a previous build under /tmp/core-build often still has them"
    exit 1
fi
echo "'''

if "Empty is never correct" in text:
    print("  the build already refuses empty files")
else:
    assert ANCHOR in text, "the pre-publication check is not where this patch expects it"
    # The anchor is inside an `echo "..."` line: the guard reopens the same echo so the section header still
    # prints in its place.
    text = text.replace(ANCHOR + '"', GUARD, 1)
    io.open(BUILD + ".bak-empty", "w", encoding="utf-8").write(io.open(BUILD, encoding="utf-8").read())
    io.open(BUILD, "w", encoding="utf-8", newline="\n").write(text)
    print("  the build now refuses to publish an empty file")

# ---------------------------------------------------------------- SETUP-CORE.md
PAGE = "/mnt/mega/free-llm/SETUP-CORE.md"
page = io.open(PAGE, encoding="utf-8").read().replace("\r\n", "\n")

HEAD = "## Upgrading, and running it twice"
BLOCK = """## Upgrading, and running it twice

Run it again. That is the whole answer, and it is the first thing anybody does after a failure, so it is
tested rather than promised. The second run on the same host, measured 2026-09-08 - the only differences
from the first are the timer timestamps and one extra line:

```
== looking at what is already installed
   policy: /etc/litellm/providers.yaml exists and will be kept
   keys: /etc/litellm/.env exists and will be kept
   the service is running; it will be restarted at the end
...
== answering as both an OpenAI and an Anthropic endpoint
   GET  /v1/models    -> 200
   POST /v1/messages  -> 200
```

The routing block is **absent** on the second run: `config.yaml` is written once, from what the providers
claim, and after that it belongs to `model-plan` and the measurements. The first run wrote it like this:

```
== the routes
   nothing measured yet - writing a starter config from what the providers claim
     0 claim tools and a 32k window; using 7 of them
     reasoning  openai/gpt-oss-120b        the hard turn: a plan, a design decision, a long diff
     code       openai/gpt-oss-20b         ordinary agent work, the default
     review     groq/compound-mini         reading a change and judging it
     plan       groq/compound              planning and short reasoning
     fast       openai/gpt-oss-safeguard-20b   titles, summaries, one-liners
     bulk       qwen/qwen3.6-27b           mass, unattended, tolerant of a bad answer
     wrote /etc/litellm/config.yaml: 18 entries, 6 lanes with fallbacks
```

That is one provider's key (Groq, in this run) turned into six working lanes with fallbacks, before anything
has been measured at all. `0 claim tools and a 32k window` is not a mistake: Groq's listing says nothing
about either, so the bootstrap falls back to using them anyway and lets `model-guard` find out - which it
does within the hour.

"""

if "The routing block is **absent** on the second run" in page:
    print("  SETUP-CORE.md already quotes the second run")
else:
    assert HEAD in page, "the upgrade section is not as expected"
    io.open(PAGE, "w", encoding="utf-8", newline="\n").write(page.replace(HEAD + "\n", BLOCK, 1))
    print("  SETUP-CORE.md quotes the second run and the bootstrap it does not repeat")
