"""The Now page's reason when the dispatcher finds no link on its lane that can take a room (code `lane_held`): which lane, which links,
until when, in Ukrainian (`rigcore.panel.holds.lane_line`), carried by `rigcore.panel.now.why_line`. Pure rules, no server."""
import calendar
import time

import conftest  # noqa: F401
from rigcore.panel import holds as ph
from rigcore.panel import now as pn

NOW = calendar.timegm(time.strptime("2026-10-04 17:30:00", "%Y-%m-%d %H:%M:%S"))
UNTIL = calendar.timegm(time.strptime("2026-10-05 00:00:00", "%Y-%m-%d %H:%M:%S"))


def test_the_line_names_the_lane_each_link_and_when_it_returns():
    line = ph.lane_line("plan", [{"model": "z-ai/glm-5.3", "kind": "held", "until": UNTIL},
                                 {"model": "gemini-3-flash", "kind": "spent", "until": UNTIL + 3600}])
    assert line.startswith("У lane plan жодна ланка не може прийняти кімнату зараз:")
    assert "z-ai/glm-5.3: утримується після відмови провайдера (429) до 10-05 00:00 UTC" in line
    assert "gemini-3-flash: вичерпано провайдером до 10-05 01:00 UTC" in line


def test_a_link_with_no_end_says_what_blocks_it_and_no_time():
    line = ph.lane_line("review", [{"model": "sub", "kind": "paid_off", "until": 0}, {"model": "sub2", "kind": "purse", "until": 0}])
    assert "sub: платну ланку не ввімкнено;" in line and "sub2: гаманець платних вичерпано." in line and "UTC" not in line


def test_more_than_four_links_are_counted_not_listed():
    links = [{"model": "m%d" % i, "kind": "held", "until": UNTIL} for i in range(7)]
    line = ph.lane_line("plan", links)
    assert "m3" in line and "m4" not in line and "(і ще 3)" in line


def test_no_links_written_means_no_line_so_the_page_shows_the_raw_sentence():
    assert ph.lane_line("plan", []) == "" and ph.lane_line("plan", None) == ""


def test_a_key_shaped_model_name_is_scrubbed():
    line = ph.lane_line("plan", [{"model": "sk-abcdefghijklmnop", "kind": "held", "until": UNTIL}])
    assert "sk-abcdefghijklmnop" not in line


def test_the_why_line_carries_the_lane_and_the_ukrainian_line():
    last = {"at": NOW - 60, "decision": "refused", "code": "lane_held", "lane": "plan", "why": "lane plan has no link ...",
            "links": [{"model": "glm", "kind": "held", "until": UNTIL}]}
    why = pn.why_line(last, None, NOW)
    assert why["code"] == "lane_held" and why["held"] is True and why["lane"] == "plan"
    assert why["line"] == ph.lane_line("plan", last["links"]) and "до 10-05 00:00 UTC" in why["line"]


def test_the_page_words_the_new_code_in_both_languages():
    page = open(conftest.os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "pages", "now.html"), encoding="utf-8").read()
    assert page.count("w_lane_held:") == 2 and page.count("d_lane_held:") == 2
    assert "line: w.line || w.detail" in page
