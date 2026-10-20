"""Tier 3: the one disclosure marker, the tap that opens a card's details on a phone, folds that survive a redraw,
and the top bar's outside links coming from configuration only (owner, 2026-10-06).

Measured before the fix, on the live panel at 390 wide with touch: on /inbox `elementFromPoint` at the middle of a
card's «кімната каже» summary returned the card's own title <a> (its `::after` is stretched over the whole card on a
phone), and a tap navigated to /task instead of opening the details. And a fold opened by hand on `/` was closed again
by the next 15 s redraw (18 opened, 3 left 25 s later).
"""
import pytest

from test_inbox_page import _context, _open, _serve

# A details of the shape cards.js builds, put into a real card of the real page: the fixture's cards carry no
# «кімната каже» of their own, and what is tested is the stylesheet rule that lies over every card.
INJECT = """() => {
  const card = document.querySelector('.pcard');
  card.insertAdjacentHTML('beforeend', "<details class=says id=probe><summary>probe</summary><div class=why>probe body text</div></details>");
}"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["p390", "p360"])
def test_a_tap_opens_a_cards_details_and_the_marker_and_content_are_visible(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, size, scheme)
    _open(page, base_url)
    page.evaluate(INJECT)
    summary = page.locator("#probe > summary")
    page.evaluate("document.querySelector('#probe > summary').scrollIntoView({block: 'center'})")
    box = summary.bounding_box()
    assert box["height"] >= 44, "a summary is a 44 px tap target on a phone, got %s" % box["height"]
    marker = page.evaluate("""() => { const s = document.querySelector('#probe > summary'), m = getComputedStyle(s, '::before');
      return {content: m.content, width: parseFloat(m.width), cursor: getComputedStyle(s).cursor}; }""")
    assert marker["content"] not in ("none", "normal", '""') and marker["width"] > 0, marker
    assert marker["cursor"] == "pointer"
    on_top = page.evaluate("""() => { const b = document.querySelector('#probe > summary').getBoundingClientRect();
      const hit = document.elementFromPoint(b.x + 40, b.y + b.height / 2); return !!hit && hit.closest('summary') !== null; }""")
    assert on_top, "the card's stretched title link (or the bottom bar) lies over the summary"
    summary.tap()
    assert page.url.endswith("/inbox"), "the tap went to the card's link instead of opening the details"
    assert page.evaluate("document.getElementById('probe').open") is True
    body = page.locator("#probe .why")
    assert body.is_visible() and body.bounding_box()["height"] > 0
    context.close()


def test_a_redraw_does_not_close_what_was_opened(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "p390", "dark")
    _open(page, base_url)
    result = page.evaluate("""() => {
      document.body.insertAdjacentHTML('beforeend', "<div id=host data-id=card-1><details class=says><summary>ще 3</summary><div>a</div></details><details class=says><summary>other</summary><div>b</div></details></div>");
      document.querySelector('#host details').open = true;
      keepFolds(() => { document.getElementById('host').innerHTML = "<details class=says><summary>ще 4</summary><div>a</div></details><details class=says><summary>other</summary><div>b</div></details>"; });
      return [...document.querySelectorAll('#host details')].map(d => d.open);
    }""")
    assert result == [True, False], "the opened fold stays open (its count changed), the other stays shut: %s" % result
    context.close()


def test_the_outside_links_exist_only_when_configured(browser, review_server_live, monkeypatch):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    for name in ("CANVAS_UI_URL", "CODE_URL", "GATEWAY_UI_URL"):
        monkeypatch.delenv(name, raising=False)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    assert page.locator("#topbar a[target=_blank]").count() == 0, "nothing configured, nothing linked"
    html = page.content()
    assert "canvas.local" not in html and "code.local" not in html
    context.close()
    monkeypatch.setenv("CANVAS_UI_URL", "http://canvas.example/ui/")
    monkeypatch.setenv("CODE_URL", "http://code.example")
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    hrefs = page.eval_on_selector_all("#topbar a[target=_blank]", "els => els.map(e => e.getAttribute('href'))")
    assert hrefs == ["http://canvas.example/ui/", "http://code.example"], hrefs
    context.close()
