"""`rigcore.panel.modelident` - which catalogue rows are ONE model, for the `/providers` models table.

The same model is listed by several providers under different ids (`vendor/step-5-preview` at one, `step-5-preview:free` at another). The
planner already says which rating each row answers to: the catalogue stamps `matched_by` (how its id met a key of the quality index), and the
index says which keys are one model in several precisions (`modelplan.scoring.quantization_variants`: the same non-empty `family_key`, and
names that differ only by a tail of `QUANT_VARIANT_SUFFIXES`). This module reads the SAME facts, so a merged row is a row the planner rates
as one:

  matched_by    `<how>=<key>` (exact), `<how>~<key>+<tail>` (a key plus a size or precision tail), `<how>:<base>~<name>` (a family match:
                the name is the identity, the key is a sibling snapshot), `model-plan near key <key>`, `model-plan quantization-variants:
                base <key>` / `lowest of <key>, <key>`.
  quality-index the keys and their `family_key`, read once into `variant_stems`.

A row with no key falls back to its normalized id: no provider path, no `:tag`, no `-free`, no date, lower-case. Both ways land in one
space - the lower-case letters and digits of the name with a quantization tail off an index key - so an unrated row of one provider and a
rated row of another still meet. Pure functions over dicts, no I/O; nothing here is a model or provider name.
"""
import re

# A copy of `modelplan.settings.QUANT_VARIANT_SUFFIXES` (the panel host carries no gateway module); tests/test_panel_modelident.py holds it equal.
QUANT_VARIANT_SUFFIXES = ("nvfp4", "mxfp4", "fp4", "fp8", "fp16", "bf16", "int4", "int8", "w4a16", "w8a8", "awq", "gptq", "gguf", "mlx",
                          "q4km", "q4ks", "q5km", "q6k", "q80", "q8", "q4")
_VARIANT = re.compile(r"(?:%s)+$" % "|".join(sorted(QUANT_VARIANT_SUFFIXES, key=len, reverse=True)))
_DATE = re.compile(r"-(?:\d{8}|\d{4}-\d{2}-\d{2}|\d{2}-\d{4}|\d{4})$")      # a snapshot: -20260731, -2026-07-31, -07-2026, -0731
_FREE_TAIL = re.compile(r"-free$")
_MOVING = " (moving alias)"
_VARIANTS_BASE = "model-plan quantization-variants: base "
_VARIANTS_LOWEST = "model-plan quantization-variants: lowest of "
_NEAR = "model-plan near key "


def flat_name(text):
    """Lower-case letters and digits only: how the planner matches names (`scoring._flat_name`)."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def stem(name):
    """A flat name with a quantization tail off (`x`, `xfp8` and `xnvfp4` are all `x`)."""
    return _VARIANT.sub("", name) or name


def variant_stems(index):
    """`{flat key: stem}` for every key of the quality index that is one of two or more keys of ONE family differing only by a
    quantization tail (the planner's `quantization_variants` test, by data: the same non-empty `family_key`, the same stem)."""
    groups = {}
    for key, row in (index if isinstance(index, dict) else {}).items():
        family = row.get("family_key") if isinstance(row, dict) else None
        if family and flat_name(key):
            groups.setdefault((str(family), stem(flat_name(key))), set()).add(flat_name(key))
    return {name: base for (_family, base), names in groups.items() if len(names) > 1 for name in names}


def index_key(matched_by):
    """The index key a row's `matched_by` names, as `(key, kind)`: kind `key` (a key of the index), `variants` (one of several keys
    the planner took for one model in several precisions: `key` is the first), `family` (the match was to another snapshot of the line:
    `key` is the line's name) or `(None, None)` (nothing named)."""
    text = str(matched_by or "").strip()
    if text.endswith(_MOVING):
        text = text[:-len(_MOVING)]
    if text.startswith(_VARIANTS_BASE):
        return text[len(_VARIANTS_BASE):].strip(), "key"
    if text.startswith(_VARIANTS_LOWEST):
        return text[len(_VARIANTS_LOWEST):].split(",")[0].strip(), "variants"
    if text.startswith(_NEAR):
        return text[len(_NEAR):].strip(), "key"
    if "=" in text:
        return text.split("=", 1)[1].strip(), "key"
    if "~" in text:
        tail = text.split("~", 1)[1]
        return (tail.split("+", 1)[0], "key") if "+" in tail else (tail, "family")
    return None, None


def normalized(model_id, dates=True):
    """A model id as the line it names: no provider path, no `:tag` (`:free`), no `~`, no `-free`, no snapshot date (unless `dates` is
    False), lower-case."""
    name = str(model_id or "").lower().strip().lstrip("~").rsplit("/", 1)[-1].split(":", 1)[0]
    while True:
        shorter = _FREE_TAIL.sub("", name)
        if dates:
            shorter = _DATE.sub("", shorter)
        if shorter == name or not shorter:
            return name
        name = shorter


def identity(catalog_row, mid, variants):
    """`{k, keyed, key, kind, as}` for one row: `k` the merge key (flat), `keyed` whether the planner's own key gave it, `key` and `kind`
    that key (see `index_key`), `as` the catalogue's `matched_as` (exact or family). `catalog_row` is the row of the provider's catalogue
    list (may be None), `mid` its id, `variants` the `variant_stems` of the quality index."""
    row = catalog_row or {}
    key, kind = index_key(row.get("matched_by"))
    if key and flat_name(key):
        name = flat_name(key)
        ident = stem(name) if kind == "variants" else variants.get(name, name)
        return {"k": ident, "keyed": True, "key": key, "kind": kind, "as": row.get("matched_as")}
    return {"k": flat_name(normalized(mid)) or flat_name(mid) or str(mid), "keyed": False, "key": None, "kind": None, "as": row.get("matched_as")}


def display_name(ids, keyed):
    """The canonical name of a merged model: the most common normalized id of its rows (the date kept when the planner's key said which
    snapshot it is), the shortest among equals, then the first in the alphabet."""
    names = {}
    for mid in ids:
        name = normalized(mid, dates=not keyed)
        names[name] = names.get(name, 0) + 1
    return sorted(names, key=lambda n: (-names[n], len(n), n))[0] if names else ""
