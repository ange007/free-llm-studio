"""`model-deny-recheck.service` runs `model-daily-cap --recheck`, which lifts a structural deny once it has earned it (three
separate days of answers) and puts it back if it relapses. Its description once said it lifted nothing, which was true until
2026-09-21; an operator reading `systemctl status` must not be told the opposite of what runs."""
import os
import re

import conftest

UNIT = os.path.join(conftest.REPO_ROOT, "core", "systemd", "model-deny-recheck.service")


def test_the_description_says_it_lifts_what_has_earned_it():
    with open(UNIT, encoding="utf-8") as handle:
        text = handle.read()
    description = re.search(r"^Description=(.*)$", text, re.M).group(1)
    assert "lifts one once it has earned it" in description and "puts it back if it relapses" in description, description
    assert "nothing" not in description.lower()
    assert "--recheck" in text, "and it is the --recheck pass that does the lifting"
