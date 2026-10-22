"""The panel reads one token set (2026-10-22, docs/research/2026-10-22-panel-design-review.md, task
rig-panel-2026-10-22-one-layout-and-token-system-for-every-page): plain text checks of the CSS and the pages, no browser.

A new page or rule that goes back to its own layout fails here, by name:
  * a page sets `main`'s max-width or padding (a page sets only `--w`; panel.css has the one `main` rule);
  * a `font-size` that is not one of the six steps `--fs-xs..--fs-2xl`;
  * a margin / padding / gap in px that is not on the spacing scale `--s-1..--s-7` (0, a 1-2px hairline and a safe-area calc stay);
  * an inline `style=` that carries a colour (a hex, rgb(), or a colour that is not a token);
  * a `var(--s-*|--fs-*|--r-*|--w-*)` that names a token panel.css does not define;
  * a token pair that drops under WCAG (text 4.5:1, a control border 3:1) in either theme.
The pages that do not link panel.css (handover, rooms: the plain pages of the https hand-over) are outside it on purpose.
"""
import os
import re

import pytest

PANEL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "devtools-stacks", "review-panel")
CSS_FILES = ["panel.css", "dash.css", "review.css"]
JS_FILES = ["panel.js", "cards.js", "taskctl.js", "review.js"]

# What may stay a literal, and why. Everything else is a token.
ALLOWED_SPACING_PX = {
    "0": "no space",
    "1": "a hairline (1px) next to a 1px border",
    "2": "a 2px optical nudge (a focus offset, a badge's own inset, the gap between a border and its text)",
}
ALLOWED_SPACING_CALC = ("env(safe-area-inset",)   # the notch is the device's number, not ours
ALLOWED_FONT_SIZE = {}                              # nothing: the scale is the whole list

SCALE = {"--fs-xs": 12, "--fs-sm": 13, "--fs-md": 15, "--fs-lg": 17, "--fs-xl": 20, "--fs-2xl": 24}
SPACING = {"--s-1": 4, "--s-2": 8, "--s-3": 12, "--s-4": 16, "--s-5": 24, "--s-6": 32, "--s-7": 48}


def _read(*parts):
    with open(os.path.join(PANEL_DIR, *parts), encoding="utf-8") as fh:
        return fh.read()


def _pages():
    """The pages that read panel.css (a page that does not link it has its own plain look)."""
    out = {}
    for name in sorted(os.listdir(os.path.join(PANEL_DIR, "pages"))):
        text = _read("pages", name)
        if "/static/panel.css" in text:
            out[name] = text
    return out


def _strip_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _style_blocks(html):
    return "\n".join(_strip_comments(m) for m in re.findall(r"<style[^>]*>(.*?)</style>", html, flags=re.S))


def _inline_styles(text):
    """The value of every `style=` attribute, in a page and in the HTML that a script writes (up to its closing quote)."""
    return re.findall(r"""style=\\?["']([^"'<>]*)""", text)


def _declarations(css):
    """(property, value) of every declaration of a stylesheet text. A selector's pseudo-class reads as a property of a
    name the checks below never ask for, so it costs nothing."""
    return [(m.group(1).strip().lower(), m.group(2).strip()) for m in re.finditer(r"([-a-zA-Z]+)\s*:\s*([^;{}]+)", css)]


# ---------------------------------------------------------------- the checks (each takes text, returns the offences)

def main_offences(style_text):
    """A page's own `main` rule that sets a width or a padding."""
    out = []
    for m in re.finditer(r"(?:^|[}\s,>+~])(main(?:[.#:\[][^{,]*)?)\s*\{([^}]*)\}", style_text):
        for prop, value in _declarations(m.group(2)):
            if prop == "max-width" or prop == "width" or prop.startswith("padding"):
                out.append("%s{%s:%s}" % (m.group(1), prop, value))
    return out


def font_offences(css):
    out = []
    for prop, value in _declarations(css):
        if prop == "font-size":
            ok = (re.fullmatch(r"var\(--fs-(xs|sm|md|lg|xl|2xl)\)", value) or value in ("inherit", "initial", "unset")
                  or re.fullmatch(r"[\d.]+(em|rem|%)", value) or value in ALLOWED_FONT_SIZE)
            if not ok:
                out.append("font-size:" + value)
        elif prop == "font" and not value.startswith(("inherit", "var(")):
            size = re.search(r"(?:^|\s)((?:[\d.]+(?:px|em|rem|%))|var\(--fs-\w+\))(?=/|\s|$)", value)
            if size and re.fullmatch(r"[\d.]+px", size.group(1)):
                out.append("font:" + value)
    return out


def spacing_offences(css):
    out = []
    for prop, value in _declarations(css):
        if not re.fullmatch(r"(margin|padding)(-(top|right|bottom|left|inline|block)(-(start|end))?)?|gap|row-gap|column-gap", prop):
            continue
        rest = value
        if "calc(" in rest and any(allowed in rest for allowed in ALLOWED_SPACING_CALC):
            rest = re.sub(r"env\([^)]*\)", "", rest)
        for px in re.findall(r"(?<![\w.-])(-?[\d.]+)px", rest):
            if px not in ALLOWED_SPACING_PX:
                out.append("%s:%s" % (prop, value))
                break
    return out


def inline_colour_offences(text):
    out = []
    for style in _inline_styles(text):
        for prop, value in _declarations(style):
            colourish = prop in ("color", "background", "background-color", "border-color", "fill", "stroke", "outline-color") \
                or re.search(r"(#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\()", value)
            if colourish and not re.fullmatch(r"var\(--[\w-]+\)", value.strip()) and value not in ("transparent", "inherit", "currentColor"):
                out.append("style=%s" % style)
    return out


def token_defs(panel_css):
    return set(re.findall(r"(--[\w-]+)\s*:", panel_css))


def undefined_tokens(text, defined):
    return sorted({name for name in re.findall(r"var\((--(?:s|fs|r|w|lh)-[\w-]*|--(?:gutter|measure|ctl-h|border-ctl|accent-solid|on-accent|scrim|shadow-\d|shadow-up|code))", text)
                   if name not in defined})


# ---------------------------------------------------------------- the real files

@pytest.mark.parametrize("page", sorted(_pages()))
def test_no_page_sets_mains_width_or_padding(page):
    assert main_offences(_style_blocks(_pages()[page])) == [], "a page sets only `--w`; panel.css has the one `main` rule"


def test_panel_css_has_the_one_main_rule():
    css = _strip_comments(_read("panel.css"))
    rules = re.findall(r"(?:^|\})\s*main\s*\{([^}]*)\}", css)
    assert len(rules) == 1, rules
    body = rules[0].replace(" ", "")
    assert "max-width:var(--w,var(--w-page))" in body and "margin-inline:auto" in body and "padding:var(--s-4)var(--gutter)var(--s-7)" in body


def test_a_page_picks_one_of_the_three_containers():
    for page, text in _pages().items():
        for value in re.findall(r"--w\s*:\s*([^;}]+)", _style_blocks(text)):
            assert value.strip() in ("var(--w-narrow)", "var(--w-page)", "var(--w-wide)", "24rem"), (page, value)
    for css in CSS_FILES[1:]:
        for value in re.findall(r"--w\s*:\s*([^;}]+)", _strip_comments(_read(css))):
            assert value.strip() in ("var(--w-narrow)", "var(--w-page)", "var(--w-wide)"), (css, value)


@pytest.mark.parametrize("source", CSS_FILES + ["page:" + name for name in sorted(_pages())])
def test_every_font_size_is_a_step_of_the_scale(source):
    css = _strip_comments(_read(source)) if not source.startswith("page:") else _style_blocks(_pages()[source[5:]])
    css += "\n" + "\n".join("x{%s}" % style for style in _inline_styles(_read(*(["pages", source[5:]] if source.startswith("page:") else [source]))))
    assert font_offences(css) == [], "a font size is one of --fs-xs/sm/md/lg/xl/2xl (12 13 15 17 20 24 px)"


@pytest.mark.parametrize("source", CSS_FILES + ["page:" + name for name in sorted(_pages())])
def test_every_margin_padding_and_gap_is_on_the_spacing_scale(source):
    css = _strip_comments(_read(source)) if not source.startswith("page:") else _style_blocks(_pages()[source[5:]])
    css += "\n" + "\n".join("x{%s}" % style for style in _inline_styles(_read(*(["pages", source[5:]] if source.startswith("page:") else [source]))))
    assert spacing_offences(css) == [], "a space is 0, a 1-2px hairline or var(--s-1..--s-7)"


@pytest.mark.parametrize("source", ["page:" + name for name in sorted(_pages())] + ["js:" + name for name in JS_FILES])
def test_no_inline_style_carries_a_colour(source):
    text = _pages()[source[5:]] if source.startswith("page:") else _read(source[3:])
    assert inline_colour_offences(text) == [], "a colour is a class that reads a token, never an inline style"


def test_every_token_a_stylesheet_or_page_reads_is_defined():
    defined = token_defs(_read("panel.css"))
    texts = {name: _read(name) for name in CSS_FILES}
    texts.update({"pages/" + name: text for name, text in _pages().items()})
    texts.update({name: _read(name) for name in ("panel.js", "cards.js", "taskctl.js")})
    for name, text in texts.items():
        assert undefined_tokens(text, defined) == [], name


def test_the_scales_are_what_the_review_and_the_checks_say():
    css = _strip_comments(_read("panel.css"))
    root = css[css.index(":root{"):css.index("}", css.index(":root{"))]
    for name, px in list(SCALE.items()) + list(SPACING.items()):
        assert re.search(re.escape(name) + r"\s*:\s*%dpx" % px, root), name
    assert "--ctl-h:36px" in root.replace(" ", "")
    assert re.search(r"@media\s*\(pointer:coarse\),\s*\(max-width:720px\)\s*\{\s*:root\s*\{\s*--ctl-h:44px", css)


# ---------------------------------------------------------------- the contrast of the tokens, both themes

def _blocks(css, selector):
    out = {}
    for m in re.finditer(re.escape(selector) + r"\s*\{([^}]*)\}", css):
        out.update({k: v.strip() for k, v in re.findall(r"(--[\w-]+)\s*:\s*([^;]+)", m.group(1))})
    return out


def _lum(hex_colour):
    h = hex_colour.lstrip("#")
    chans = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in chans]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a, b):
    x, y = _lum(a), _lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def _themes():
    css = _strip_comments(_read("panel.css"))
    dark = _blocks(css, ":root")
    light = dict(dark)
    light.update(_blocks(css, 'html[data-theme="light"]'))
    return {"dark": dark, "light": light}


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_text_tokens_keep_4_5_to_1_on_every_surface(theme):
    t = _themes()[theme]
    for text in ("--ink", "--dim", "--accent"):
        for surface in ("--bg", "--panel", "--raise", "--sunk", "--sel"):
            ratio = _ratio(t[text], t[surface])
            assert ratio >= 4.5, "%s %s on %s %s is %.2f:1" % (theme, text, surface, t[surface], ratio)
    assert _ratio(t["--on-accent"], t["--accent-solid"]) >= 4.5, "white on the solid accent"


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_controls_border_keeps_3_to_1_against_what_it_sits_on(theme):
    t = _themes()[theme]
    for surface in ("--bg", "--panel", "--raise"):
        ratio = _ratio(t["--border-ctl"], t[surface])
        assert ratio >= 3.0, "%s --border-ctl on %s is %.2f:1 (WCAG 1.4.11)" % (theme, surface, ratio)


# ---------------------------------------------------------------- the checks catch what they say they catch

def test_the_checks_fail_on_the_old_patterns():
    assert main_offences("main.redo{max-width:980px}")
    assert main_offences("main{padding:14px 18px 48px}")
    assert not main_offences(":root{--w:var(--w-narrow)}\nmain.login{--w:24rem;margin-top:12vh}")
    assert font_offences(".a{font-size:14px}") and font_offences(".a{font:700 11px/1 system-ui}")
    assert not font_offences(".a{font-size:var(--fs-md)}.b{font:700 var(--fs-xs)/1 system-ui}.c{font-size:inherit}")
    assert spacing_offences(".a{margin:0 0 6px}") and spacing_offences(".a{gap:4px 9px}") and spacing_offences(".a{padding-left:-3px}")
    assert not spacing_offences(".a{margin:0 0 var(--s-2);padding:2px var(--s-3);gap:1px}")
    assert not spacing_offences(".a{padding-bottom:calc(var(--s-2) + env(safe-area-inset-bottom))}")
    assert inline_colour_offences("<span style='color:#c33'>") and inline_colour_offences("<b style=\"background:rgb(1 2 3)\">")
    assert inline_colour_offences("<i style='color:red'>")
    assert not inline_colour_offences("<div style='width:60%'><i style=\"--d:2\"><b style='color:var(--bad)'>")
    assert undefined_tokens("a{margin:var(--s-8)}", {"--s-1"}) == ["--s-8"]


# ---------------------------------------------------------------- the inside of a card (2026-10-22, the owner's second pass: padding and separation)

def _rule_bodies(css, selector):
    """The declaration text of every top-level rule whose selector list holds `selector` exactly (not inside @media)."""
    flat = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^}]*\})*[^{}]*\}", "", css)
    return [body for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", flat) if selector in [s.strip() for s in sel.split(",")]]


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_nested_surface_is_a_different_colour_from_the_card_it_sits_in(theme):
    t = _themes()[theme]
    assert _ratio(t["--raise"], t["--panel"]) >= 1.12, "%s: a fold or a bar inside a card is --raise on --panel" % theme
    assert _ratio(t["--panel"], t["--bg"]) >= 1.10, "%s: a card against the page" % theme


def test_a_card_has_one_padding_and_a_nested_fold_has_its_own_surface():
    css = _strip_comments(_read("panel.css"))
    assert any("padding:var(--s-3) var(--s-4)" in body.replace("  ", " ") for body in _rule_bodies(css, ".pcard")), ".pcard pads --s-3 --s-4"
    assert any("padding:0 var(--s-4)" in body for body in _rule_bodies(css, "details.fold")), "a fold pads its summary row --s-4 from the edge"
    flat = css.replace(" ", "").replace("\n", "")
    assert ":where(.pcard,.prov,.card,.pbody,details.fold)details.fold{background:var(--raise)" in flat, "a fold in a card is raised"
    assert ".pcard>details:is(.says,.tried,.raw){background:var(--raise)" in flat, "the room's words under a card are raised bars"
    assert ".pcard>.acts,.pcard>.opts{padding-top:var(--s-3);border-top:1px solid var(--line)}".replace(" ", "") in flat, "the actions are under a divider"
    assert ">:where(*+*:not(.prow,.sec-h,.row)){margin-top:var(--s-3)}" in flat and ":where(main,section,.pcard,.card,.prov,.pbody,details.fold)" in flat, \
        "any two sibling blocks in main, a section, a card or a fold are one step apart"


def test_a_summary_is_36px_on_a_desk_and_44px_only_under_a_thumb():
    css = _strip_comments(_read("panel.css"))
    for selector in ("details.fold>summary", "details.raw>summary", ".pcard details.says>summary"):
        bodies = _rule_bodies(css, selector)
        assert bodies, selector
        assert all("min-height:44px" not in body.replace(" ", "") for body in bodies), "%s is var(--ctl-h) (36px; 44px under pointer:coarse)" % selector
    assert any("min-height:var(--ctl-h)" in body.replace(" ", "") for body in _rule_bodies(css, "details.fold>summary"))


def test_a_phone_table_is_a_list_of_cards_not_a_card_inside_a_card():
    """`.rt{border:0}` lost to `table.rt{border:1px}` (more specific): every row card sat in a second, bordered, overflow:hidden box."""
    css = _strip_comments(_read("panel.css"))
    block = re.search(r"@media\s*\(max-width:720px\)\s*\{\s*table\.rt\{([^}]*)\}", css)
    assert block, "the phone's table rule must be `table.rt{...}` (a class alone loses to the desk rule)"
    body = block.group(1).replace(" ", "")
    for want in ("border:0", "background:none", "box-shadow:none", "overflow:visible", "display:block"):
        assert want in body, want


def test_the_totals_are_a_grid_that_wraps_and_a_box_that_scrolls_sideways_says_so():
    dash = _strip_comments(_read("dash.css")).replace(" ", "").replace("\n", "")
    assert ".cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr))" in dash
    css = _strip_comments(_read("panel.css")).replace(" ", "").replace("\n", "")
    assert ".scrollx{" in css and "background-attachment:local,local,scroll,scroll" in css and "overflow-x:auto" in css
    assert 'class="chart scrollx"' in _read("pages", "dash.html")
