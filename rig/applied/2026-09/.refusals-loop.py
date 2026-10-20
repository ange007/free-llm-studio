# -*- coding: utf-8 -*-
"""Apply the part that was skipped: the loop still unpacks five columns out of six.

The previous patch used the phrase "the provider's meter, not the model" as its "already applied" sentinel -
and then wrote that same phrase into a comment one step earlier in the same run. So the third step saw its own
words, decided the work was done, and left the loop unpatched: `ValueError: too many values to unpack`.

A sentinel has to be something only the change itself can produce. Here it is the variable name `throttled`
in the loop header.
"""
import ast
import io
import subprocess

TOOL = "/usr/local/bin/model-refusals"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

OLD = lf('''    for served, calls, failed, failed_size, size in rows():
        ratio = failed / float(calls or 1)
        if ratio < MIN_RATIO:
            continue''')
NEW = lf('''    measured = rows()
    # During an outage every route looks broken. If nothing in the window failed for any reason other than
    # throttling, there is nothing to learn about any model - and one pass through a dead quota would
    # otherwise deny the catalogue a model at a time.
    if measured and not any(row[2] for row in measured) and any(row[3] for row in measured):
        say("  every failure in this window is a rate limit - the allowance is spent, nothing to judge")
        measured = []

    for served, calls, failed, throttled, failed_size, size in measured:
        ratio = failed / float(calls or 1)
        if throttled and not failed:
            say("  %-58s %d/%d throttled (429) - the provider's meter, not an answer: reported, not denied"
                % (served[:58] or "(no model recorded)", throttled, calls))
            continue
        if ratio < MIN_RATIO:
            continue''')

if "for served, calls, failed, throttled, failed_size, size in measured:" in text:
    print("  the loop already reads six columns")
else:
    assert OLD in text, "the decision loop is not where this patch expects it"
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
    print("  the loop reads six columns and skips what is only throttled")

result = subprocess.run(["bash", "-lc",
                         "set -a; . /etc/litellm/.env; set +a; model-refusals --dry-run 2>&1 | tail -12"],
                        capture_output=True, text=True, timeout=900)
print((result.stdout or result.stderr or "").rstrip()[-1200:])
