"""`rigcore.review.patchguard` - the check on the commit the rig made of a reviewer's patch, before that commit is kept.

a44acf35 (efi-a11y-combobox-label-and-focus-s4), commit 020ac136: a reviewer's find/replace applied "cleanly" (`git apply --check` only says the text
fits) and left the template with a second `:aria-hidden` on one tag and `v-show="open || true"`. The rig then held a head that no room commit would have
passed. So `patchapply.apply_round` asks `refusal` of the commit it made - the same per-file `validate_code` that every room commit gets
(`gate.validate`), plus a duplicate-attribute scan of the touched template files - and, when it names something the head before did not have, takes the
commit back (the branch stays at the reviewed head), logs it, and leaves the findings to the author. What cannot be measured (no answer from the
checker) keeps the patch: the gate measures every head anyway.
"""
import re
from collections import Counter

from rigcore import common as _common
import rigcore.gate.validate as _validate
from rigcore import records as _records
from rigcore import serverkit as _serverkit

TEMPLATE_EXT = (".vue", ".html", ".htm")
# one opening tag with its attributes (a quoted value may hold `>`; the tag may span lines), then each attribute name in it
_TAG = re.compile(r"""<([A-Za-z][\w.:-]*)((?:\s+[^\s>"'=/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'>]+))?)*)\s*/?>""")
_ATTR = re.compile(r"""\s+([^\s>"'=/]+)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'>]+))?""")
_MERGED = {"class", "style"}                                      # a static and a bound one are merged by the template compiler, not a duplicate


def _bare(name):
    return name[len("v-bind:"):] if name.startswith("v-bind:") else name[1:] if name.startswith(":") else name


def duplicate_attributes(text):
    """["<tag> name" ...] for every attribute that one opening tag in `text` carries twice (a bound `:x` and a static `x` count as the same one, except
    `class` and `style`). Pure."""
    found = []
    for tag in _TAG.finditer(str(text or "")):
        names = [_bare(m.group(1)) for m in _ATTR.finditer(tag.group(2))]
        found += ["<%s> %s" % (tag.group(1), n) for n, c in Counter(names).items() if c > 1 and n not in _MERGED]
    return found


def new_duplicates(before, after):
    """["path: <tag> name" ...] the duplicates the `after` texts have more of than the `before` ones ({path: text or None}); only the template files. Pure."""
    out = []
    for path, text in sorted((after or {}).items()):
        if text is None or not path.lower().endswith(TEMPLATE_EXT):
            continue
        had = Counter(duplicate_attributes((before or {}).get(path)))
        out += ["%s: %s" % (path, d) for d, c in (Counter(duplicate_attributes(text)) - had).items() for _ in range(c)]
    return out


def red_lines(project, key, paths):
    """The `FAIL` lines of `validate_code` on `paths` in the room's tree (`key`) that the project's base does not have too (`gate.validate`'s own rule);
    [] when the checker said nothing usable - a head not measured is never called red here."""
    checked = _serverkit.sk_call("validate_code", {"project": _records.project_leaf(project), "paths": list(paths)[:_validate.VALIDATE_CAP], "ref": key}, timeout=400)
    if not isinstance(checked, dict) or checked.get("exit_code") is None:
        return []
    fails = _validate._validate_fail_lines(checked.get("output"))
    return _validate._validate_new_errors_only(project, fails, key)[0] if fails else []


def patch_refusal(project, key, before, after, paths):
    """Why the commit made of the patch must not stay ("" when it may): a duplicate attribute the head before had not, or a `validate_code` FAIL on the
    touched `paths` that the base does not have. `before` and `after` are the touched files' texts at the reviewed head and at the commit."""
    dups = new_duplicates(before, after)
    if dups:
        return "duplicate attribute: " + "; ".join(dups[:3])
    try:
        red = red_lines(project, key, paths)
    except Exception as e:                                        # noqa: BLE001 - not measured is not red
        _common.log("review:", "the patch's check did not answer: %s" % str(e)[:80])
        return ""
    return "validate: " + " | ".join(ln[:140] for ln in red[:2]) if red else ""
