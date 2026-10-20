"""Migration-only shim: review-server's own version of `_legacy.py` (design section 4.1;
rig-core-2026-09-29-the-move-tool-refuses-any-source-file-but-bridge-py). Makes a name still defined
in `review-server` reachable from a `rigcore` module as `_legacy_panel.<name>`, before that name has
itself moved.

A **separate** module from `_legacy.py`, with its own, independent `_BOUND` slot - not a second
caller of `_legacy.bind()`. `bridge.py` and `review-server` load in the same pytest session routinely
(`tests/conftest.py`'s `load_bridge()` and `load_review_server()` are both called from one test file,
e.g. `tests/test_a_note_sent_to_a_superseded_attempt.py`); a single shared slot would silently rebind
to whichever of the two loaded last, and a moved review-server function reading `_legacy.<name>`
after that would resolve against *bridge.py's* globals instead of review-server's own - wrong, and
not even loud about it, since both files define plenty of same-named things (`cached`, `tag_fit`,
`known_projects`, ...).

`bind(g)` is called exactly once, by `review-server` itself, right after its own imports - see that
file's own comment beside the call for why this has to be `globals()` and not
`sys.modules[__name__].__dict__` (identical reasoning to `_legacy.py`'s own docstring).
"""
_BOUND = None


def bind(g):
    """Record `g` (review-server's own `globals()`) as where `_legacy_panel.<name>` looks things up.
    Safe to call more than once (a test that re-imports review-server under a fresh name calls this
    again for its own, unrelated dict) - only the most recent binding is ever read from."""
    global _BOUND
    _BOUND = g


def __getattr__(name):
    if _BOUND is None:
        raise AttributeError(
            "rigcore._legacy_panel.%s: bind() has not run yet - review-server must execute "
            "'from rigcore import _legacy_panel; _legacy_panel.bind(globals())' before anything "
            "reads through _legacy_panel" % name)
    try:
        return _BOUND[name]
    except KeyError:
        raise AttributeError(
            "rigcore._legacy_panel has no %r in review-server's globals (moved already, or never "
            "existed)" % name) from None
