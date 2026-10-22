"""One answer to "is this a secret, and how is it masked" (audit 2026-10-22, F5).

`rigcore.common.secretmask` is the table of key shapes and the one masking function. The panel's last guard (`scrub.mask_known`), the review
packet, the Telegram door, `rig-notify`, the host scripts' redactors, the commit gate and the tree scans all read it. Eleven lists stood before; the
panel's last guard masked only `sk-` and a bot token, and `rig-notify` masked nothing. Keys here are built from parts, so no scan of the tree
finds a key shape in this file.
"""
import json
import os
import re
import sys

import pytest

import conftest
from test_telegram_rings_only_for_what_needs_the_owner import door  # noqa: F401  (the real Telegram door, requests.post faked)
from test_mcp_full_view_2026_10_18 import ops  # noqa: F401  (rig-ops loaded with a fake MCP)

import rigcore.common.scrub as scrub
import rigcore.common.secretmask as sm

ROOT = conftest.REPO_ROOT
DS = os.path.join(ROOT, "devtools-stacks")
BODY = "A1b2C3d4E5f6G7h8I9j0K1l2M3n4"                          # 28 characters, mixed


def _k(*parts):
    return "".join(parts)


SAMPLES = {
    "sk key": _k("sk-", BODY),
    "openrouter key": _k("sk-or-v1-", "0123456789abcdef" * 4),
    "anthropic key": _k("sk-ant-api03-", "AbCdEfGhIjKlMnOpQrSt-uvwxyz0123456789_ABCDEFGH"),
    "stripe key": _k("sk_", "live_", "A1b2C3d4E5f6"),
    "nvidia key": _k("nvapi-", BODY),
    "groq key": _k("gsk_", BODY),
    "xai key": _k("xai-", BODY),
    "hugging face key": _k("hf_", BODY),
    "github token": _k("ghp_", BODY),
    "github oauth token": _k("gho_", BODY),
    "github pat": _k("github_pat_", "11ABCDEFG0abcdefghijkl_mnopqrstuv"),
    "gitlab token": _k("glpat-", BODY),
    "cerebras key": _k("csk-", BODY),
    "perplexity key": _k("pplx-", BODY),
    "fireworks key": _k("fw_", BODY),
    "replicate key": _k("r8_", BODY),
    "slack token": _k("xox", "b-", "123456789012-abcdefghij"),
    "google key": _k("AIza", "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"),
    "aws key id": _k("AKIA", "ABCDEFGHIJKLMNOP"),
    "telegram bot token": _k("123456789", ":", "AAF", BODY),
    "bearer header": _k("Bear", "er ", BODY),
    "private key block": _k("-----BEGIN ", "RSA PRIVATE KEY-----", "\nMIIEowIBAAKCAQEA1234567890abcdefghijklmnop\nqrstuvwxyz0123456789ABCDEFGHIJKLMNOPQRST\n",
                            "-----END ", "RSA PRIVATE KEY-----"),
}
# what is not a secret and must come out as it went in: a task id the rig names `sk-...`, a model id, a sha, an id, a time
ORDINARY = ("sk-run-export-serverkit-template", "sk-worktree-gc-dry-run-still-drops-databases-and-prunes",
            "sk-run-is-1500-lines-of-bash-behind-a-forced-ssh-command", "xai-grok-4-fast-non-reasoning", "0123456789abcdef0123456789abcdef01234567",
            "risk-level high", "task-sk-run-deps", "2026-10-22T10:30:00", "-1001234567890", "123456:short", "gsk_short", "hf_x",
            "https://example.com/a/b?c=d", "the gateway master key is in /etc/litellm/.env")


def test_the_table_names_every_shape_once_and_has_no_capturing_group():
    names = [name for name, _ in sm.SHAPES]
    assert len(set(names)) == len(names) and {"bearer header", "private key block", "telegram bot token", "google key"} <= set(names)
    for pattern in sm.PATTERNS:
        assert re.compile(pattern).groups == 0, pattern                    # `re.findall` and `SECRET_SHAPES` readers get whole hits


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_every_shape_is_masked_wherever_it_stands_and_the_words_around_it_stay(name):
    sample = SAMPLES[name]
    text = "failed: before %s after, and %s ;done" % (sample, sample)
    for out in (sm.mask_text(text), scrub.mask_known(text), sm.mask_shapes(text)):
        assert sample not in out and sm.MASK in out, (name, out)
        assert "failed: before " in out and " after, and " in out and out.endswith(" ;done"), (name, out)
    assert sm.find(sample), name
    assert sm.mask_text(sample) == sm.MASK, name                                # the whole key goes, not its tail


def test_the_first_four_characters_of_a_body_are_not_left_behind():
    for name, sample in SAMPLES.items():
        out = sm.mask_text("x " + sample)
        assert BODY[4:16] not in out and "MIIEowIBAAKC" not in out, name


@pytest.mark.parametrize("text", ORDINARY)
def test_a_task_id_a_model_id_a_sha_or_a_time_is_never_masked(text):
    assert sm.mask_text(text) == text and scrub.mask_known(text) == text and sm.find(text) == []


def test_a_held_value_is_masked_whatever_its_shape_and_a_short_one_is_not_a_secret():
    held = "hunter2-has-no-known-prefix-9"
    out = sm.mask_text("a %s b %s c" % (held, "short"), [held, "short", "", None])
    assert held not in out and out.count(sm.MASK) == 1 and "short" in out
    assert scrub.mask_known(None) == "" and sm.mask_text(None) == "" and sm.find(None) == []
    longer, shorter = "abcdefghijklmnop", "abcdefghijkl"                   # the longer value goes first, so no tail of it stays
    assert sm.mask_text("x " + longer, [shorter, longer]) == "x " + sm.MASK


def test_a_masked_json_body_is_still_json_even_with_a_private_key_in_a_string():
    pem = SAMPLES["private key block"]
    body = json.dumps({"text": "key " + pem + " done", "next": 1, "also": SAMPLES["nvidia key"]})
    out = sm.mask_text(body)
    got = json.loads(out)                                                  # the key's run ends at the quote: structure survives
    assert got["next"] == 1 and "MIIEow" not in out and SAMPLES["nvidia key"] not in out and got["text"].endswith(" done")


def test_a_bare_private_key_header_is_masked_and_prose_after_it_is_not_swallowed():
    header = _k("-----BEGIN ", "PRIVATE KEY-----")
    out = sm.mask_text("here is a header %s and then some ordinary words about it" % header)
    assert header not in out and out.endswith(" and then some ordinary words about it")


# ------------------------------------------------------------------------------------------------ the readers of the table

def test_the_commit_gate_reads_the_same_table_and_catches_every_provider_shape():
    import rigcore.git as git
    assert git.SECRET_SHAPES == sm.PATTERNS
    for name, sample in SAMPLES.items():
        assert any(re.search(shape, "+" + sample + "\n") for shape in git.SECRET_SHAPES), name


def test_scrub_keeps_no_table_of_its_own_for_what_the_last_guard_masks():
    source = open(os.path.join(DS, "rig-core", "rigcore", "common", "scrub.py"), encoding="utf-8").read()
    for gone in ("_BOT_TOKEN", "_SK_KEY", "_KNOWN_MIN", "_GOOGLE"):
        assert gone not in source, gone
    assert "_mask.mask_text(text, values)" in source and "_mask.PREFIXES" in source


def test_a_sentence_scrub_masks_every_shape_too():
    for name, sample in SAMPLES.items():
        out = scrub.scrub("The call failed with %s in it" % sample)
        assert sample not in out and sm.MASK in out and out.startswith("The call failed with"), name


def test_the_review_packet_masks_the_provider_shapes_and_the_secrets_in_force(monkeypatch):
    import rigcore.common.config as cfg
    import rigcore.review.packet as packet
    held = "gateway-master-ABCDEFGH123456"
    monkeypatch.setattr(cfg, "LITELLM_KEY", held)
    text = "\n".join("+" + SAMPLES[name] for name in ("nvidia key", "groq key", "github token", "private key block")) + "\n+KEY = " + held
    out = packet.mask_secrets(text)
    assert held not in out and "MIIEow" not in out and BODY not in out and out.count(sm.MASK) >= 4


def test_the_secrets_in_force_are_the_gateway_key_the_bot_token_and_the_webhook_token_but_not_a_path(monkeypatch):
    import rigcore.common.config as cfg
    monkeypatch.setattr(cfg, "LITELLM_KEY", "gateway-key-0123456789")
    monkeypatch.setattr(cfg, "TOKEN", "bot-0123456789:abcdefghij")
    monkeypatch.setattr(cfg, "WEBHOOK_TOKEN", "")
    held = cfg.held_secret_values()
    assert "gateway-key-0123456789" in held and "bot-0123456789:abcdefghij" in held and cfg.DB_RESET_TOKEN not in held


def test_the_panels_last_guard_is_scrub_mask_known_over_the_whole_answer_and_knows_the_secrets_it_holds():
    source = open(os.path.join(DS, "host-scripts", "review-server"), encoding="utf-8").read()
    assert "_scrub.mask_known(text, known_secret_values())" in source          # `_json`: every answer
    assert "_scrub.mask_known(\"%s %s %s -> %s\"" in source                    # `note_action`: every log line
    import rigcore.state.inputs as inputs
    bundle = {"rooms": [{"error": "AuthenticationError: bad key " + SAMPLES["groq key"]}], "n": 1}
    cleaned = inputs.clean_bundle(bundle)
    assert SAMPLES["groq key"] not in json.dumps(cleaned) and cleaned["n"] == 1


def test_the_telegram_door_masks_a_key_in_a_message_before_anything_is_recorded_or_sent(door):
    post = door.install({"ok": True, "result": {"message_id": 5}})
    door.speak("say_conv", text="the room said %s and carried on" % SAMPLES["groq key"])
    sent = post.calls[0][1]
    assert SAMPLES["groq key"] not in json.dumps(sent) and sm.MASK in sent["text"] and sent["text"].endswith("and carried on")


def test_the_telegram_token_in_force_is_masked_even_when_it_has_no_shape(door, monkeypatch):
    import rigcore.common.config as cfg
    monkeypatch.setattr(cfg, "WEBHOOK_TOKEN", "webhook-secret-with-no-shape-1")
    post = door.install({"ok": True, "result": {"message_id": 5}})
    door.speak("say_conv", text="token webhook-secret-with-no-shape-1 leaked")
    assert "webhook-secret-with-no-shape-1" not in json.dumps(post.calls[0][1])


def test_the_bot_token_shape_the_settings_accept_is_the_shape_the_guard_masks():
    token = SAMPLES["telegram bot token"]
    assert re.fullmatch(sm.BOT_TOKEN, token) and sm.mask_text(token) == sm.MASK
    assert not re.fullmatch(sm.BOT_TOKEN, "123456:" + "x" * 20)               # 20 characters passed the settings but not the guard before
    source = open(os.path.join(DS, "rig-core", "rigcore", "panel", "settings.py"), encoding="utf-8").read()
    assert "re.fullmatch(_secretmask.BOT_TOKEN, token)" in source


# ------------------------------------------------------------------------------------------------ rig-notify

def _notify(tmp_path):
    path = os.path.join(DS, "litellm", "rig-notify")
    (tmp_path / "settings.json").write_text("{}")
    return conftest._load_module_from_path(path, "rig_notify_mask", {
        "RIG_NOTIFY_STATE_DIR": str(tmp_path), "RIG_NOTIFY_NOTICES": str(tmp_path / "notices.jsonl"),
        "RIG_NOTIFY_CONF": str(tmp_path / "none"), "RIG_NOTIFY_SETTINGS": str(tmp_path / "settings.json")})


def test_rig_notify_masks_every_outgoing_text_the_record_the_telegram_message_and_the_title(tmp_path, monkeypatch):
    mod = _notify(tmp_path)
    token = "7000000001:" + "Z9y8X7w6V5u4T3s2R1q0P9o8N7m6L5k4J3"
    sent = []
    monkeypatch.setattr(mod, "env_value", lambda name: {"TG_BOT_TOKEN": token, "TG_ALLOWED_CHATS": "1"}.get(name, ""))
    monkeypatch.setattr(mod, "quiet_status", lambda settings=None, now=None: (False, ""))
    monkeypatch.setattr(mod, "send", lambda tok, chat, text, markdown=False, silent=False: sent.append(text) or "")
    text = "unit failed: groq said %s and the nvidia one %s and %s" % (SAMPLES["groq key"], SAMPLES["nvidia key"], token)
    monkeypatch.setattr(sys, "argv", ["rig-notify", "--quiet", "--source", "rig-test", "--kind", "k", "--title", "t " + SAMPLES["google key"], text])
    assert mod.main() == 0
    rows = [json.loads(line) for line in open(tmp_path / "notices.jsonl", encoding="utf-8") if line.strip()]
    for secret in (SAMPLES["groq key"], SAMPLES["nvidia key"], token, SAMPLES["google key"]):
        assert all(secret not in s for s in sent), secret
        assert all(secret not in json.dumps(row) for row in rows), secret
    assert sent and sm.MASK in sent[0] and sent[0].startswith("unit failed: groq said ")


def test_rig_notify_without_the_module_still_tells_and_says_the_text_is_not_masked(tmp_path, monkeypatch):
    mod = _notify(tmp_path)
    monkeypatch.setattr(mod, "secretmask", None)
    out = mod.masked("a notice")
    assert out.endswith("a notice") and "not masked" in out and mod.masked("") == ""


def test_the_host_scripts_that_mask_by_bare_name_have_the_copy_on_their_host():
    registry = json.load(open(os.path.join(DS, "rig-core", "shared-copies.json"), encoding="utf-8"))["secretmask.py"]
    assert registry["source"] == "devtools-stacks/rig-core/rigcore/common/secretmask.py"
    assert {"109", "104", "105", "serv1"} <= set(registry["copies"])
    for host, places in registry["copies"].items():
        assert places and all(p.startswith("/") and p.endswith("/secretmask.py") for p in places), host
    ship = open(os.path.join(ROOT, "rig", "rig-ship"), encoding="utf-8").read()
    for place in ('"/etc/litellm/secretmask.py"', 'LITELLM_LIB_DIR + "/secretmask.py"', '"/usr/local/lib/secretmask.py"'):
        assert place in ship, place


def test_the_shared_copy_is_standard_library_only_and_runs_nothing_at_import():
    import ast
    tree = ast.parse(open(os.path.join(DS, "rig-core", "rigcore", "common", "secretmask.py"), encoding="utf-8").read())
    imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert [(getattr(n, "module", None), [a.name for a in n.names]) for n in imports] == [(None, ["re"])]


@pytest.mark.parametrize("script", ("litellm/rig-notify", "litellm/rig-unit-failed", "host-scripts/rig-failed-units",
                                    "app-host-scripts/app-vendor-guard", "host-scripts/kit-export"))
def test_a_host_script_masks_through_secretmask_and_keeps_no_provider_table(script):
    source = open(os.path.join(DS, *script.split("/")), encoding="utf-8").read()
    assert "import secretmask" in source
    for gone in ("nvapi", "gsk_", "AIza", "ghp_"):
        assert gone not in source, (script, gone)


def test_room_failures_asks_the_table_whether_a_parameter_looks_like_a_key():
    source = open(os.path.join(DS, "host-scripts", "room-failures"), encoding="utf-8").read()
    assert "_secretmask.find(params)" in source and "SECRET_VALUE" not in source


def test_the_redactors_of_the_host_scripts_still_hide_a_key_a_name_and_a_url_by_the_one_table():
    for script in ("litellm/rig-unit-failed", "host-scripts/rig-failed-units"):
        mod = conftest._load_module_from_path(os.path.join(DS, *script.split("/")), "redactor_" + script.split("/")[-1].replace("-", "_"), {})
        out = mod.redact("x api_key=abcdef123456 and %s and %s and token: abcdefgh12345678" % (SAMPLES["nvidia key"], SAMPLES["xai key"]))
        for secret in ("abcdef123456", SAMPLES["nvidia key"], SAMPLES["xai key"], "abcdefgh12345678"):
            assert secret not in out, (script, secret)
        assert out.count("<redacted>") >= 3


def test_the_operator_mcp_server_redacts_through_the_table(ops):
    out = ops.redact({"a": ["see " + SAMPLES["github token"]], "b": SAMPLES["nvidia key"], "n": 3})
    assert SAMPLES["github token"] not in json.dumps(out) and out["n"] == 3 and out["b"] == sm.MASK


# ------------------------------------------------------------------------------------------------ the scans that read a tree

def test_the_tree_scans_carry_the_one_table_as_a_grep_pattern():
    pcre = sm.GREP_PCRE
    assert open(os.path.join(ROOT, "rig", "key-shapes.pcre"), encoding="utf-8").read().strip() == pcre
    for rel in (".github/workflows/checks.yml", "devtools-stacks/host-scripts/rig-carry-tools"):
        assert pcre in open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8").read(), rel
    for rel in ("rig/make-public.sh", "rig/publish-audit.sh", "rig/make-rig.sh"):
        text = open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8").read()
        assert "key-shapes.pcre" in text and "grep -rlE 'sk-" not in text, rel


def test_the_grep_pattern_catches_every_shape_and_none_of_the_ordinary_text():
    compiled = re.compile(sm.GREP_PCRE)
    for name, sample in SAMPLES.items():
        if name != "bearer header":                                       # prose in a source file: the maskers read it, the scans do not
            assert compiled.search("key = " + sample), name
    for text in ORDINARY:
        assert not compiled.search(text), text


def test_no_other_python_or_shell_tool_keeps_its_own_provider_key_table():
    """A new list is the failure this table ended: a file that spells a provider's key prefix and is not on this list reads the table instead."""
    allowed = {
        "devtools-stacks/rig-core/rigcore/common/secretmask.py",          # the table
        "devtools-stacks/host-scripts/rig-carry-tools",                   # the table's grep pattern, held equal above (it runs on serv1 with no repo)
        "devtools-stacks/app-host-scripts/sk-demo.py",                    # which compose values to strip: by name and by entropy; the shape test is one prefix tuple
        "rig/publish-audit.py", "rig/publish-audit-language-directive-rule.py",   # plants a canary per shape and checks the scan finds it
        "rig/key-shapes.pcre", "rig/core-greps",                          # the grep line; and the core's own greps (core-bound, changed in the core)
        "rig/state-backup-apphost.py",                                    # the app host's installer embeds the table's file (rig/state-backup/build.sh; tests hold it equal)
    }
    found = set()
    for top in ("devtools-stacks", "rig"):
        for here, dirs, files in os.walk(os.path.join(ROOT, top)):
            dirs[:] = [d for d in dirs if d not in ("node_modules", "__pycache__", ".git", "applied", "attic")]
            for name in files:
                if name.startswith(".") or name.endswith((".md", ".pyc", ".json", ".tsv")):
                    continue
                path = os.path.join(here, name)
                try:
                    text = open(path, encoding="utf-8").read()
                except (UnicodeDecodeError, OSError):
                    continue
                if re.search(r"AIza|nvapi-|gsk_|ghp_", text):
                    found.add(os.path.relpath(path, ROOT).replace(os.sep, "/"))
    assert found <= allowed, sorted(found - allowed)
