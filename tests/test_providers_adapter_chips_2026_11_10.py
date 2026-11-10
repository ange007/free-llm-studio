"""provider-map s09: /providers shows each entry's adapter keys as chips with their reason (rig-panel-2026-10-04-provider-map-s09-adapter-visible-
in-the-panel). The data is the carried registry's `adapter`; the page words each key in Ukrainian and English; an entry with no adapter shows none."""
import json
import os
import re

import conftest

import rigcore.panel.provider_state as view

PAGE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "pages", "providers.html")


def _registry():
    with open(os.path.join(conftest.GATEWAY_DIR, "providers-registry.json"), encoding="utf-8") as handle:
        return {e["id"]: e for e in json.load(handle)["providers"]}


def test_live_adapter_entries_render_as_chips_with_reasons():
    reg = _registry()
    for name in ("opencode", "mistral", "openrouter"):
        chips = view.adapter_chips(reg[name])
        assert chips and all(c["key"] and c["why"] for c in chips), name
        assert not any(c["key"].endswith("_source") for c in chips), "a `<key>_source` is the key's reason, not a chip"
    opencode = {c["key"]: c["why"] for c in view.adapter_chips(reg["opencode"])}
    assert "x-opencode-session" in opencode["session_header"] or "opencode.ai/docs" in opencode["session_header"]
    mistral = {c["key"]: c["why"] for c in view.adapter_chips(reg["mistral"])}
    assert "measured" in mistral["body"], "the body quirk carries its own `source` as the reason"


def test_an_entry_with_no_adapter_shows_none():
    assert view.adapter_chips({"id": "x"}) == []
    assert view.adapter_chips({"id": "x", "adapter": None}) == []


def test_the_page_words_every_live_adapter_key_in_both_languages():
    with open(PAGE, encoding="utf-8") as handle:
        page = handle.read()
    uk, en = page.index("  uk: {"), page.index("  en: {")
    keys = {c["key"] for entry in _registry().values() for c in view.adapter_chips(entry)}
    for key in keys:
        found = [m.start() for m in re.finditer(r"\bad_%s:" % re.escape(key), page)]
        assert any(uk < at < en for at in found) and any(at > en for at in found), "the page has no word for adapter key %s" % key
    assert "data-adapter-key" in page
