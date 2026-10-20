"""A gateway file that is meant for the core says what it says in English: a log line, an output, a unit description, a comment.
A rig that wants Ukrainian on its panel has its own i18n for it. Data files (the registry's `uk` labels sit beside their `en`) are
not code and are left to their own rules."""
import io
import os
import re

import conftest

CYRILLIC = re.compile("[Ѐ-ӿ]")
DATA_SUFFIXES = (".json", ".yaml", ".yml", ".tsv", ".md")


def test_no_code_or_unit_bound_for_the_core_carries_cyrillic():
    bound = os.path.join(conftest.REPO_ROOT, "rig", "core-bound.txt")
    offenders = []
    with io.open(bound, encoding="utf-8") as handle:
        paths = [line.strip() for line in handle if line.strip() and not line.startswith("#")]
    for rel in paths:
        if rel.endswith(DATA_SUFFIXES):
            continue
        with io.open(os.path.join(conftest.REPO_ROOT, rel), encoding="utf-8", errors="replace") as source:
            for number, line in enumerate(source, 1):
                if CYRILLIC.search(line):
                    offenders.append("%s:%d" % (rel, number))
    assert not offenders, offenders[:20]
