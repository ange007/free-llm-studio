"""Tier 3: Набори інструментів (`/toolchains`) and the owner's pack card in Потребує мене, in a real browser against the real review-server.

The owner's rule (2026-10-25): form -> automatic check -> the owner's "admit". The app host is a recorder (rigcore.panel.packforms.pack_host);
the rig repository is a throwaway git one under the fixture's projects root. What is asserted: the page at desk and phone sizes, light and
dark (no sideways scroll, no text under WCAG AA or 11 px, a phone's controls 44 px); the packs table says validated / size / who uses a
pack; the form offers only the template's fields, refuses a version off its pattern in the page and sends nothing, and a good form starts
one check whose token is the checked values; the candidate is followed to "waiting for admit"; the inbox shows ONE pack card with its
diff, and "admit" commits the pack folder into the repository (one commit, nothing asked of the app host but the check). English too.
"""
import importlib
import os
import subprocess
import time

import pytest

from rigcore.common import packtemplate
from test_inbox_page import MEASURE, OPEN_ALL, SIZES, _context

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PACKS = os.path.join(REPO, "devtools-stacks", "app-host-scripts", "toolchains")
DIGEST = "sha256:" + "e" * 64
DIALOG = "dialog.ask[open]"


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


def rendered(name, **values):
    spec = packtemplate.templates(PACKS)[name]
    clean, _ = packtemplate.check_values(spec, values)
    pins, _ = packtemplate.resolve_pins(spec, clean, fetcher=lambda want: DIGEST if "image" in want else "f" * 40)
    return packtemplate.render_pack(spec, clean, pins)


class Host:
    def __init__(self):
        self.calls, self.status = [], {"state": "running", "phase": "build", "log": ["== pins", "== render", "== build"]}

    def __call__(self, action, name="", token="", timeout=200):
        self.calls.append((action, name, token))
        if action == "list":
            spec = packtemplate.templates(PACKS)
            return {"templates": {t: dict(packtemplate.describe(spec[t]), problems=[]) for t in ("go", "node", "php")},
                    "installed": {"node22": {"family": "node", "version": "22", "validated": True, "size_mb": 272, "budget_mb": 400,
                                             "runner": "builtin:node", "default": True, "summary": "Node 22 (slim) with DejaVu fonts", "why": "", "at": 1},
                                  "flutter344": {"family": "flutter", "version": "3.44.6", "validated": False, "size_mb": None, "budget_mb": 2500,
                                                 "runner": "", "summary": "Flutter 3.44.6", "why": "never validated", "at": None}},
                    "allowlist": ["node 22", "flutter 3.44.6"], "candidates": {}}, ""
        if action == "start":
            return {"ok": True, "state": "queued", "phase": "queued"}, ""
        if action == "status":
            return dict(self.status, name=name), ""
        return {"ok": True}, ""


@pytest.fixture
def world(review_server_live, monkeypatch):
    base_url, _token, rs, tmp_path = review_server_live
    projects = tmp_path / "projects"
    repo = projects / importlib.import_module("rigcore.common.config").kit_dir()      # the rig's own checkout is the config's KIT_DIR (free-llm-studio since the rename), not a literal
    folder = repo / "devtools-stacks" / "app-host-scripts" / "toolchains" / "node22"
    folder.mkdir(parents=True)
    (folder / "pack.toml").write_text(open(os.path.join(PACKS, "node22", "pack.toml"), encoding="utf-8").read(), encoding="utf-8")
    (repo / ".freellm").mkdir()
    (repo / ".freellm" / "branch").write_text("main\n")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    for name in ("shop", "blog"):
        (projects / name).mkdir()
        (projects / name / "package.json").write_text("{}")
        git(projects / name, "init", "-q", "-b", "main")
    rs.MIRROR, rs.AUTODISPATCH_STATE = str(tmp_path / "mirror"), str(tmp_path / "autodispatch")
    os.makedirs(rs.MIRROR, exist_ok=True)
    os.makedirs(rs.AUTODISPATCH_STATE, exist_ok=True)
    rs.BRIDGE_STATE = str(tmp_path / "no-bridge-state.json")
    rs._CACHE.clear()
    # the modules the server holds (the harness loads review-server, and rigcore with it, afresh): patched there, not in this file's imports
    forms = rs._rigcore_packforms
    assert forms is not None, rs.RIGCORE_PACKFORMS_WHY
    monkeypatch.setattr(importlib.import_module("rigcore.common.config"), "DIRT_LEDGER_DIR", str(tmp_path / "dirt"))
    monkeypatch.setenv("RIG_TOOLCHAINS", PACKS)
    host = Host()
    monkeypatch.setattr(forms, "pack_host", host)
    forms._CACHE.clear()
    yield base_url, host, repo
    forms._CACHE.clear()


def _open(page, base_url, path="/toolchains", wait="#packs table"):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + path, wait_until="networkidle", timeout=20000)
    page.wait_for_selector(wait, timeout=10000)
    return errors


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390"])
def test_the_page_has_no_sideways_scroll_no_low_contrast_and_big_enough_controls(browser, world, size, scheme):
    base_url, _host, _repo = world
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)
    page.evaluate(OPEN_ALL)
    width, _height, mobile = SIZES[size]
    measured, scroll = page.evaluate(MEASURE), page.evaluate("document.documentElement.scrollWidth")
    context.close()
    assert not errors, errors
    assert scroll <= width, "page is %dpx wide at a set width of %d" % (scroll, width)
    assert not measured["low"], "text under WCAG AA: %s" % measured["low"][:6]
    assert not measured["small"], "text under 11px: %s" % measured["small"]
    if mobile:
        assert measured["taps"]["lt44"] == 0, "controls under 44px: %s" % measured["taps"]["list"][:6]


def test_the_packs_say_their_state_size_and_projects_and_the_form_offers_only_the_templates_fields(browser, world):
    base_url, host, _repo = world
    context, page = _context(browser, "desk", "light")
    _open(page, base_url)
    rows = page.inner_text("#packs table")
    assert "node22" in rows and "перевірено" in rows and "272 МБ / 400 МБ" in rows and "blog, shop" in rows
    assert "flutter344" in rows and "не перевірено" in rows and "never validated" in rows
    assert page.locator("#topbar a[href='/projects'].on").count() == 1          # the packs are a part of the projects section
    assert page.eval_on_selector_all("#f-template option", "els => els.map(e => e.value)") == ["go", "node", "php"]
    page.select_option("#f-template", "node")
    assert page.locator("#f-version").input_value() == "26" and page.inner_text("#f-name") == "node26"
    assert page.eval_on_selector_all("#f-fields fieldset input", "els => els.map(e => e.value)") == ["python3", "make", "g++"]
    assert page.locator("#f-fields textarea").count() == 0 and "Dockerfile" not in page.inner_text("#f-fields")     # nothing free-form
    page.fill("#f-version", "26; rm -rf /")
    page.click("#f-go")
    assert "не підходить шаблону" in page.inner_text("#f-why")
    assert [c for c in host.calls if c[0] == "start"] == []
    context.close()


def test_a_form_starts_one_check_followed_to_its_card_and_admit_commits_the_folder(browser, world):
    base_url, host, repo = world
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url)
    page.select_option("#f-template", "node")
    page.fill("#f-version", "27")
    assert page.inner_text("#f-name") == "node27"
    page.check("#f-fields input[value=python3]")
    page.click("#f-go")
    page.wait_for_selector("#pack-node27", timeout=10000)
    assert "Перевірка node27 почалася" in page.inner_text("#f-why") and "перевіряється" in page.inner_text("#pack-node27")
    [(_a, name, token)] = [c for c in host.calls if c[0] == "start"]
    assert name == "node27" and packtemplate.decode_form(token) == {"template": "node", "values": {"version": "27", "apt": ["python3"]}}
    files = rendered("node", version="27", apt=["python3"])
    host.status = {"state": "done", "ok": True, "why": "", "size_mb": 305, "files": files, "pins": {"BASE": DIGEST}, "done_at": time.time(),
                   "runs": [{"uid": 0, "suite": "unit", "exit": 0, "ok": True, "why": ""},
                            {"uid": 10001, "suite": "unit (fixture-red)", "exit": 1, "ok": True, "why": ""}]}
    page.wait_for_function("document.querySelector('#pack-node27').innerText.includes('чекає на допуск')", timeout=15000)
    page.goto(base_url + "/inbox", wait_until="networkidle", timeout=20000)
    page.wait_for_selector(".pcard.kind-pack", timeout=10000)
    card = page.locator(".pcard.kind-pack")
    assert card.count() == 1 and "305 МБ" in card.inner_text() and "набір інструментів" in card.inner_text()
    card.locator("details.says summary").nth(1).click()
    assert "+FROM node:27-slim@" + DIGEST in card.locator("pre.diff").inner_text()
    assert card.locator("a").first.get_attribute("href") == "/toolchains#pack-node27"
    head = git(repo, "rev-parse", "HEAD")
    card.locator("button[data-a=admit_pack]").click()
    page.wait_for_selector(DIALOG + " button.go")
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(".pcard.kind-pack", state="detached", timeout=15000)
    assert git(repo, "rev-parse", "HEAD~1") == head and "node27" in git(repo, "log", "-1", "--format=%s")
    assert (repo / "devtools-stacks" / "app-host-scripts" / "toolchains" / "node27" / "Dockerfile").is_file()
    assert {c[0] for c in host.calls} <= {"list", "start", "status", "clean"}
    assert not errors, errors
    context.close()


def test_the_page_speaks_english(browser, world):
    base_url, _host, _repo = world
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _open(page, base_url)
    assert page.inner_text("#h1") == "Toolchain packs" and "validated" in page.inner_text("#packs table")
    assert page.inner_text("#f-go") == "check" and page.inner_text("#back") == "to the projects"
    context.close()
