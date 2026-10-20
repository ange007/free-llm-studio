"""The buttons of a card stay in one row. A disabled button says why in its `title` (and is `aria-disabled`); the reason is printed once under the
row, and only when EVERY action of the card is off for the same reason - never per button, stacked down the card (owner, 2026-10-15)."""
import json
import os
import re
import shutil
import subprocess

import pytest

import conftest

PANEL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "panel.js")
CARDS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "cards.js")


def _source():
    with open(PANEL, encoding="utf-8") as fh:
        text = fh.read()
    start = text.index("const offReason")
    end = text.index("\n\n", text.index("const actionsHtml"))
    return text[start:end]


def _render(actions):
    """The HTML `actionsHtml` makes of `actions`, run by node with the page's own helpers stubbed (`t` says the key, `esc` escapes quotes)."""
    script = ("const BTN_CLASS = {go: 'ok', pri: 'ok', warn: 'warn'};\n"
              "const esc = s => String(s).replace(/&/g, '&amp;').replace(/'/g, '&#39;').replace(/</g, '&lt;');\n"
              "const foreign = s => esc(s);\n"
              "const t = k => ({off_no_room: 'no room', off_held: 'held'}[k] || k);\n"
              + _source() + "\nconsole.log(JSON.stringify(actionsHtml(%s, x => x.key)));\n" % json.dumps(actions))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _action(key, off="", why="", style=""):
    return {"key": key, "style": style, "on": not off, "off": off or None, "why": why}


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed here")


@needs_node
def test_all_actions_off_for_one_reason_say_it_once_under_the_row_and_each_button_has_a_title():
    html = _render([_action("merge", "no_room"), _action("park", "no_room"), _action("reviewer", "no_room")])
    assert html.count("<small class=woff>") == 1 and html.rstrip().endswith("</small>")
    assert html.count("<button") == 3 and html.count("disabled aria-disabled=true title='no room'") == 3
    assert html.index("<small") > html.rindex("</button>"), "the line is after the last button"


@needs_node
def test_actions_off_for_different_reasons_or_a_mix_print_no_line_only_titles():
    mixed = _render([_action("merge", "no_room"), _action("park", "held", why="a park")])
    assert "<small" not in mixed and "title='held: a park'" in mixed and "title='no room'" in mixed
    some_on = _render([_action("merge"), _action("park", "no_room")])
    assert "<small" not in some_on and some_on.count(" disabled aria-disabled") == 1
    assert "aria-disabled" not in _render([_action("merge")])


@needs_node
def test_the_reason_why_is_part_of_the_shared_line_and_a_later_action_is_not_drawn():
    html = _render([_action("merge", "held", why="r&d"), _action("park", "held", why="r&d"), _action("clarify", "later")])
    assert html.count("<button") == 2 and "clarify" not in html
    assert html.count("<small class=woff>") == 1 and "held: r&amp;d" in html


def test_no_reason_is_printed_beside_its_own_button_in_the_source():
    text = _source()
    assert "</button>\" + (action.on" not in text, "the per-button reason line is gone"
    with open(CARDS, encoding="utf-8") as fh:
        cards = fh.read()
    assert "actionsHtml(" in cards and "actionBtn(x, t(\"a_\" + x.key))).join" not in cards
    assert re.search(r"\.pcard \.woff\{flex-basis:100%", open(os.path.join(os.path.dirname(PANEL), "panel.css"), encoding="utf-8").read())
