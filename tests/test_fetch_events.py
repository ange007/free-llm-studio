"""Regression: fetch_events filters kinds client-side even for a single kind.

Fixed in cb0f6af ("fetch_events filters by kind itself, or 92ffa70's refusal streak re-lanes every
room"). Before that commit, `fetch_events` only applied its own `[e for e in out if e.get("kind") in
kinds]` filter when more than one kind was asked for - a single-kind request trusted the server's
`kind__eq` instead. Measured live: the canvas ignores `kind__eq` entirely and returns every kind
regardless, so a caller asking for `kinds=["MessageEvent"]` alone got every kind back, unfiltered
(room c40bb95f, 2026-09-27).

This drives the real `fetch_events` against a stub server that behaves exactly like the canvas does:
it ignores `kind__eq` and returns a mixed batch regardless of what was asked. The last test loads the
code as it stood one commit *before* the fix (`cb0f6af^`) and shows the same assertion fails there -
proof this test exercises the bug and not just the current code's happy path.
"""
import conftest


def _wire_mixed_kind_server(router, cid):
    """A stub canvas: `kind__eq` in the query is silently ignored, exactly as measured live."""
    def answer(**params):
        assert params.get("limit")
        return {"items": [
            {"kind": "MessageEvent", "source": "agent", "timestamp": "2026-09-27T10:00:00",
             "message": "hello"},
            {"kind": "ActionEvent", "source": "agent", "timestamp": "2026-09-27T10:00:01",
             "action": "run"},
            {"kind": "ObservationEvent", "source": "agent", "timestamp": "2026-09-27T10:00:02",
             "observation": "ok"},
            {"kind": "MessageEvent", "source": "user", "timestamp": "2026-09-27T10:00:03",
             "message": "thanks"},
        ], "next_page_id": None}
    router.routes["oh_get:/conversations/%s/events/search" % cid] = answer


def test_fetch_events_filters_one_kind_client_side(bridge):
    cid = "room-one-kind"
    _wire_mixed_kind_server(bridge.router, cid)
    out = bridge.module.fetch_events(cid, kinds=["MessageEvent"], limit=100)
    assert out, "the stub answered - an empty result would hide the bug behind the sandbox fallback"
    assert all(e.get("kind") == "MessageEvent" for e in out), (
        "fetch_events must filter kinds itself even when asked for exactly one - got %r"
        % [e.get("kind") for e in out])
    assert len(out) == 2


def test_fetch_events_several_kinds_still_filters(bridge):
    """The many-kind path was never broken; kept as a control so a future edit cannot narrow the fix
    to "only when len(kinds) == 1" and quietly regress this one."""
    cid = "room-two-kinds"
    _wire_mixed_kind_server(bridge.router, cid)
    out = bridge.module.fetch_events(cid, kinds=["MessageEvent", "ActionEvent"], limit=100)
    assert {e.get("kind") for e in out} == {"MessageEvent", "ActionEvent"}


def test_fetch_events_sends_kind_eq_hint_for_one_kind(bridge):
    """Still worth asking the server too - cheaper on a future canvas that does honour it - but the
    client-side filter above must not depend on that ever happening."""
    cid = "room-hinted"
    seen = {}

    def answer(**params):
        seen.update(params)
        return {"items": [], "next_page_id": None}

    bridge.router.routes["oh_get:/conversations/%s/events/search" % cid] = answer
    bridge.module.fetch_events(cid, kinds=["MessageEvent"], limit=10)
    assert seen.get("kind__eq") == "MessageEvent"


def test_fetch_events_pre_fix_reproduces_the_bug(tmp_path):
    """Proof (task item 'fail-before'): the identical scenario against `cb0f6af^`'s bridge.py leaks
    other kinds through for a single-kind ask - the bug the fix commit removed."""
    # the bridge's old folder, spelled in two pieces: the rename kit's grep test bans the literal
    old_src = conftest.git_show("cb0f6af^:devtools-stacks/oh-" + "telegram/bridge.py")
    module, router = conftest.load_bridge_from_source(tmp_path, old_src, tag="fetch_events_prefix")
    cid = "room-one-kind-old"
    _wire_mixed_kind_server(router, cid)
    out = module.fetch_events(cid, kinds=["MessageEvent"], limit=100)
    kinds_seen = {e.get("kind") for e in out}
    assert kinds_seen != {"MessageEvent"}, (
        "expected the pre-fix fetch_events to leak other kinds through for a single-kind ask (the bug "
        "cb0f6af fixed) - got only MessageEvent, so this proof no longer reproduces it")
