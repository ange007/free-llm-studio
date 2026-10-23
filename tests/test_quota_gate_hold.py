"""The hold of a model that answered 429 (rig-model-2026-10-04-gateway-quota-gate-holds-a-throttled-pool-if-429s-return):
inside quota_gate, per (key env var NAME, upstream model), 60 s doubling to 15 min while the 429s continue, reset by a
success, read by lane_wait through spent_now / provider_of / keep. Tier 1: the real quota_gate.py, no gateway.
The tier 1b half (real litellm, real lane_wait) is tests/test_gateway_no_stall_router.py."""
import asyncio

from test_quota_gate import NIM, NOW, _dep, _gate


class _Err429(Exception):
    status_code = 429


def _nim(model, key="k-test-1"):
    return _dep("nvidia_nim/" + model, api_key=key)


GLM = _nim("z-ai/glm-5.3")
KIMI = _nim("moonshotai/kimi-k3")
GLM_OTHER_KEY = _nim("z-ai/glm-5.3", key="k-test-2")
GLM_POOL = ("NVIDIA_NIM_API_KEY", "z-ai/glm-5.3")


def _failed(handler, model="z-ai/glm-5.3", key="k-test-1", error=None, provider="nvidia_nim"):
    kwargs = {"model": model, "api_key": key, "exception": error or _Err429("429 too many"),
              "litellm_params": {"custom_llm_provider": provider}}
    asyncio.run(handler.async_log_failure_event(kwargs, None, 0, 0))


def _ok(handler, model="z-ai/glm-5.3", key="k-test-1"):
    kwargs = {"model": model, "api_key": key, "litellm_params": {"custom_llm_provider": "nvidia_nim"}}
    asyncio.run(handler.async_log_success_event(kwargs, None, 0, 0))


def _env(monkeypatch):
    monkeypatch.setenv("NVIDIA_NIM_API_KEY", "k-test-1")
    monkeypatch.setenv("NIM_SECOND_API_KEY", "k-test-2")


def _held(handler, deployments):
    return asyncio.run(handler.async_filter_deployments("code", list(deployments), None))


def test_a_429_holds_that_model_for_sixty_seconds_in_every_lane_and_it_expires(tmp_path, monkeypatch):
    _env(monkeypatch)
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    assert _held(handler, [GLM, KIMI]) == [GLM, KIMI]
    _failed(handler)
    assert _held(handler, [GLM, KIMI]) == [KIMI], "the throttled model is skipped, its neighbour is not"
    assert _held(handler, [GLM, GLM, KIMI]) == [KIMI], "every deployment of the model, whichever lane it is in"
    module._clock["now"] = NOW + 59
    assert _held(handler, [GLM, KIMI]) == [KIMI]
    module._clock["now"] = NOW + 61
    assert _held(handler, [GLM, KIMI]) == [GLM, KIMI], "the hold ended on its own"


def test_learning_from_a_429_writes_its_files_off_the_event_loop(tmp_path, monkeypatch):
    import threading
    _env(monkeypatch)
    module = _gate(tmp_path, monkeypatch)
    seen = {}
    real = module.publish_holds

    def spy(*args, **kwargs):
        seen["writer"] = threading.get_ident()
        return real(*args, **kwargs)

    monkeypatch.setattr(module, "publish_holds", spy)

    async def run():
        seen["loop"] = threading.get_ident()
        kwargs = {"model": "z-ai/glm-5.3", "api_key": "k-test-1", "exception": _Err429("429 too many"),
                  "litellm_params": {"custom_llm_provider": "nvidia_nim"}}
        await module.QuotaGate().async_log_failure_event(kwargs, None, 0, 0)

    asyncio.run(run())
    assert seen["writer"] != seen["loop"], "the lock waits and the fsync are in a worker thread, not the request loop"


def test_the_hold_is_per_key_and_model_never_the_whole_provider(tmp_path, monkeypatch):
    _env(monkeypatch)
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    _failed(handler)
    assert _held(handler, [GLM, GLM_OTHER_KEY, KIMI, NIM]) == [GLM_OTHER_KEY, KIMI, NIM]
    assert list(module.HOLDS) == [GLM_POOL], "the key's NAME, never its value"


def test_only_a_429_holds_whatever_the_provider(tmp_path, monkeypatch):
    _env(monkeypatch)
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    _failed(handler, error=RuntimeError("500 boom"))
    _failed(handler, model="codestral-2508", provider="mistral", error=RuntimeError("500 boom"))
    assert not module.HOLDS
    _failed(handler)
    _failed(handler, model="codestral-2508", provider="mistral")
    assert sorted(module.HOLDS) == [("NVIDIA_NIM_API_KEY", "codestral-2508"), GLM_POOL], "a Mistral 429 holds its model too"


def test_the_hold_doubles_while_429s_continue_up_to_fifteen_minutes(tmp_path, monkeypatch):
    _env(monkeypatch)
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    steps = []
    for _ in range(7):
        _failed(handler)
        until, step = module.HOLDS[GLM_POOL]
        steps.append(int(step))
        module._clock["now"] = until + 1                       # the hold ended, the probe call is 429 again
    assert steps == [60, 120, 240, 480, 900, 900, 900]


def test_a_429_that_was_already_in_flight_does_not_grow_the_hold(tmp_path, monkeypatch, capsys):
    _env(monkeypatch)
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    for _ in range(10):
        _failed(handler)
    assert int(module.HOLDS[GLM_POOL][1]) == 60
    said = [line for line in capsys.readouterr().out.splitlines() if line.startswith("quota_gate: hold")]
    assert len(said) == 1 and "NVIDIA_NIM_API_KEY z-ai/glm-5.3 for 60 s" in said[0], said
    assert "k-test-1" not in "".join(said)


def test_a_success_resets_the_hold_and_the_next_429_starts_at_sixty(tmp_path, monkeypatch, capsys):
    _env(monkeypatch)
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    _failed(handler)
    module._clock["now"] = NOW + 61
    _failed(handler)
    assert int(module.HOLDS[GLM_POOL][1]) == 120
    _ok(handler)
    assert not module.HOLDS and _held(handler, [GLM]) == [GLM]
    _failed(handler)
    assert int(module.HOLDS[GLM_POOL][1]) == 60
    said = [line for line in capsys.readouterr().out.splitlines() if line.startswith("quota_gate: hold")]
    assert [("released" in line) for line in said] == [False, False, True, False], said


def test_a_quiet_spell_after_a_hold_forgets_it(tmp_path, monkeypatch):
    _env(monkeypatch)
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    _failed(handler)
    module._clock["now"] = NOW + 61
    _failed(handler)                                            # 120 s, ending at NOW + 181
    module._clock["now"] = NOW + 181 + 121                      # a whole step with no 429 and no success
    _failed(handler)
    assert int(module.HOLDS[GLM_POOL][1]) == 60


def test_lane_wait_reads_a_hold_as_a_return_time_through_spent_now_and_keep(tmp_path, monkeypatch):
    _env(monkeypatch)
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    _failed(handler)
    none = str(tmp_path / "none")
    spent = module.spent_now(NOW + 1, policy=none)
    provider, _free = module.provider_of(GLM)
    assert not module.keep(GLM, spent) and spent[provider][0] == NOW + 60
    assert module.keep(KIMI, spent) and module.provider_of(KIMI)[0] == "nvidia_nim"
    assert not any(label.startswith("hold ") for label in module.spent_now(NOW + 61, policy=none))


# ---- every provider's 429 holds its (key, model); the body's own end is the hold (live bodies, 2026-10-04) ----

def _gemini_body(quota_id, metric, delay, model="gemini-3.6-flash"):
    """The shape the gateway journal shows for a Gemini 429 (litellm wraps it as `geminiException - {...}`)."""
    return ('litellm.RateLimitError: geminiException - {"error": {"code": 429, "message": "You exceeded your current quota. '
            '* Quota exceeded for metric: generativelanguage.googleapis.com/%s, limit: 20, model: %s\nPlease retry in 59s.", '
            '"status": "RESOURCE_EXHAUSTED", "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", '
            '"violations": [{"quotaMetric": "generativelanguage.googleapis.com/%s", "quotaId": "%s", '
            '"quotaDimensions": {"location": "global", "model": "%s"}, "quotaValue": "20"}]}, '
            '{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "%s"}]}}'
            % (metric, model, metric, quota_id, model, delay))


PER_MINUTE = _gemini_body("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "generate_content_free_tier_requests", "32s")
PER_MINUTE_LONG = _gemini_body("GenerateContentInputTokensPerModelPerMinute-FreeTier",
                               "generate_content_free_tier_input_token_count", "2400s")
PER_DAY = _gemini_body("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "generate_content_free_tier_requests", "39082s")
PER_DAY_NO_DELAY = PER_DAY.replace(', {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "39082s"}', "")
PACIFIC_MIDNIGHT = 1791097200                                    # 2026-10-04 00:00 PDT = 07:00 UTC


def test_gemini_retry_delay_is_the_hold_of_a_per_minute_quota_capped_at_fifteen_minutes(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    assert module.hold_hint("gemini", PER_MINUTE, {}, NOW) == NOW + 32
    assert module.hold_hint("gemini", PER_MINUTE_LONG, {}, NOW) == NOW + 900, "capped"
    zero = _gemini_body("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "m", "0s")
    assert module.hold_hint("gemini", zero, {}, NOW) == NOW, "a zero delay is a hint too (the hold lasts a second)"
    assert module.hold_hint("gemini", "429 too many", {}, NOW) is None


def test_a_gemini_per_day_quota_holds_until_the_reset_not_for_a_minute(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    assert module.hold_hint("gemini", PER_DAY, {}, NOW) == NOW + 39082, "the body's own reset, past the 15 min cap"
    assert module.hold_hint("gemini", PER_DAY_NO_DELAY, {}, NOW) == PACIFIC_MIDNIGHT, "no delay: the next midnight Pacific"
    assert module.hold_hint("gemini", PER_DAY.replace("39082s", "900000s"), {}, NOW) == NOW + module.HOLD_DAY_MAX
    assert module.hold_hint("gemini", PER_DAY_NO_DELAY, {}, PACIFIC_MIDNIGHT - 1) == PACIFIC_MIDNIGHT
    assert module.hold_hint("gemini", PER_DAY_NO_DELAY, {}, PACIFIC_MIDNIGHT) == PACIFIC_MIDNIGHT + 86400
    assert module.day_window.window_in(None, NOW)[1] == 1791072000, "a provider with no zone: its day is the UTC day"


def test_a_zone_without_a_tz_database_is_the_utc_day_never_a_crash_and_never_a_zone_of_the_gates_own(tmp_path, monkeypatch):
    """The gate used to carry a fixed PDT offset for the one provider it knew (`PACIFIC_FALLBACK`); the day is now `day_window`'s alone,
    and a zone it cannot read is the UTC day (core 29e98c7: the gate names no provider's zone)."""
    module = _gate(tmp_path, monkeypatch)
    monkeypatch.setitem(__import__("sys").modules, "zoneinfo", None)         # `import zoneinfo` now fails
    assert module.day_window.window_in("America/Los_Angeles", NOW)[1] == module.day_window.window_in(None, NOW)[1] == 1791072000
    assert not hasattr(module, "PACIFIC_FALLBACK")


def test_the_gemini_429_holds_that_model_only_and_a_per_day_one_outlasts_a_per_minute_one(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", "k-test-g")
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    flash = _dep("gemini/gemini-3.6-flash", api_key="k-test-g")
    lite = _dep("gemini/gemini-3.1-flash-lite", api_key="k-test-g")
    pool = ("GEMINI_API_KEY", "gemini-3.6-flash")
    _failed(handler, model="gemini-3.6-flash", key="k-test-g", provider="gemini", error=_Err429(PER_MINUTE))
    assert module.HOLDS[pool][0] == NOW + 32
    assert _held(handler, [flash, lite]) == [lite], "the neighbour model on the same key is not held"
    _failed(handler, model="gemini-3.6-flash", key="k-test-g", provider="gemini", error=_Err429(PER_MINUTE))
    assert capsys.readouterr().out.count("quota_gate: hold ") == 1, "the same 429 again, in flight: no second line"
    _failed(handler, model="gemini-3.6-flash", key="k-test-g", provider="gemini", error=_Err429(PER_DAY))
    assert module.HOLDS[pool][0] == NOW + 39082, "the longer hint replaces the shorter"
    module._clock["now"] = NOW + 3600
    assert _held(handler, [flash, lite]) == [lite]
    out = capsys.readouterr().out
    assert "for 39082 s until 2026-10-04 09:44:42 UTC (429, as the 429 said)" in out and "k-test-g" not in out


def test_other_providers_429s_are_held_per_pool_too_and_their_hints_are_read(tmp_path, monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "k-test-m")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k-test-o")
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    mistral = '{"object":"error","message":"Rate limit exceeded","type":"rate_limited","code":"1300","raw_status_code":429}'
    _failed(handler, model="codestral-2508", key="k-test-m", provider="mistral", error=_Err429(mistral))
    assert module.HOLDS[("MISTRAL_API_KEY", "codestral-2508")][0] == NOW + 60, "no hint: the 60 s start"
    body = ('{"error":{"message":"Rate limit exceeded: free-models-per-min. ","code":429,"metadata":{"headers":'
            '{"X-RateLimit-Reset":"%d"}}}}' % ((NOW + 40) * 1000))
    _failed(handler, model="qwen/qwen3-coder:free", key="k-test-o", provider="openrouter", error=_Err429(body))
    assert module.HOLDS[("OPENROUTER_API_KEY", "qwen/qwen3-coder:free")][0] == NOW + 40
    error = _Err429("429 too many")
    error.litellm_response_headers = {"retry-after": "17"}       # where litellm 1.99.0 keeps the upstream's headers
    _failed(handler, model="llama-4", key="k-test-m", provider="groq", error=error)
    assert module.HOLDS[("MISTRAL_API_KEY", "llama-4")][0] == NOW + 17, "a Retry-After header, whatever the provider"


def test_the_pool_is_the_same_from_a_deployment_and_from_a_failure_event(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    for provider, model, bare in (("gemini", "gemini/gemini-3.6-flash", "gemini-3.6-flash"),
                                  ("nvidia_nim", "nvidia_nim/z-ai/glm-5.3", "z-ai/glm-5.3"),
                                  ("mistral", "mistral/codestral-2508", "codestral-2508"),
                                  ("openrouter", "openrouter/qwen/qwen3-coder:free", "qwen/qwen3-coder:free")):
        assert module.pool_of(provider, model, "k")[1] == module.pool_of(provider, bare, "k")[1] == bare, model
    assert not hasattr(module, "HOLD_PROVIDERS"), "no provider list: every 429 holds"
