"""F8 of docs/research/2026-10-22-decisions-without-one-owner-audit.md: "was a room's end an infra fault" had three vocabularies
(`infra_fault.py` INFRA_CODES/INFRA_MARKERS, `room-failures`' own copy, `scrub.fail_kind`), so a 502 or an "overloaded" end was infra
for the breaker and not for the digest, and a step-limit end whose text said "(504)" read as a gateway timeout.

One corpus of real error texts (the room ends measured on the rig, 2026-09-28 .. 2026-10-22; the same texts the older tests quote) goes
through EVERY reader and each must say the same: `scrub.fail_kind` (the code table), `infraend.infra_error` (the one decision), the
breaker/resume/credit reader `infra_fault.classify`, the digest's `room-failures._matches_infra`, the ladder's `infraend.mostly_llm_errors`,
and `roomerrors.summarise`.
"""
import importlib.util
import os

import conftest

from rigcore.common import infraend, roomerrors, scrub, stale

# (code, detail, fail_kind, is_infra): one real room end per row.
CORPUS = [
    ("LLMServiceUnavailableError", "litellm.InternalServerError: Litellm_proxyException - Connection error.", "provider_down", True),
    ("LLMServiceUnavailableError", 'litellm.ServiceUnavailableError: 503 {"error": {"message": "This model is currently experiencing high demand. '
                                  'Spikes in demand are usually temporary. Please try again later."}}', "provider_down", True),
    ("LLMServiceUnavailableError", "litellm.MidStreamFallbackError: litellm.APIConnectionError: APIConnectionError: OpenAIException - Timeout on reading data from socket",
     "timeout", True),
    ("LLMServiceUnavailableError", "litellm.MidStreamFallbackError: moving to the fallbacks", "provider_down", True),
    ("SomeOtherCode", "litellm.APIConnectionError: OpenAIException - closed", "provider_down", True),
    ("LLMRateLimitError", 'litellm.RateLimitError: 429 {"error": {"message": "You exceeded your current quota, please check your plan and billing details."}}',
     "quota", True),
    ("LLMRateLimitError", "litellm.RateLimitError: 429 quota exceeded", "quota", True),
    ("LLMRateLimitError", "429 Too Many Requests", "rate_limit", True),
    ("LLMTimeoutError", "Request timed out", "timeout", True),
    ("LLMTimeoutError", "litellm.Timeout: Request timed out.", "timeout", True),
    ("LLMAuthenticationError", "litellm.AuthenticationError: Invalid proxy server token passed", "auth", True),
    ("LLMNotFoundError", 'litellm.NotFoundError: 404 "Received Model Group=reasoning ... Nvidia_nimException 404"', "model", True),
    ("LLMBadRequestError", "litellm.BadRequestError: Invalid model name passed in model=reasoning", "model", True),
    ("NoCondensationAvailableException", "Summarization LLM call failed: litellm.APIConnectionError", "provider_down", True),
    ("NoCondensationAvailableException", "Summarization LLM call failed: no key", "provider_down", True),
    ("LLMServiceUnavailableError", "HTTP 502: Bad Gateway", "provider_down", True),
    ("LLMServiceUnavailableError", "504 Gateway Time-out", "timeout", True),
    ("LLMServiceUnavailableError", '503 {"error":{"message":"Service temporarily overloaded","type":"Service Unavailable"}}', "provider_down", True),
    ("LLMServiceUnavailableError", "500 Service temporarily overloaded", "provider_down", True),
    ("LLMInternalServerError", "litellm.InternalServerError: InternalServerError: OpenAIException", "provider_down", True),
    # not the lane's or the gateway's fault
    ("MaxIterationsReached", "Agent reached maximum iterations limit (300).", "max_steps", False),
    ("MaxIterationsReached", "Agent reached maximum iterations limit (504).", "max_steps", False),      # the number is not an HTTP status
    ("MaxIterationsReached", "Agent reached maximum iterations limit (500).", "max_steps", False),
    ("LLMBadRequestError", "litellm.BadRequestError: 400 context length exceeded", "bad_request", False),
    ("SomeOtherCode", "the tests failed", "other", False),
    ("ConversationNotFound", "Conversation 0f9df87c not found", "other", False),                          # a canvas 404 names no model
]


def _infra_fault_module():
    spec = importlib.util.spec_from_file_location("infra_fault_one_vocabulary", conftest.INFRA_FAULT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _room_failures_module():
    return conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "room-failures"), "room_failures_one_vocabulary", {})


def _event(code, detail):
    return {"kind": "ConversationErrorEvent", "code": code, "detail": detail, "timestamp": "2026-10-22T08:30:00Z"}


def test_the_code_table_gives_every_real_text_its_kind():
    for code, detail, kind, _infra in CORPUS:
        assert scrub.fail_kind("%s %s" % (code, detail)) == kind, (code, detail)
        assert infraend.error_kind(code, detail) == kind, (code, detail)


def test_every_reader_of_a_rooms_end_says_the_same_about_every_text():
    infra_fault, failures = _infra_fault_module(), _room_failures_module()
    for code, detail, kind, infra in CORPUS:
        event = _event(code, detail)
        assert infraend.infra_error(code, detail) == (infra, kind), (code, detail)
        assert infra_fault.classify(event)[0] is infra, ("breaker/resume/credit", code, detail)
        assert failures._matches_infra(code, detail) is infra, ("digest", code, detail)
        assert infraend.mostly_llm_errors([event] * infraend.MIN_INFRA_ERRORS)[0] is infra, ("ladder", code, detail)
        assert roomerrors.summarise([event])["fail_kinds"] == {kind: 1}, ("record of the whole room", code, detail)


def test_no_reader_keeps_a_vocabulary_of_its_own():
    for path in (conftest.INFRA_FAULT_PATH, os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "room-failures")):
        with open(path, encoding="utf-8") as fh:
            source = fh.read()
        assert "INFRA_CODES" not in source and "INFRA_MARKERS" not in source, path
    assert not hasattr(_infra_fault_module(), "INFRA_MARKERS")
    assert not hasattr(_room_failures_module(), "INFRA_CODES")


def test_what_passes_by_itself_is_one_list_of_the_infra_kinds():
    assert stale.TRANSIENT_KINDS is infraend.TRANSIENT_KINDS
    assert set(infraend.TRANSIENT_KINDS) < set(infraend.INFRA_KINDS)
    for code, detail, kind, infra in CORPUS:
        if kind in infraend.TRANSIENT_KINDS:
            assert infra, (code, detail)


def test_the_step_limit_is_read_the_same_everywhere():
    for code, detail in (("MaxIterationsReached", ""), ("", "Agent reached maximum iterations limit (300)."), ("X", "maximum iterations limit (504)")):
        assert scrub.hit_step_limit(code, detail), (code, detail)
    for code, detail in (("LLMServiceUnavailableError", "503"), ("", ""), (None, None), ("LLMTimeoutError", "Request timed out")):
        assert not scrub.hit_step_limit(code, detail), (code, detail)
    from rigcore import room
    chronological = [{"kind": "ActionEvent"}, _event("MaxIterationsReached", "Agent reached maximum iterations limit (300).")]
    assert room.max_steps_stop(chronological) is True
    assert room.max_steps_stop(chronological + [{"kind": "ActionEvent"}]) is False
    assert room.max_steps_stop([_event("LLMServiceUnavailableError", "503")]) is False


def test_a_gone_model_is_the_lane_fault_and_the_same_shape_in_both_readers():
    infra_fault = _infra_fault_module()
    gone = _event("LLMNotFoundError", 'litellm.NotFoundError: 404 "Received Model Group=reasoning ... Nvidia_nimException 404"')
    assert infra_fault.lane_fault(gone) == "gone" and infra_fault.classify(gone)[0] is True
    assert infra_fault.lane_of_fault(gone) == "reasoning"
    assert infra_fault.GONE_RE is infra_fault._scrub.MODEL_GONE and infra_fault.GONE_RE.pattern == scrub.MODEL_GONE.pattern
