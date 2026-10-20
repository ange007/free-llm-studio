"""`rigcore.common.scrub`: raw provider text never reaches a page. A litellm exception carries the key it was called with
(live review 1, defect N7); these cases use FAKE keys of the real shapes and check none survives."""
import conftest  # noqa: F401
from rigcore.common import scrub as sc

FAKES = ["sk-FAKEFAKEFAKEFAKEFAKE1234", "nvapi-FAKEFAKEFAKEFAKEFAKE1234", "AIzaSyFAKEFAKEFAKEFAKEFAKE12345", "gsk_FAKEFAKEFAKEFAKE1234",
         "sk-...ab12", "xai-FAKEFAKEFAKE1234", "hf_FAKEFAKEFAKEFAKE1234", "FAKEFAKEFAKE1234FAKEFAKEFAKE1234FAKE"]


def test_no_key_shaped_string_survives_whatever_it_stands_next_to():
    for fake in FAKES:
        raw = "litellm.AuthenticationError: Invalid proxy server token passed. Received API Key = %s, Authorization: Bearer %s." % (fake, fake)
        out = sc.scrub(raw)
        assert fake not in out and "FAKEFAKE" not in out and sc.MASK in out, (fake, out)


def test_named_secrets_and_bearer_headers_lose_their_value_and_keep_their_name():
    out = sc.scrub("api_key=abcd1234efgh and password: hunter22 and Bearer abcdef123456")
    assert "abcd1234" not in out and "hunter22" not in out and "abcdef123456" not in out
    assert out.count(sc.MASK) == 3 and "api_key" in out


def test_ordinary_text_and_task_ids_are_left_alone():
    text = "rig-panel-2026-10-04-the-provider-card-body-works-on-a-phone: room 9a721b11 ran 300 steps, risk-level high"
    assert sc.scrub(text) == text


def test_clip_cuts_at_a_word_or_a_sentence_and_marks_the_cut():
    text = "Перше речення тут. " + "слово " * 60
    out = sc.clip(text, 100)
    assert out.endswith("…") and len(out) <= 101 and out.startswith("Перше речення тут")
    assert sc.clip("short", 100) == "short" and sc.scrub("x " * 400, 50).endswith("…")


def test_a_raw_error_becomes_one_kind_and_the_order_of_the_rules_holds():
    cases = {"AuthenticationError: Invalid proxy server token passed": "auth",
             "429 Too Many Requests": "rate_limit", "RateLimitError: rate limit reached": "rate_limit",
             "429 You exceeded your current quota": "quota", "litellm.Timeout: Request timed out": "timeout",
             "BadRequestError 400: context length exceeded": "bad_request",
             "ServiceUnavailableError 503": "provider_down", "APIConnectionError: connection reset": "provider_down",
             "something odd": "other", "": "other",
             "Agent reached maximum iterations limit (500).": "max_steps",
             "Agent reached maximum iterations limit (400).": "max_steps"}
    for raw, kind in cases.items():
        assert sc.fail_kind(raw) == kind, raw


def test_error_is_a_kind_and_scrubbed_text_and_none_when_there_is_no_failure():
    out = sc.error("401 Unauthorized, Authorization: Bearer %s" % FAKES[0])
    assert out["kind"] == "auth" and FAKES[0] not in out["raw"] and sc.error("") is None and sc.error(None) is None
