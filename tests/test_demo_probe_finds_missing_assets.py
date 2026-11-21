"""rig-preview-2026-11-19: a demo is up only when its pages load their files. Offline: a fake fetcher serves the demo."""
import conftest  # noqa: F401
import rigcore.demo_probe as probe
import rigcore.preview as preview

BASE = "http://10.0.0.5:8400"
INDEX = """<!doctype html><html><head>
<link rel="stylesheet" href="./style.css">
<link rel="preconnect" href="/ignored-preconnect">
<script type="importmap">{"imports": {"core": "./pie-core-examples.js", "lib": "https://cdn.example.com/lib.js"},
 "scopes": {"/x/": {"dep": "./dep.js"}}}</script>
<script src="app.js"></script>
<script src="https://cdn.example.com/other.js"></script>
</head><body><img src="data:image/png;base64,AAAA"><img src="/logo.png">
<a href="other.html">other</a> <a href="https://example.com/ext.html">ext</a> <a href="notes.txt">txt</a></body></html>"""
OTHER = '<html><body><script src="/other-only.js"></script><img src="logo.png"></body></html>'


class Fake:
    """A demo served from a dict of path -> (status, html text); a path not in it answers 404. Records every URL asked."""

    def __init__(self, files):
        self.files, self.asked = files, []

    def __call__(self, url):
        self.asked.append(url)
        path = url[len(BASE):] or "/"
        status, text = self.files.get(path, (404, ""))
        return status, text


def healthy():
    ok = (200, "")
    return {"/": (200, INDEX), "/other.html": (200, OTHER), "/style.css": ok, "/pie-core-examples.js": ok, "/dep.js": ok,
            "/app.js": ok, "/logo.png": ok, "/other-only.js": ok}


def test_a_missing_import_map_target_is_found_with_its_status_and_page():
    files = healthy()
    del files["/pie-core-examples.js"]
    got = probe.find_missing(BASE + "/", fetch=Fake(files))
    assert [(m["file"], m["status"], m["page"]) for m in got] == [("/pie-core-examples.js", 404, "/")]


def test_a_missing_script_and_stylesheet_on_a_linked_page_name_that_page():
    files = healthy()
    files["/app.js"] = (500, "")
    del files["/other-only.js"]
    del files["/style.css"]
    got = probe.find_missing(BASE + "/", fetch=Fake(files))
    assert sorted((m["file"], m["status"], m["page"]) for m in got) == [
        ("/app.js", 500, "/"), ("/other-only.js", 404, "/other.html"), ("/style.css", 404, "/")]


def test_a_page_whose_files_all_answer_returns_none():
    assert probe.find_missing(BASE + "/", fetch=Fake(healthy())) == []


def test_an_external_url_and_a_data_url_are_never_fetched():
    fake = Fake(healthy())
    probe.find_missing(BASE + "/", fetch=fake)
    assert not [u for u in fake.asked if not u.startswith(BASE)]
    assert not [u for u in fake.asked if "ignored-preconnect" in u or u.endswith("notes.txt")]
    assert BASE + "/other.html" in fake.asked and BASE + "/dep.js" in fake.asked


def test_a_linked_page_that_is_missing_is_reported_against_the_entry_page():
    files = healthy()
    del files["/other.html"]
    got = probe.find_missing(BASE + "/", fetch=Fake(files))
    assert [(m["file"], m["status"], m["page"]) for m in got] == [("/other.html", 404, "/")]


def test_a_demo_that_is_not_html_is_not_probed_and_an_unreadable_one_is_no_finding():
    assert probe.find_missing(BASE + "/", fetch=Fake({"/": (200, '{"ok": true}')})) == []
    assert probe.find_missing(BASE + "/", fetch=Fake({})) == []

    def boom(url):
        raise OSError("down")
    assert probe.find_missing(BASE + "/", fetch=boom) == []


def test_the_probe_stops_at_its_caps():
    page = "<html>" + "".join('<script src="/s%d.js"></script>' % i for i in range(30)) + "</html>"
    fake = Fake({"/": (200, page)})
    got = probe.find_missing(BASE + "/", fetch=fake, max_assets=5)
    assert len(got) == 5 and len(fake.asked) == 6


OUT = "PREVIEW: p from /t, as the temporary stack p-pv-1\nURL: http://10.0.0.5:8400\nEXPIRES: 2099-01-01T00:00:00Z\n"


def test_a_started_demo_with_a_missing_file_is_a_failed_preview_naming_it(monkeypatch):
    files = healthy()
    del files["/pie-core-examples.js"]
    monkeypatch.setattr(probe, "default_fetch", Fake(files))
    monkeypatch.setattr(preview, "probe_blocks", lambda: True)          # the owner's setting `preview.probe_blocks` on
    got = preview.preview_result({"output": OUT, "exit_code": 0})
    assert got["state"] == "failed"
    line = " ".join(got["errors"])
    assert "/pie-core-examples.js" in line and "404" in line and "/" in line
    assert len(got["errors"]) == 1


def test_by_default_a_missing_file_is_reported_on_the_card_and_the_preview_stays_up(monkeypatch):
    files = healthy()
    del files["/pie-core-examples.js"]
    monkeypatch.setattr(probe, "default_fetch", Fake(files))
    monkeypatch.setattr(preview, "probe_blocks", lambda: False)         # the default: report, not block
    got = preview.preview_result({"output": OUT, "exit_code": 0})
    assert got["state"] == "up" and len(got["missing"]) == 1 and "/pie-core-examples.js" in got["missing"][0]
    card = preview.preview_line(dict(got, expires="2099-01-01T00:00:00Z"))
    assert "/pie-core-examples.js" in card


def test_the_blocking_setting_is_off_by_default():
    import rigcore.common.settings as settings
    assert settings.BY_KEY[preview.PROBE_BLOCKS_SETTING].default is False


def test_the_same_output_with_a_clean_probe_stays_up(monkeypatch):
    monkeypatch.setattr(probe, "default_fetch", Fake(healthy()))
    got = preview.preview_result({"output": OUT, "exit_code": 0})
    assert got["state"] == "up" and got["urls"] == ["http://10.0.0.5:8400"]


def test_a_probe_that_raises_does_not_fail_the_preview(monkeypatch):
    def boom(urls):
        raise RuntimeError("probe bug")
    monkeypatch.setattr(probe, "find_missing", lambda *a, **k: boom(a))
    assert preview.preview_result({"output": OUT, "exit_code": 0})["state"] == "up"


def test_a_probe_failed_card_does_not_say_the_build_failed(monkeypatch):
    files = healthy()
    del files["/pie-core-examples.js"]
    monkeypatch.setattr(probe, "default_fetch", Fake(files))
    monkeypatch.setattr(preview, "probe_blocks", lambda: True)
    got = preview.preview_result({"output": OUT, "exit_code": 0})
    assert got["probe_failed"] is True
    line = preview.preview_line(got)
    assert preview._i18n.t("preview.failed_probe") in line and "/pie-core-examples.js" in line
    assert preview._i18n.t("preview.failed", code=0) not in line
    # a build that failed keeps its own header
    assert preview._i18n.t("preview.failed", code=2) in preview.preview_line({"state": "failed", "code": 2, "errors": ["x"]})


def test_a_failed_demo_with_urls_still_counts_as_a_running_preview(monkeypatch):
    stores = {"a": {"preview": {"state": "failed", "stack": "p-pv-a", "urls": ["http://10.0.0.5:8400"]}},
              "b": {"preview": {"state": "failed", "stack": "p-pv-b", "errors": ["did not build"]}},
              "c": {"preview": {"state": "up", "stack": "p-pv-c", "urls": ["http://10.0.0.5:8401"]}}}
    monkeypatch.setattr(preview.os, "listdir", lambda d: ["a.json", "b.json", "c.json"])
    monkeypatch.setattr(preview._records, "card_load", lambda cid: stores[cid])
    monkeypatch.setattr(preview, "preview_finished", lambda cid, store=None: "")
    assert sorted(r["stack"] for r in preview._running_previews()) == ["p-pv-a", "p-pv-c"]


def test_the_whole_probe_stops_at_its_total_deadline_and_returns_what_it_found():
    page = "<html>" + "".join('<script src="/s%d.js"></script>' % i for i in range(30)) + "</html>"
    now = [0.0]
    asked = []

    def slow(url):
        asked.append(url)
        now[0] += 10.0                                   # every fetch takes ten seconds on the fake clock
        return (200, page) if len(asked) == 1 else (404, "")
    got = probe.find_missing(BASE + "/", fetch=slow, total_s=35, clock=lambda: now[0])
    assert len(asked) == 4 and len(got) == 3             # the entry page, then files until 35 s are spent
    import rigcore.common.waits as waits
    assert waits.DEMO_PROBE_TOTAL_S == 60 and "DEMO_PROBE_TOTAL_S" in waits.TABLE
