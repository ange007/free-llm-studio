# -*- coding: utf-8 -*-
"""Make every provider carry the same facts per model, by enriching what the catalogue already has.

Measured coverage before this (models with the fact / models in the basket):

    basket             n   context   tools   price   quality
    nim               81      41       0       0       13
    mistral           46      46       0       0        3
    google            40      40       0       0       21
    openrouter-free   19      19       0       0       13
    groq              14      14       0       0        4
    llm7               3       3       3       3        0

Only the newest path - discovery - reads per-model markers, so only `llm7` has them. The older baskets come
from `model-catalog`'s per-provider readers, which record a context window (except for half of NIM) and
nothing about tools or per-model terms. That is why "does this model support tools" is answered by our own
probes, one model at a time, and "is this model free" is answered at the provider level.

So discovery gains `--merge`: ask the provider, and **fill the blanks** in the basket it already has -
context, tools, tier, pricing, availability - without touching anything we measured ourselves (`tools_ok`,
latencies, bench results) and without dropping models the listing does not mention. A provider that lists
nothing useful leaves the basket exactly as it was.

    provider-discover --all --merge      enrich every basket we hold a key for
"""
import ast
import io

TOOL = "/usr/local/bin/provider-discover"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

HELPER = lf('''
# The fields discovery is allowed to fill in. Everything else in a catalogue row was either measured by us
# or written by `model-catalog`, and a listing must not overwrite a measurement.
FILLABLE = ("context", "tools_claimed", "tier", "usage_based_only", "price_claimed",
            "availability_recent", "quality", "quality_inherited_from", "context_inherited_from")


def merge_into_basket(basket, rows):
    """Fill the blanks in an existing basket from a fresh listing. Returns (filled, added, kept).

    Three rules, in order of how much they matter:
      * a value we measured is never replaced - `tools_ok`, latency and bench results outrank any claim;
      * a model already in the basket keeps its row and gains only the fields that were empty;
      * a model the listing does not mention stays. Providers omit models from their own catalogues
        temporarily, and dropping ours on that basis would lose a working route.
    """
    try:
        catalogue = json.load(io.open(CATALOGUE, encoding="utf-8"))
    except Exception as error:                                    # noqa: BLE001
        return 0, 0, 0, "the catalogue could not be read: %s" % str(error)[:60]

    existing = (catalogue.get("models") or {}).get(basket) or []
    by_key = {}
    for item in existing:
        if isinstance(item, dict) and item.get("id"):
            by_key[canonical(item["id"])] = item

    filled, added = 0, 0
    for row in rows:
        key = canonical(row.get("id"))
        target = by_key.get(key)
        if target is None:
            existing.append(row)
            by_key[key] = row
            added += 1
            continue
        for field in FILLABLE:
            if row.get(field) in (None, "", [], {}):
                continue
            if target.get(field) in (None, "", [], {}):
                target[field] = row[field]
                filled += 1

    catalogue.setdefault("models", {})[basket] = existing
    catalogue.setdefault("enriched", {})[basket] = {
        "at": int(time.time()), "filled": filled, "added": added, "listed": len(rows),
        "note": "claims from the provider's own listing, filling blanks only; measurements untouched",
    }
    io.open(CATALOGUE + ".bak-merge", "w", encoding="utf-8").write(
        io.open(CATALOGUE, encoding="utf-8").read())
    io.open(CATALOGUE, "w", encoding="utf-8", newline="\\n").write(
        json.dumps(catalogue, ensure_ascii=False, indent=1))
    return filled, added, len(existing), ""

''')
if "def merge_into_basket(" not in text:
    text = text.replace(lf("\ndef discover("), HELPER + lf("\ndef discover("), 1)

OLD = lf('''def discover(item, classes, write, write_all=False):''')
NEW = lf('''def discover(item, classes, write, write_all=False, merge=False):''')
if "merge=False" not in text:
    assert OLD in text, "the discover signature is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = lf('''    if not write:
        return rows, None

    basket = item.get("allowance") or item["id"]''')
NEW = lf('''    if not write and not merge:
        return rows, None

    basket = item.get("allowance") or item["id"]

    if merge:
        filled, added, total, error = merge_into_basket(basket, rows)
        if error:
            return None, error
        say("      merged into `%s`: %d blank field(s) filled, %d model(s) added, %d in the basket"
            % (basket, filled, added, total))
        return rows, None''')
if "merged into `%s`" not in text:
    assert OLD in text, "the write branch is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = lf('''    parser.add_argument("--include-paid", dest="every", action="store_true",''')
NEW = lf('''    parser.add_argument("--merge", action="store_true",
                        help="fill the blanks in the existing basket instead of replacing it")
    parser.add_argument("--include-paid", dest="every", action="store_true",''')
if '"--merge"' not in text:
    assert OLD in text, "the argument list is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = lf('''        rows, error = discover(item, classes, args.write, args.every)''')
NEW = lf('''        rows, error = discover(item, classes, args.write, args.every, args.merge)''')
if "args.every, args.merge" not in text:
    assert OLD in text, "the discover call is not as expected"
    text = text.replace(OLD, NEW, 1)

ast.parse(text)
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  discovery can enrich an existing basket without overwriting a measurement")
