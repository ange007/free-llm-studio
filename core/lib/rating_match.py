"""One answer to "which published rating belongs to this deployment id", shared by every tool that asks.

Two hundred rated models were lost to name matching. Of 675 unrated chat deployments
in the live catalogue on 2026-09-23, 210 were in BenchLM and lost their rating only to the name: the
catalogue's `enrich()` and `provider-discover`'s `canonical()` were two slightly different exact matchers,
and eleven discovered services (zenmux, deepinfra, novita, huggingface, cline_pass ...) got nothing but an
exact copy of `overall` from another basket. Typical misses were `deepseek-v4-flash` against BenchLM's
`deepseek-v4-flash-0731`, `~deepseek/deepseek-v4-flash-latest`, `deepseek-v4-flash:0731` (an Ollama tag),
`deepseek-ai/DeepSeek-V4-Pro-0813` and dated ids such as `qwen3.8-max-0902` or `command-a-03-2025`.

`quality-index-build` writes the index and, next to it, `/etc/litellm/ratings/aliases.json`: every name each
index key is known by, and OpenRouter's public `/api/v1/models` rows (`id`, `canonical_slug`,
`hugging_face_id`, `name`). That listing is the mapping spine: `hugging_face_id` is the string NIM, DeepInfra,
Hugging Face and Novita use as their model id, and `canonical_slug` carries the snapshot a bare name hides.

A match is one of two kinds, and the kind travels with the rating:

  exact   the same model: equal names after canonicalisation, or a key followed only by a parameter
          count (`nemotron-3-ultra` + `550b-a55b`) or a precision tag (`-bf16`)
  family  the same line, a different snapshot: `deepseek-v4-flash` (April) takes `deepseek-v4-flash-0731`.
          The values are multiplied by FAMILY_WEIGHT (0.85, the same discount `model-plan` gives an
          imputed score), because those are different releases.

Hard stops, never crossed: a size or variant qualifier (`lite`, `mini`, `nano`, `flash`, `8b` ...) that one
side has and the other does not. `gemini-3.5-flash-lite` does not inherit `gemini-3.5-flash`.

Our own measurement is not decided here. This module only says which published number a deployment answers
to; `model-plan` ranks, and a deny or a failed bench there is final whatever this returns.
"""
import json
import os
import re
import sys

for _base in (os.path.dirname(os.path.abspath(__file__)), "/usr/local/lib/free-llm", "/etc/litellm"):
    if os.path.isfile(os.path.join(_base, "gateway_store.py")):
        if _base not in sys.path:
            sys.path.insert(0, _base)
        break
import gateway_store                                               # noqa: E402  (the one door to every JSON store)

ALIASES = "/etc/litellm/ratings/aliases.json"
FAMILY_WEIGHT = 0.85

# Entry fields that describe the row rather than a category score: kept out of a catalogue row's
# `categories`, which `model-plan` reads by category name.
META = ("overall", "source", "updated", "evidence", "released", "family_key", "as_of", "stale",
        "sources", "names", "arena", "overall_raw", "aa")
# the category scores `model-plan` ranks a tier by (`rating_category`)
SCORED = ("coding", "reasoning", "agentic", "knowledge", "math", "instructionFollowing")

WEAKER = ("lite", "mini", "nano", "small", "tiny", "micro", "flash", "air", "haiku", "turbo", "fast",
          "distill", "vision", "omni", "coder", "code", "base", "guard")
# A tail that names the same weights in another precision or packaging
QUANT = re.compile(r"^(-(bf16|fp16|fp8|fp4|nvfp4|int4|int8|awq|gptq|gguf|mlx|q4|q8|w4a16|w8a8|hf|instruct|"
                   r"it|chat|latest|free|cloud|batch|thinking-off))+$")
# A trailing snapshot or date: stripped only for a family match, never for an exact one
SNAPSHOT = re.compile(r"(-(\d{8}|\d{6}|\d{4}|\d{2}-\d{4}|\d{4}-\d{2}-\d{2}|\d{2}-\d{2}|preview|exp|"
                      r"experimental|latest|beta|alpha|rc\d*))+$")
SIZE_TAIL = re.compile(r"^-?(\d+(\.\d+)?)([bt])(-?a\d+(\.\d+)?b)?$")
SIZE_TOKEN = re.compile(r"(^|-)(e?\d+(\.\d+)?[bmt])(-|$)")


def canon(model_id):
    """The comparable form of an id: lower-case, no provider path, no `~`, no serving-only suffix.

    Keeps what tells models apart: the version, the parameter count and the variant. An Ollama tag is
    turned into the suffix it stands for (`:0731` is a snapshot, `:675b` a size); `:free`, `:latest`,
    `:cloud` and `:batch` are how it is served, not what it is.
    """
    s = str(model_id or "").strip().lower()
    s = s.split("/")[-1].lstrip("~")
    tag = ""
    if ":" in s:
        s, tag = s.split(":", 1)
        if tag in ("free", "latest", "cloud", "batch", "beta", "extended", "thinking", "online", "floor",
                   "nitro", "exacto"):
            tag = ""
    # `Command A+` is not `command-a`: a `+` flattened away made the March 2025 model take the score of its
    # successor (measured 2026-09-23), so it is spelled out before anything is stripped
    s = s.replace("+", "-plus").replace("_", "-").replace(" ", "-")
    if tag:
        s = "%s-%s" % (s, re.sub(r"[^a-z0-9.]+", "-", tag))
    s = re.sub(r"(-instruct|-it|-chat|-latest|-hf)+$", "", s)
    return s.strip("-")


def flat(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def unsnap(name):
    """The name without its trailing snapshot or date, or None when it carries none."""
    stripped = SNAPSHOT.sub("", name)
    return stripped if stripped and stripped != name else None


def to_mmdd(name):
    """OpenRouter's permaslug dates a snapshot `-20260731`; BenchLM and the vendors write `-0731`."""
    m = re.search(r"-(20\d{2})(\d{2})(\d{2})$", name)
    return name[:m.start()] + "-" + m.group(2) + m.group(3) if m else None


def qualifiers(name):
    """The size and variant words in a canonical name, the ones a match must not add or drop."""
    toks = set(re.split(r"[-.]", name))
    out = {t for t in toks if t in WEAKER}
    out |= {m.group(2) for m in SIZE_TOKEN.finditer(name)}
    return out


class Matcher:
    """Built once per run from the index and the alias file; `match(id)` per deployment."""

    def __init__(self, index, aliases=None):
        if aliases is None:
            aliases = load_aliases()
        self.index = {k: v for k, v in (index or {}).items() if isinstance(v, (dict, int, float))}
        self.flat = {}
        for key, entry in self.index.items():
            self.flat.setdefault(flat(key), key)
        # every dashed name a key is known by: flattened keys cannot be un-snapshotted, names can
        self.family = {}
        self.names = {}
        self.dashed = {}
        for key, names in ((aliases or {}).get("names") or {}).items():
            if key not in self.index:
                continue
            for name in names or []:
                c = canon(name)
                self.names.setdefault(flat(c), key)
                self.dashed.setdefault(flat(c), c)
                base = unsnap(c) or c
                self.family.setdefault(flat(base), []).append((key, c))
        # OpenRouter: id and hugging_face_id both lead to the row, the row to its other names
        self.openrouter = {}
        for row in (aliases or {}).get("openrouter") or []:
            for field in ("id", "hugging_face_id"):
                value = row.get(field)
                if not value:
                    continue
                self.openrouter.setdefault(str(value).lower().lstrip("~").split(":")[0], row)
                self.openrouter.setdefault(flat(canon(value)), row)

    # -- candidates --------------------------------------------------------------------------
    def candidates(self, model_id):
        """[(canonical name, how it was reached)] in the order they are tried."""
        first = canon(model_id)
        out = [(first, "id")]
        raw = str(model_id or "").lower().lstrip("~").split(":")[0]
        row = self.openrouter.get(raw) or self.openrouter.get(flat(first))
        if row:
            row_id = canon(row.get("id"))
            for field in ("id", "canonical_slug", "hugging_face_id"):
                if row.get(field):
                    c = canon(row[field])
                    # the permaslug is trusted for the snapshot it adds and nothing else: `z-ai/glm-4.6v`
                    # has a permaslug without the `v`, and taking it matched a vision model to glm-4.6
                    if field == "canonical_slug" and flat(unsnap(c) or c) != flat(row_id):
                        continue
                    out.append((c, "openrouter:" + field))
                    mmdd = to_mmdd(c)
                    if mmdd:
                        out.append((mmdd, "openrouter:" + field))
            name = str(row.get("name") or "")
            if ":" in name:
                name = name.split(":", 1)[1]
            if name.strip():
                # «Command R+ (08-2024)»: the parenthesis is the snapshot, kept so it can only match as one
                out.append((canon(re.sub(r"\s*\(([^)]*)\)", r" \1", name.strip())), "openrouter:name"))
        seen, uniq = set(), []
        for c, how in out:
            if c and c not in seen:
                seen.add(c)
                uniq.append((c, how))
        return uniq

    # -- the match ---------------------------------------------------------------------------
    def _lookup(self, c):
        f = flat(c)
        return self.names.get(f) or self.flat.get(f)

    def match(self, model_id):
        """(index key, entry, kind, by) or None. `kind` is "exact" or "family".

        A moving alias (`~vendor/...`, `-latest`) names whatever the vendor points it at this week, so it
        is at best the family. Without a version number it is not even that: `gemini-pro-latest` met the
        2023 Gemini Pro on LMArena and `claude-fable-latest` a key that says nothing about which Fable.
        """
        hit = self._match(model_id)
        raw = str(model_id or "").lower()
        if hit and (raw.split("/")[-1].startswith("~") or raw.startswith("~") or "latest" in raw):
            if not re.search(r"\d", canon(model_id)):
                return None
            if hit[2] == "exact":
                hit = (hit[0], hit[1], "family", hit[3] + " (moving alias)")
        return hit

    def _match(self, model_id):
        cands = self.candidates(model_id)
        # 1. exact: the same name, through the id or through OpenRouter
        for c, how in cands:
            key = self._lookup(c)
            if key:
                return key, self.index[key], "exact", "%s=%s" % (how, key)
        # 2. exact: a key followed only by a parameter count or a precision tag. The count is a flagship's
        # (>= 100b), because «qwen3» + «8b» is a small sibling and not the model the key rates.
        for c, how in cands:
            f = flat(c)
            best = None
            for name_flat, key in list(self.names.items()) + list(self.flat.items()):
                if len(name_flat) < 6 or not f.startswith(name_flat) or f == name_flat:
                    continue
                if best and len(name_flat) <= len(best[0]):
                    continue
                best = (name_flat, key)
            if not best:
                continue
            tail = self._tail(c, best[0])
            if tail is None:
                continue
            if QUANT.match("-" + tail.strip("-")):
                return best[1], self.index[best[1]], "exact", "%s~%s+%s" % (how, best[1], tail)
            size = SIZE_TAIL.match(tail)
            if size and float(size.group(1)) >= 100 and not SIZE_TOKEN.search(self.dashed.get(best[0], "")):
                return best[1], self.index[best[1]], "exact", "%s~%s+%s" % (how, best[1], tail)
        # 3. family: strip a trailing snapshot from either side, never cross a qualifier
        for c, how in cands:
            base = unsnap(c) or c
            options = self.family.get(flat(base)) or []
            options = [(k, n) for k, n in options if qualifiers(unsnap(n) or n) == qualifiers(base)]
            if not options:
                continue
            key, name = self._pick(options)
            return key, self.index[key], "family", "%s:%s~%s" % (how, base, name)
        return None

    @staticmethod
    def _tail(c, name_flat):
        """The dashed remainder of `c` after the part that flattens to `name_flat`, or None."""
        acc = ""
        for i, ch in enumerate(c):
            if ch.isalnum():
                acc += ch
            if acc == name_flat:
                return c[i + 1:]
        return None

    def _pick(self, options):
        """Among snapshots of one line: the best-evidenced, then the newest release."""
        def rank(option):
            entry = self.index.get(option[0])
            entry = entry if isinstance(entry, dict) else {}
            return (entry.get("evidence") == "supported", str(entry.get("released") or ""),
                    entry.get("overall") or 0)
        return max(options, key=rank)


def load_aliases(path=ALIASES):
    data = gateway_store.read_json(path, {})
    return data if isinstance(data, dict) else {}


def rate(item, matcher):
    """Write a match onto a catalogue row: quality, categories, and how it was matched.

    Returns the kind ("exact"/"family") or None. A family match is discounted here, on the row, so every
    reader of the catalogue sees the same number; the published figure stays in `quality_published`.
    """
    hit = matcher.match(item.get("id"))
    if not hit:
        return None
    key, entry, kind, by = hit
    weight = FAMILY_WEIGHT if kind == "family" else 1.0
    if isinstance(entry, dict):
        overall = entry.get("overall")
        cats = {}
        for k, v in entry.items():
            if k in META:
                continue
            cats[k] = round(v * weight, 1) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
    else:
        overall, cats = entry, {}
    # a row with no score at all (an EvalPlus-only row carries a raw pass rate and nothing the planner
    # ranks by) is not a rating; writing it would mark the deployment matched with nothing to show
    if not isinstance(overall, (int, float)) and not any(
            isinstance(cats.get(c), (int, float)) for c in SCORED):
        return None
    item["quality"] = round(float(overall) * weight, 1) if isinstance(overall, (int, float)) else None
    item["categories"] = cats
    item["matched_as"] = kind
    item["matched_by"] = by
    if isinstance(entry, dict) and entry.get("source"):
        item["rating_source"] = entry["source"]
    if weight != 1.0:
        item["rating_weight"] = weight
        item["quality_published"] = overall
    return kind


if __name__ == "__main__":                                        # a look from the shell: rating_match.py <id>...
    idx = gateway_store.read_json(os.environ.get("QUALITY") or "quality-index", {})
    m = Matcher(idx)
    for mid in sys.argv[1:]:
        hit = m.match(mid)
        print("%-50s %s" % (mid, "-" if not hit else "%s %s (%s)" % (hit[2], hit[0], hit[3])))
