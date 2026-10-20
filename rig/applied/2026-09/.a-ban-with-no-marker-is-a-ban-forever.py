# -*- coding: utf-8 -*-
"""Let `model-daily-cap` lift a daily-limit ban that nobody remembered to label, and re-file one that is not a ban at all.

Measured on the live gateway policy (/etc/litellm/providers.yaml on 192.168.1.162) on 2026-09-15.

`model-daily-cap` removes yesterday's daily-limit denies at the start of every run, so a model comes
back by itself when the provider's day rolls over. Which entries those are was decided entirely by a
comment: `current_blocks()` matched two regexes that both embed `MARK = "# auto: daily limit"`, and
`drop_block()` refused to touch an entry unless that same literal appeared in its first six lines. The
comment is a fragile key. Any writer that records a dated daily-limit reason without it - an older copy
of this tool, a different guard, a human editing by hand - produces a ban that nothing can ever lift.

Three live entries were in exactly that state, all dated 2026-09-08, all still denied seven days later
against a window that resets nightly:

    moonshotai/kimi-k3              reason: daily limit (2026-09-08), spent 169 of 16
    google/gemma-4-26b-a4b-it:free  reason: daily limit (2026-09-08), spent 879 of 879
    gemma-4-26b-a4b-it:free         reason: the day's window is spent: 879 failures against 0 answers
                                            on 2026-09-08, none of them the health checker

None carried the marker; `current_blocks()` returned them for no run in those seven days. All three
denied `code` and `review` among their tiers - the two agent lanes that ran out of usable models on the
evening of 2026-09-15.

Two changes here.

1. The tool. `current_blocks()` and `drop_block()` now read one shared `deny_entries()` scan and one
   shared `expiry_day()` predicate, so what the tool can see and what it may remove can no longer drift
   apart - that drift is the bug. `expiry_day()` recognises a temporal ban by what the entry says, not
   by whether someone labelled it. The marker path is kept, and the two original marker-anchored
   expressions still run and are merged in, so any policy shape this rewrite has not seen reads exactly
   as before.

   The distinction that matters is which dates are expiries. Almost every reason in this policy carries
   a date and almost none of them is a deadline: "NIM returns 404 for this model - checked twice on
   2026-08-11", "Groq retires it on 2026-08-16", "the owner's decision of 2026-09-04", "auto: refuses
   our requests (2026-09-08), 6/7 failed at ~58k tokens". Those dates record when we looked. Sweeping
   one would put a genuinely dead route back into the chains, which is a worse failure than the stranded
   ban being fixed. So a date alone never counts; it counts only inside one of the two sentences this
   rig writes for an allowance a clock reopens - `daily limit (YYYY-MM-DD)` and `... window is spent
   ... on YYYY-MM-DD`. The self-test below runs the new predicate over a fixture carrying every reason
   string observed live, temporal and structural, and refuses to install unless the four temporal ones
   and only those four come back.

2. One of the three is not a daily limit. Probed 2026-09-15 20:29 with `model-probe --force`:
   `openrouter-free:google/gemma-4-26b-a4b-it:free` answered HTTP 429 "Provider returned error" in
   416 ms, seven days on and long past any nightly reset. It is not our own free-tier allowance that
   refuses - in the same minute `openrouter-free:liquid/lfm-2.5-2.6b:free` answered ok in 939 ms - and
   the model is not dead: the Google route `google|gemma-4-26b-a4b-it` answered ok in 1343 ms the same
   day (probe.json, 02:32). This free OpenRouter copy is throttled at the provider, which is also the
   honest reading of its 879 failures against 0 answers. So both of its deny entries keep their ban and
   have their reason rewritten to say that, dated today - a structural finding, not an expiry, so the
   newly sharper sweep leaves them alone. `moonshotai/kimi-k3` is left for the tool to lift on its next
   run: the bare `kimi-k3` entry ("16 requests/day on the subscription - plan-paid only") and
   `nvidia_nim/moonshotai/kimi-k3` both still match it by substring, so nothing about its routing
   changes either way.

Idempotent: the tool is skipped if it already defines `EXPIRY_SHAPES`, each policy entry is skipped if
it already carries the new reason. Validates with `ast.parse` / `yaml.safe_load` before writing, keeps
the mode across `os.replace`, and leaves a `.bak-a-ban-with-no-marker-is-a-ban-forever` beside each file.
"""
import ast
import io
import os
import shutil

SLUG = "a-ban-with-no-marker-is-a-ban-forever"
TOOL = "/usr/local/bin/model-daily-cap"
POLICY = "/etc/litellm/providers.yaml"

# The region of `model-daily-cap` that is replaced: from `current_blocks` up to (not including)
# `catalogue_id_for`, i.e. exactly `current_blocks` and `drop_block`.
HEAD = "def current_blocks(policy_text):"
TAIL = "def catalogue_id_for(model):"

NEW = r'''# What makes a date inside a deny reason an *expiry* rather than a *citation*.
#
# Almost every reason in this policy carries a date, and almost none of them is a deadline. "NIM returns
# 404 for this model - checked twice on 2026-08-11", "Groq retires it on 2026-08-16", "the owner's
# decision of 2026-09-04", "auto: refuses our requests (2026-09-08), 6/7 failed at ~58k tokens": each of
# those dates says when we looked, not when the ban stops being true. Sweeping one of them would put a
# genuinely dead route back into the chains, which is a far worse failure than the stranded ban this
# guards against. So a date on its own is never enough. It counts as an expiry only when it sits inside
# one of the two sentences this rig writes for an allowance that a clock reopens:
#
#   * `daily limit (YYYY-MM-DD)`               - what `add_block()` writes, quoted or in the old comment;
#   * `... window is spent ... on YYYY-MM-DD`  - the refusal-storm phrasing.
#
# Both name a counter that resets at a known hour. Everything else is evidence, and evidence does not
# expire.
EXPIRY_SHAPES = (
    re.compile(r"daily limit\s*\((\d{4}-\d{2}-\d{2})\)"),
    re.compile(r"window is spent\b[^\n]*?\bon (\d{4}-\d{2}-\d{2})"),
)


def deny_entries(policy_text):
    """`(name, key line, one past the last line)` for every mapping entry under `deny:`.

    One reader for both `current_blocks` and `drop_block`, on purpose: the bug this replaces was those
    two disagreeing about what a daily-limit entry looks like, and a ban the tool can see but not remove
    is no better than one it cannot see at all.
    """
    lines = policy_text.splitlines(True)
    first = None
    for number, line in enumerate(lines):
        if line.rstrip("\n") == "deny:":
            first = number + 1
            break
    if first is None:
        return lines, []
    found, index = [], first
    while index < len(lines):
        if lines[index].strip() and not lines[index].startswith(" "):
            break                                            # the next top-level key ends the section
        head = re.match(r"^  (\S+):\s*$", lines[index])
        if not head:
            index += 1                                       # a one-line `name: reason`, a blank, a comment
            continue
        body = index + 1
        while body < len(lines) and (lines[body].startswith("    ") or lines[body].startswith("  #")):
            body += 1
        found.append((head.group(1), index, body))
        index = body
    return lines, found


def expiry_day(entry_text):
    """The day a deny entry expires, or None when its ban is structural.

    The marker comment `# auto: daily limit` is still honoured - but it is no longer required, and that
    is the whole point. It was a fragile key: any writer that recorded a dated daily-limit reason without
    that exact comment (an older copy of this tool, a different guard, a human editing by hand) produced
    a ban nothing could ever lift, because `current_blocks` and `drop_block` both matched on the comment
    rather than on what the entry says. Measured on the live policy 2026-09-15: three entries -
    `moonshotai/kimi-k3`, `google/gemma-4-26b-a4b-it:free` and `gemma-4-26b-a4b-it:free` - carried a
    daily-limit reason dated 2026-09-08 with no marker and had sat there for seven days, against a window
    that resets nightly. All three denied `code` and `review`, the two lanes that ran out of usable
    models that evening.
    """
    days = [found.group(1) for shape in EXPIRY_SHAPES for found in shape.finditer(entry_text)]
    if days:
        return max(days)
    # A marker with its date somewhere else in the entry: an older hand-written form. Accepting a bare
    # date here is safe only because the marker itself has already said this is a daily limit.
    if MARK in entry_text:
        found = re.search(r"(\d{4}-\d{2}-\d{2})", entry_text)
        if found:
            return found.group(1)
    return None


def current_blocks(policy_text):
    """Models parked by an allowance a clock reopens, and the day each was parked on.

    Two forms, because the writer moved and the reader did not. `add_block()` puts the date in a quoted
    scalar - `reason: "daily limit (2026-09-10), spent 25 of 20"` - after `reason: # auto: ...` was found
    to parse to null. This function kept looking for that null-parsing comment form and so matched nothing
    on the very file it writes: measured 2026-09-12, `{}` against a policy holding eight dated denies, the
    oldest from 2026-09-08. Nothing was ever restored, and because `blocked_now` is built from this dict
    every pass appended another copy of a rule already in the file - 28 of `gemini-3.5-flash`, 22 of
    `gemini-3.6-flash`. The legacy form is kept so an older policy file still reads.

    The newest date wins. A model parked days ago and parked again today must not be restored by the old
    copy, and `drop_block()` removes every copy at once.

    Since 2026-09-15 the entry decides, through `expiry_day`, instead of the marker comment - see that
    function for the three entries a marker-only reader had stranded for a week. The two marker-anchored
    expressions below are kept and merged in, so a policy shaped in some way this rewrite has not seen
    still reads exactly as it used to.
    """
    blocks = {}
    lines, entries = deny_entries(policy_text)
    for name, start, end in entries:
        day = expiry_day("".join(lines[start + 1:end]))
        if day and day > blocks.get(name, ""):
            blocks[name] = day
    quoted = (r"\n  (\S+?):\n\s+%s\n(?:\s+#[^\n]*\n)*"
              r"\s+reason:\s*[\"']?daily limit \(([0-9-]+)\)" % re.escape(MARK))
    legacy = r"\n  (\S+?):\n(?:\s+#[^\n]*\n)*\s+reason: %s \(([0-9-]+)\)[^\n]*\n" % MARK
    for expression in (quoted, legacy):
        for match in re.finditer(expression, policy_text):
            name, day = match.group(1), match.group(2)
            if day > blocks.get(name, ""):
                blocks[name] = day
    return blocks


def drop_block(policy_text, model):
    """Remove every temporal deny entry for this model, and leave a structural one exactly where it is.

    The test is `expiry_day`, the same one `current_blocks` reads with. That matters in both directions.
    A ban this tool can see but not remove stays forever; and now that seeing no longer needs the marker,
    removing must not need it either, or the newly visible entries would be found every run and dropped
    never. It matters the other way too: `add_block` calls this first so that parking a model twice is
    idempotent rather than additive, and a key that also carries a permanent decision - `kimi-k3`, "16
    requests/day on the subscription - plan-paid only" - has to survive being parked and unparked. Only
    entries whose reason names a resetting allowance are touched.
    """
    lines, entries = deny_entries(policy_text)
    doomed = set()
    for name, start, end in entries:
        if name == model and expiry_day("".join(lines[start + 1:end])):
            doomed.update(range(start, end))
    if not doomed:
        return policy_text, False
    return "".join(line for number, line in enumerate(lines) if number not in doomed), True


'''

# ---------------------------------------------------------------------------------------------
# The self-test fixture: every reason string observed in the live deny map on 2026-09-15, the four
# temporal ones and nine structural ones that carry a date of their own. The new predicate has to
# separate them exactly, or nothing is installed.
# ---------------------------------------------------------------------------------------------
FIXTURE = '''enabled: []
tiers: {}
deny:
  gemini-3.5-flash:
    # auto: daily limit
    # Spent 29 of 20 in a day - after that the provider returns 429.
    reason: "daily limit (2026-09-15), spent 29 of 20"
    tiers: [code, review]
  legacy-marker-form:
    reason: # auto: daily limit (2026-09-10), spent 25 of 20
    tiers: [code]
  moonshotai/kimi-k3:
    reason: daily limit (2026-09-08), spent 169 of 16
    tiers:
    - code
    - review
  gemma-4-26b-a4b-it:free:
    reason: 'the day''s window is spent: 879 failures against 0 answers on 2026-09-08, none of them the
      health checker'
    tiers:
    - code
    - review
  kimi-k3:
    reason: 16 requests/day on the subscription - plan-paid only
    providers:
    - opencode-go
  kimi-k2.6:
    reason: NIM returns 404 for this model - checked twice on 2026-08-11, the route genuinely does not
      exist
  llama-3.3-70b:
    reason: Groq retires it on 2026-08-16; replacement - gpt-oss-120b / qwen3.6-27b
  -contributor:
    reason: collects our data for training - the owner's decision of 2026-09-04
  nvidia/nemotron-3-ultra-550b-a55b:
    reason: 'auto: refuses our requests (2026-09-08), 6/7 failed at ~58k tokens'
  poolside/laguna-xs-2.1:
    # auto: model-guard on 2026-09-10: a 46k-token request with tools got "prose".
    reason: "prose at agent request size (2026-09-10)"
  nemotron-3-nano-omni:
    reason: answers with non-text tokens on agent work (2026-09-07); invented namespaces (2026-09-04)
  stealth/ox-alpha: the free window ended 2026-08-24
  nvidia_nim/moonshotai/kimi-k3:
    reason: 16 requests a day is the measured allowance and it took 169 - spent, and it answers 0 of them
  minimax-m3:
    reason: "opencode-go route: 100% failure on 6 of the last 8 measured days (2026-09-07..2026-09-14)"
'''

EXPECTED = {
    "gemini-3.5-flash": "2026-09-15",
    "legacy-marker-form": "2026-09-10",
    "moonshotai/kimi-k3": "2026-09-08",
    "gemma-4-26b-a4b-it:free": "2026-09-08",
}

# ---------------------------------------------------------------------------------------------
# The policy edit: both deny keys for the OpenRouter free copy of gemma-4-26b-a4b-it keep their ban
# and stop claiming to be an expired daily limit.
# ---------------------------------------------------------------------------------------------
GEMMA_KEYS = ("google/gemma-4-26b-a4b-it:free", "gemma-4-26b-a4b-it:free")
GEMMA_COMMENT = [
    '    # Not a spent day, and not ours. Probed 2026-09-15 20:29 with `model-probe --force`, seven days\n',
    '    # after this entry was first written and long past any nightly reset: OpenRouter answered\n',
    '    # HTTP 429 "Provider returned error" in 416 ms. Our own free-tier allowance is not what refuses -\n',
    '    # in the same minute `openrouter-free:liquid/lfm-2.5-2.6b:free` answered ok in 939 ms - and the\n',
    '    # model itself is alive: the Google route `google|gemma-4-26b-a4b-it` answered ok in 1343 ms the\n',
    '    # same day. It is this free OpenRouter copy that the provider throttles for us, which is also the\n',
    '    # honest reading of the 879 failures against 0 answers on 2026-09-08. Probe again before lifting.\n',
]
GEMMA_REASON = ('    reason: "the free OpenRouter copy is throttled at the provider, not by our own allowance: '
                'HTTP 429 to a direct probe on 2026-09-15, after 879 failures against 0 answers on 2026-09-08"\n')


def install(path, text):
    """Write `text` over `path`, keeping the mode and leaving a backup, without ever a half-written file."""
    mode = os.stat(path).st_mode
    shutil.copy2(path, "%s.bak-%s" % (path, SLUG))
    fresh = "%s.new-%s" % (path, SLUG)
    io.open(fresh, "w", encoding="utf-8", newline="\n").write(text)
    os.chmod(fresh, mode)
    os.replace(fresh, path)


def self_test(source):
    """Run the patched tool's own classifier over the fixture. Nothing is installed unless it agrees."""
    import yaml
    yaml.safe_load(FIXTURE)                                   # the fixture must be a real policy shape
    namespace = {"__name__": "_model_daily_cap_under_test"}
    exec(compile(source, TOOL, "exec"), namespace)            # noqa: S102 - the file we are about to install
    seen = namespace["current_blocks"](FIXTURE)
    assert seen == EXPECTED, "the temporal set is wrong: %r" % (seen,)
    # A structural key with a date in it must survive a drop, including one that shares a name with a
    # temporal entry: `kimi-k3` is `moonshotai/kimi-k3`'s permanent twin.
    for structural in ("kimi-k3", "kimi-k2.6", "llama-3.3-70b", "-contributor", "poolside/laguna-xs-2.1",
                       "nvidia/nemotron-3-ultra-550b-a55b", "nvidia_nim/moonshotai/kimi-k3", "minimax-m3",
                       "nemotron-3-nano-omni"):
        after, dropped = namespace["drop_block"](FIXTURE, structural)
        assert not dropped and after == FIXTURE, "a structural deny would be swept: %s" % structural
    for temporal in EXPECTED:
        after, dropped = namespace["drop_block"](FIXTURE, temporal)
        assert dropped and ("\n  %s:\n" % temporal) not in after, "%s was not dropped" % temporal
        yaml.safe_load(after)
    # The one that must not move: dropping the model also named by a permanent rule leaves that rule.
    after, _ = namespace["drop_block"](FIXTURE, "moonshotai/kimi-k3")
    assert "\n  kimi-k3:\n" in after, "the permanent kimi-k3 rule went with the dated copy"
    print("  self-test: %d temporal entries found, 9 structural ones left alone" % len(seen))


def patch_tool():
    text = io.open(TOOL, encoding="utf-8").read()
    if "EXPIRY_SHAPES" in text:
        print("  %s already reads the reason itself - leaving it alone" % TOOL)
        return
    start, end = text.index(HEAD), text.index(TAIL)
    old = text[start:end]
    assert "re.escape(MARK)" in old and "MARK in \"\".join(" in old, \
        "the marker-only current_blocks/drop_block are not where this patch expects them"
    fresh = text[:start] + NEW + text[end:]
    ast.parse(fresh)
    self_test(fresh)
    install(TOOL, fresh)
    print("  %s: a dated daily-limit deny is now recognised by its reason, not by a comment" % TOOL)


def rewrite_reason(text, key):
    """Replace one deny entry's `reason` (and any folded continuation) with the probed finding."""
    lines = text.splitlines(True)
    for number, line in enumerate(lines):
        if line.rstrip("\n") != "  %s:" % key:
            continue
        body = number + 1
        end = body
        while end < len(lines) and (lines[end].startswith("    ") or lines[end].startswith("  #")):
            end += 1
        entry = lines[body:end]
        if GEMMA_REASON in entry:
            return text, False
        out, index, replaced = [], 0, False
        while index < len(entry):
            if entry[index].startswith("    reason:"):
                index += 1
                # a folded scalar continues on lines indented deeper than the key it belongs to
                while index < len(entry) and entry[index].startswith("     "):
                    index += 1
                out.extend(GEMMA_COMMENT)
                out.append(GEMMA_REASON)
                replaced = True
                continue
            out.append(entry[index])
            index += 1
        if not replaced:
            return text, False
        return "".join(lines[:body] + out + lines[end:]), True
    return text, False


def patch_policy():
    import yaml
    text = io.open(POLICY, encoding="utf-8").read()
    fresh, touched = text, []
    for key in GEMMA_KEYS:
        fresh, changed = rewrite_reason(fresh, key)
        if changed:
            touched.append(key)
    if not touched:
        print("  %s: both gemma entries already state the probed finding" % POLICY)
        return
    parsed = yaml.safe_load(fresh)
    assert parsed and "deny" in parsed and "tiers" in parsed and "enabled" in parsed, \
        "the policy would be incomplete after the edit"
    for key in GEMMA_KEYS:
        assert key in parsed["deny"], "%s lost its deny entry" % key
    assert len(parsed["deny"]) == len(yaml.safe_load(text)["deny"]), "the deny map changed size"
    install(POLICY, fresh)
    print("  %s: %s now record a provider-side throttle, not an expired day" % (POLICY, ", ".join(touched)))


patch_tool()
patch_policy()
