"""Tier 2: a secret is never accepted over plain http and never said back (rig-panel-2026-10-04-settings-s11).

The real review-server serves two listeners over one scratch tree: a plain one and one whose handler class carries `secure = True`,
which is the flag `serve_tls` sets on the https one. A made-up token is posted to the messenger, the provider and the settings doors,
then every answer, every served page and every file under the tree is searched for it. The only place it may be is the 0600 .env.
Nothing here touches a host.
"""
import http.server
import json
import os

import carried_registry_fixture as carried
import stat
import sys
import threading
import urllib.error
import urllib.request

import pytest

from conftest import root_conftest

# Not a real token: digits, a colon, 36 letters. Built from pieces so no scanner mistakes this file for a leak.
FAKE = "424242424" + ":" + "FAKEtokenFAKEtokenFAKEtokenFAKEtoken"
CHAT = "-100" + "9876543210"
LEAK = "sk-" + "FAKEkeyFAKEkeyFAKEkeyFAKEkey"
posix = pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits only")


def _post(base, body, token, path):
    request = urllib.request.Request(base + path, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "X-Panel-Token": token})
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            return answer.status, answer.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")


def _get(base, path):
    try:
        with urllib.request.urlopen(base + path, timeout=30) as answer:
            return answer.status, answer.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")


@pytest.fixture
def panel(tmp_path, stub_canvas):
    """(plain base url, secure base url, panel token, review-server module, .env path, tmp tree)."""
    _server, stub_port = stub_canvas
    env_file = tmp_path / "bridge.env"
    env_file.write_text("TG_ALLOWED_CHATS=\nOTHER_KEY=keepme\n", encoding="utf-8")
    env_file.chmod(0o600)
    rs = root_conftest.load_review_server(tmp_path, env={
        "CANVAS_URL": "http://127.0.0.1:%d" % stub_port, "BRIDGE_ENV": str(env_file), "LITELLM_KEY_FILE": str(env_file)})
    rs.TLS_UP, rs.TLS_PORT = True, 8100
    plain = http.server.ThreadingHTTPServer(("127.0.0.1", 0), rs.Handler)
    secure = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("SecureHandler", (rs.Handler,), {"secure": True}))
    for server in (plain, secure):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield ("http://127.0.0.1:%d" % plain.server_address[1], "http://127.0.0.1:%d" % secure.server_address[1],
               rs.panel_token(), rs, env_file, tmp_path)
    finally:
        for server in (plain, secure):
            server.shutdown()
            server.server_close()


def _stat_of(path):
    info = os.stat(str(path))
    return info.st_mtime_ns, info.st_size


def _files_holding(tree, needle, skip):
    """The files under `tree` (other than `skip`) with `needle` in them."""
    found = []
    for root, _dirs, names in os.walk(str(tree)):
        for name in names:
            path = os.path.join(root, name)
            if path in skip:
                continue
            try:
                with open(path, "rb") as handle:
                    if needle.encode("utf-8") in handle.read():
                        found.append(os.path.relpath(path, str(tree)))
            except OSError:
                continue
    return found


# ------------------------------------------------------------------------------------------------ the plain listener

def test_a_token_on_the_plain_port_is_refused_names_the_https_address_and_changes_nothing(panel):
    plain, _secure, token, _rs, env_file, tmp_path = panel
    before = _stat_of(env_file)
    status, text = _post(plain, {"action": "save", "token": FAKE}, token, "/api/dash/messenger")
    answer = json.loads(text)
    assert status == 400 and answer["ok"] is False
    assert answer["https"] == "https://127.0.0.1:8100" and "https://127.0.0.1:8100" in answer["error"]
    assert answer["error_uk"] and "https://127.0.0.1:8100" in answer["error_uk"]
    assert FAKE not in text
    assert _stat_of(env_file) == before and "FAKEtoken" not in env_file.read_text(encoding="utf-8")
    assert not os.path.exists(str(env_file) + ".bak-panel")
    assert _files_holding(tmp_path, FAKE, skip=set()) == []


def test_the_rest_of_a_save_is_not_applied_when_its_token_is_refused(panel):
    plain, _secure, token, _rs, env_file, _tmp = panel
    before = _stat_of(env_file)
    status, text = _post(plain, {"action": "save", "token": FAKE, "chat": CHAT, "platform": "none"}, token, "/api/dash/messenger")
    assert status == 400 and FAKE not in text and CHAT not in text
    assert _stat_of(env_file) == before


def test_without_a_tls_listener_the_refusal_says_so_and_still_leaks_nothing(panel):
    plain, _secure, token, rs, env_file, _tmp = panel
    rs.TLS_UP = False
    status, text = _post(plain, {"action": "save", "token": FAKE}, token, "/api/dash/messenger")
    answer = json.loads(text)
    assert status == 400 and answer["https"] == "" and "no https listener" in answer["error"] and FAKE not in text
    assert "FAKEtoken" not in env_file.read_text(encoding="utf-8")


def test_a_save_with_no_token_still_works_on_the_plain_port(panel):
    plain, _secure, token, _rs, _env, _tmp = panel
    status, text = _post(plain, {"action": "save", "platform": "none", "token": ""}, token, "/api/dash/messenger")
    assert status == 200 and json.loads(text)["ok"]


def test_a_hostile_host_header_cannot_put_markup_in_the_address(panel):
    import rigcore.panel.settings as settings
    assert settings.tls_address("panel.lan:8099", 8100) == "https://panel.lan:8100"
    assert settings.tls_address("[fe80::1]:8099", 8100) == "https://[fe80::1]:8100"
    assert settings.tls_address('a"><script>x</script>', 8100) == "https://ascriptxscript:8100"
    assert settings.tls_address("", 8100) == ""


# ------------------------------------------------------------------------------------------------ the https listener

@posix
def test_a_token_on_the_https_listener_is_stored_in_the_env_at_0600_and_said_back_nowhere(panel):
    plain, secure, token, _rs, env_file, tmp_path = panel
    status, text = _post(secure, {"action": "save", "token": FAKE, "chat": CHAT}, token, "/api/dash/messenger")
    answer = json.loads(text)
    assert status == 200 and answer["ok"]
    assert any("TG_BOT_TOKEN replaced (%d characters)" % len(FAKE) == line for line in answer["did"])
    assert FAKE not in text and CHAT not in text
    assert FAKE in env_file.read_text(encoding="utf-8") and "OTHER_KEY=keepme" in env_file.read_text(encoding="utf-8")
    assert stat.S_IMODE(os.stat(str(env_file)).st_mode) == 0o600
    backup = str(env_file) + ".bak-panel"
    assert os.path.exists(backup) and stat.S_IMODE(os.stat(backup).st_mode) & 0o077 == 0

    # What the panel serves afterwards: presence and length, never the value; and the one place it lives is the .env.
    for base in (plain, secure):
        for path in ("/api/dash/messenger", "/api/dash/settings", "/settings?plain=1","/api/dash/notices"):
            _status, body = _get(base, path)
            assert FAKE not in body, path
    _status, body = _get(plain, "/api/dash/settings")
    assert json.loads(body)["secrets"]["token"] == {"present": True, "len": len(FAKE)}
    assert _files_holding(tmp_path, FAKE, skip={str(env_file)}) == []
    log = open(os.path.join(str(tmp_path), "panel-state", "actions.log"), encoding="utf-8").read()
    assert "TG_BOT_TOKEN replaced (%d characters)" % len(FAKE) in log and FAKE not in log and CHAT not in log


def test_a_malformed_token_and_a_token_in_the_users_box_are_not_repeated(panel):
    _plain, secure, token, _rs, _env, tmp_path = panel
    status, text = _post(secure, {"action": "save", "token": "not-a-token-" + LEAK}, token, "/api/dash/messenger")
    assert status == 400 and LEAK not in text
    status, text = _post(secure, {"action": "save", "allowed_users": "123456, " + FAKE}, token, "/api/dash/messenger")
    assert status == 400 and FAKE not in text and "entry 2" in text
    assert _files_holding(tmp_path, LEAK, skip=set()) == [] and _files_holding(tmp_path, FAKE, skip=set()) == []


# ------------------------------------------------------------------------------------------------ the test button

@posix
def test_an_upstream_error_that_quotes_the_token_url_is_hidden_in_the_answer_and_in_the_log(panel, monkeypatch, tmp_path):
    _plain, secure, token, rs, env_file, tree = panel
    _post(secure, {"action": "save", "token": FAKE}, token, "/api/dash/messenger")
    notify = tmp_path / "rig-notify"
    notify.write_text("#!/bin/sh\necho '{\"telegram\": \"failed\", \"detail\": \"POST https://api.telegram.org/bot%s/sendMessage: 403\"}'\n" % FAKE,
                      encoding="utf-8")
    notify.chmod(0o755)
    import rigcore.panel.settings as settings
    monkeypatch.setattr(settings, "NOTIFY_BIN", str(notify))
    status, text = _post(secure, {"action": "test", "chat": CHAT}, token, "/api/dash/messenger")
    assert status == 200 and json.loads(text)["ok"] is False and "403" in text
    assert FAKE not in text and CHAT not in text
    log = open(os.path.join(str(tree), "panel-state", "actions.log"), encoding="utf-8").read()
    assert "messenger test" in log and FAKE not in log and CHAT not in log


# ------------------------------------------------------------------------------------------------ the last guard

def test_whatever_builds_an_answer_a_held_secret_does_not_leave_in_clear(panel, monkeypatch):
    plain, _secure, token, rs, env_file, _tmp = panel
    env_file.write_text("TG_BOT_TOKEN=%s\n" % FAKE, encoding="utf-8")
    monkeypatch.setattr(rs, "dash_messenger", lambda: {"env_file": "failed with %s and %s and %s" % (FAKE, token, LEAK), "ok": True})
    status, text = _get(plain, "/api/dash/messenger")
    assert status == 200 and FAKE not in text and token not in text and LEAK not in text and "•••" in text


def test_an_action_log_line_is_masked_too(panel):
    _plain, _secure, token, rs, env_file, tmp_path = panel
    env_file.write_text("TG_BOT_TOKEN=%s\n" % FAKE, encoding="utf-8")
    rs.note_action("something", "target " + FAKE, {"error": "key " + LEAK})
    log = open(os.path.join(str(tmp_path), "panel-state", "actions.log"), encoding="utf-8").read()
    assert FAKE not in log and LEAK not in log and "something target" in log


# ------------------------------------------------------------------------------------------------ the provider door

def test_a_plaintext_provider_key_and_a_key_typed_into_the_wrong_field_are_refused_without_an_echo(panel):
    plain, secure, token, rs, _env, tmp_path = panel
    registry = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "docs", "providers-registry.json")
    with open(registry, encoding="utf-8") as handle:
        first = json.load(handle)["providers"][0]["id"]
    rs.REGISTRY_FILE = carried.write(tmp_path / "registry.merged.json")
    for base in (plain, secure):
        status, text = _post(base, {"provider": first, "action": "apply", "secret": LEAK}, token, "/api/dash/provider")
        assert status == 400 and "plaintext" in text and LEAK not in text
        status, text = _post(base, {"provider": LEAK, "action": "check"}, token, "/api/dash/provider")
        assert status == 400 and LEAK not in text and "not a name" in text
        status, text = _post(base, {"provider": first, "action": "apply", "secrets_enc": {LEAK: "AAAA"}}, token, "/api/dash/provider")
        assert status == 400 and LEAK not in text
        status, text = _post(base, {"provider": first, "action": "apply", "plain": {LEAK: "x"}}, token, "/api/dash/provider")
        assert status == 400 and LEAK not in text
    assert _files_holding(tmp_path, LEAK, skip=set()) == []


# ------------------------------------------------------------------------------------------------ the project sources' doors (design 2026-10-25)

GIT_TOKEN = "ghp_" + "FAKEgitFAKEgitFAKEgitFAKEgitFAKE1"
STORAGE_KEY = "FAKEs3" + "FAKEs3FAKEs3FAKEs3FAKE"


def test_a_git_token_and_a_backup_storage_go_only_over_https_and_are_said_back_nowhere(panel):
    """A clone's token and the backup storage are refused on the plain port; over https they go on to the app host's door, which this tree has
    no key for (so the request ends there) - and in neither case is the value in an answer, a page, the log or any file."""
    plain, secure, token, _rs, _env, tmp_path = panel
    clone = {"action": "clone", "name": "shop-api", "url": "https://github.com/owner/shop.git", "user": "bob", "token": GIT_TOKEN, "confirm": "x"}
    storage = {"action": "backup-set", "storage": "type = s3\nsecret_access_key = " + STORAGE_KEY, "path": "rig"}
    for base in (plain, secure):
        status, text = _post(base, clone, token, "/api/dash/new-project")
        assert status in (409, 502) and GIT_TOKEN not in text, (base, status, text)
        status, text = _post(base, storage, token, "/api/sync")
        assert status in (409, 503) and STORAGE_KEY not in text, (base, status, text)
    _status, preview = _post(secure, dict(clone, action="clone-preview"), token, "/api/dash/new-project")
    status, text = _post(secure, dict(clone, confirm=json.loads(preview)["plan"]["digest"]), token, "/api/dash/new-project")
    assert status == 502 and GIT_TOKEN not in text and "shop-api" in text
    for base in (plain, secure):
        for path in ("/api/sync", "/api/dash/notices"):
            assert GIT_TOKEN not in _get(base, path)[1] and STORAGE_KEY not in _get(base, path)[1], path
    assert _files_holding(tmp_path, GIT_TOKEN, skip=set()) == [] and _files_holding(tmp_path, STORAGE_KEY, skip=set()) == []


STORE_PASS = "FAKEpass" + "FAKEpassFAKEpass42"
OAUTH_TOKEN = '{"access_token":"' + "ya29." + "FAKEoauthFAKEoauthFAKE" + '"}'


def test_a_storage_password_and_an_oauth_token_go_only_over_https_and_are_said_back_nowhere(panel):
    """The Storages page's three doors that may carry a secret (v2 s9): refused on the plain port; over https they go on to the app host's door,
    which this tree has no key for - and the value is in no answer, page, log line or file."""
    plain, secure, token, _rs, _env, tmp_path = panel
    asks = ({"action": "storage-create", "name": "box", "type": "sftp", "parameters": {"host": "h.lan", "pass": STORE_PASS}},
            {"action": "storage-answer", "name": "box", "state": "*oauth", "result": OAUTH_TOKEN},
            {"action": "oauth-relay", "name": "box", "state": "*oauth", "url": "http://127.0.0.1:53682/?code=" + STORE_PASS})
    for body in asks:
        status, text = _post(plain, body, token, "/api/sync")
        assert status == 409 and STORE_PASS not in text and "ya29." not in text, (body["action"], status, text)
        status, text = _post(secure, body, token, "/api/sync")
        assert status in (409, 502, 503) and STORE_PASS not in text and "ya29." not in text, (body["action"], status, text)
    for base in (plain, secure):
        for path in ("/api/sync", "/api/dash/notices"):
            said = _get(base, path)[1]
            assert STORE_PASS not in said and "ya29." not in said, path
    assert _files_holding(tmp_path, STORE_PASS, skip=set()) == [] and _files_holding(tmp_path, "FAKEoauthFAKE", skip=set()) == []


# ------------------------------------------------------------------------------------------------ the pure parts

def test_mask_known_takes_out_held_values_and_key_shapes_and_leaves_ids_alone():
    import rigcore.common.scrub as scrub
    sha, model = "0123456789abcdef0123456789abcdef01234567", "xai-grok-4-fast"
    text = "a %s b %s c %s d %s e %s" % ("held-value-1234", FAKE, LEAK, sha, model)
    out = scrub.mask_known(text, ["held-value-1234", "short"])
    assert "held-value-1234" not in out and FAKE not in out and LEAK not in out
    assert sha in out and model in out and out.count("•••") == 3
    assert scrub.mask_known("a short word", ["short"]) == "a short word"        # under 12 characters is never treated as a secret
    assert scrub.mask_known(None) == ""


def test_a_name_is_said_back_only_if_it_is_one():
    import rigcore.panel.providers as providers
    assert providers.provider_label("openai_codex") == "openai_codex" and providers.provider_label("GROQ_API_KEY") == "GROQ_API_KEY"
    assert providers.provider_label(LEAK).startswith("<not a name") and LEAK not in providers.provider_label(LEAK)
    assert providers.provider_label("x" * 41).startswith("<not a name") and providers.provider_label("a b").startswith("<not a name")


def test_the_known_secrets_are_read_from_where_the_panel_holds_them(panel):
    _plain, _secure, token, rs, env_file, _tmp = panel
    env_file.write_text("TG_BOT_TOKEN=%s\nLITELLM_KEY=%s\n" % (FAKE, LEAK), encoding="utf-8")
    assert {FAKE, LEAK, token} <= set(rs.known_secret_values())
    import rigcore.panel.settings as settings
    assert settings.secret_tag("") == "0 characters, md5 d41d8cd9" and FAKE not in settings.secret_tag(FAKE)
