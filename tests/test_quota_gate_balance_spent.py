"""A refusal that says the account's balance is spent takes the whole provider out, not one model for minutes.

Measured 2026-10-06: ModelScope answered every model `429 {"message": "insufficient balance"}`. As an ordinary 429 it held
one model for 4-8 minutes at a time, and in between the provider headed five lanes again, so every request met it first.
"""
import asyncio

from test_quota_gate import CF, NIM, NOW, _gate

CF_PARAMS = CF["litellm_params"]


def test_a_balance_refusal_names_the_provider_by_its_endpoint_and_a_plain_429_does_not(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    got = module.learn_balance(CF_PARAMS, '429 Too Many Requests {"error":{"message":"insufficient balance"}}', NOW)
    assert got and got[1] == NOW + module.RECHECK_HOURS * 3600
    assert got[0] == module.provider_of(CF)[0]
    for text in ("429 Too Many Requests", "rate limit exceeded, retry after 20 s", ""):
        assert module.learn_balance(CF_PARAMS, text, NOW) is None, text


def test_after_a_balance_refusal_every_model_of_that_provider_leaves_the_lists_and_others_stay(tmp_path, monkeypatch):
    module = _gate(tmp_path, monkeypatch)
    handler = module.QuotaGate()
    kwargs = {"model": CF_PARAMS["model"], "litellm_params": dict(CF_PARAMS),
              "exception": 'litellm.RateLimitError: 429 {"error":{"message":"insufficient balance"}}'}
    asyncio.run(handler.async_log_failure_event(kwargs, None, 0, 0))
    left = asyncio.run(handler.async_filter_deployments("code", [CF, NIM], None))
    assert left == [NIM]
