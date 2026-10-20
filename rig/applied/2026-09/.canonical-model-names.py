# -*- coding: utf-8 -*-
"""The same model under two providers is spelled two ways, so the rating did not transfer.

Cerebras serves `qwen-3.8-27b` and `gemma-4-31b`; our catalogue already knows those models as
`qwen/qwen3.8-27b` and `google/gemma-4-31b-it`. Comparing the tails of those strings fails on a dash and on
an `-it` suffix, so two of three discovered models arrived unrated - and an unrated model cannot lead a tier,
which is why adding a provider changed nothing in the plan.

So the comparison uses a canonical form: lower-cased, provider prefix and variant suffix removed, every
non-alphanumeric character dropped, and the family suffixes that mean "instruct-tuned" taken off, because
`gemma-4-31b` and `gemma-4-31b-it` are the same weights for our purposes.

    qwen-3.8-27b        -> qwen3827b
    qwen/qwen3.8-27b    -> qwen3827b
    gemma-4-31b         -> gemma431b
    google/gemma-4-31b-it -> gemma431b

Deliberately not fuzzy: no substring matching, no edit distance. A canonical form either matches or it does
not, and a wrong match would give a model somebody else's rating.
"""
import ast
import io

TOOL = "/usr/local/bin/provider-discover"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

HELPER = lf('''
def canonical(model_id):
    """One spelling for one model, so a rating can be found across providers.

    Providers disagree about dashes, dots and the `-it` / `-instruct` suffix: Cerebras says
    `qwen-3.8-27b`, our catalogue says `qwen/qwen3.8-27b`, Google says `gemma-4-31b-it`. The canonical form
    drops the provider prefix, the `:free`-style variant suffix, every non-alphanumeric character and the
    instruct markers - and nothing else. It either matches or it does not; there is no fuzzy fallback,
    because a wrong match hands a model somebody else's score.
    """
    name = str(model_id or "").split("/")[-1].split(":")[0].lower()
    for suffix in ("-it", "-instruct", "-inst", "-chat", "-turbo"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
    return "".join(ch for ch in name if ch.isalnum())

''')
if "def canonical(" not in text:
    text = text.replace(lf("\ndef inherit_quality("), HELPER + lf("\ndef inherit_quality("), 1)
    print("  canonical() added")

OLD = lf('''            key = str(item.get("id") or "").split("/")[-1].split(":")[0].lower()
            if key and key not in known:
                known[key] = (float(item["quality"]), basket)''')
NEW = lf('''            key = canonical(item.get("id"))
            if key and key not in known:
                known[key] = (float(item["quality"]), basket)''')
if "known[key] = (float(item[\"quality\"]), basket)" in text and "canonical(item.get(\"id\"))" not in text:
    assert OLD in text, "the index build is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = lf('''        key = str(row.get("id") or "").split("/")[-1].split(":")[0].lower()
        hit = known.get(key)''')
NEW = lf('''        key = canonical(row.get("id"))
        hit = known.get(key)''')
if 'hit = known.get(key)' in text and 'key = canonical(row.get("id"))' not in text:
    assert OLD in text, "the lookup is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the lookup compares canonical names")

ast.parse(text)
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  provider-discover parses")
