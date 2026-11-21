# -*- coding: utf-8 -*-
"""My comment inside the SQL ate the query: the string is flattened to one line before it is run.

`rows()` sends the query as `query.replace("\\n", " ")`, so a `--` comment swallows everything after it -
`GROUP BY`, `HAVING`, `ORDER BY`, the closing semicolon - and psql answered "syntax error at end of input".
The explanation belongs next to the constant in Python, where it costs nothing and cannot be executed.
"""
import ast
import io
import subprocess

TOOL = "/usr/local/bin/model-refusals"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

BAD = lf("""       -- Refusals only. A rate limit is the provider's meter, not the model's answer, and denying a model
       -- for it removes the one that will work again after the reset (2026-09-08: nemotron-ultra, 90 of 127
       -- \"failures\", all of them 429 during the nightly outage).
""")
if BAD not in text:
    print("  the comment is not inside the query any more")
else:
    text = text.replace(BAD, "", 1)
    NOTE = lf('''# The third column counts **refusals**; the fourth counts rate limits. They are separated because a 429 is
# the provider's meter, not the model's answer: on 2026-09-08 this sweep read 90 of 127 rate-limited calls as
# refusals and denied `nemotron-ultra`, the only head that was working, for five tiers at once.
# The comment lives here rather than in the string: `rows()` flattens the query to a single line, so a `--`
# comment inside it swallows `GROUP BY`, `HAVING` and `ORDER BY`.
SQL = """''')
    text = text.replace(lf('SQL = """'), NOTE, 1)
    ast.parse(text)
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
    print("  the query is one line again, the reason is in Python")

result = subprocess.run(["bash", "-lc",
                         "set -a; . /etc/litellm/.env; set +a; model-refusals --dry-run 2>&1 | tail -14"],
                        capture_output=True, text=True, timeout=900)
print((result.stdout or result.stderr or "").rstrip()[-1400:])
