"""Migration-only shim: makes a name still defined in `bridge.py` reachable from a `rigcore` module as
`_legacy.<name>`, before that name has itself moved. Deleted in step 18, once every name has moved and
`bridge.py` is a thin entry point (design section 4.1, 4.2).

`bind(g)` is called exactly once, by `bridge.py` itself, right after its own imports:

    from rigcore import _legacy
    _legacy.bind(globals())

`g` is `bridge.py`'s own `globals()` - the live dict Python already uses to hold every module-level
name, not a copy and not `sys.modules[__name__].__dict__` (same object in the common case, but this
works identically whether `bridge.py` is `__main__`, a test's throwaway `bridge_test_N` module, or
`goal-watch.py`'s own unregistered `SourceFileLoader` load of `/app/bridge.py`, which never touches
`sys.modules` at all - see the module's own docstring for why that load has to stay unregistered).
Because `globals()` is the *same* dict bridge.py keeps adding to as it runs, `bind()` can be called
before the rest of the file has executed: `_legacy.<name>` still resolves once bridge.py finishes
defining `name`, and reflects any later rebind (a test's `module.foo = stub`) the same way.

A read before `bind()` has run, or of a name `bind()`'s dict does not have, raises `AttributeError` -
never `None` and never a silent stale value - so a step that moves the *last* reader of a name and
forgets to also move the writer fails loudly, at the read, rather than shipping a `None`.
"""
_BOUND = None


def bind(g):
    """Record `g` (bridge.py's `globals()`) as where `_legacy.<name>` looks things up. Safe to call
    more than once (a test that re-imports bridge.py under a fresh name calls this again for its own,
    unrelated dict) - only the most recent binding is ever read from."""
    global _BOUND
    _BOUND = g


def __getattr__(name):
    if _BOUND is None:
        raise AttributeError(
            "rigcore._legacy.%s: bind() has not run yet - bridge.py must execute "
            "'from rigcore import _legacy; _legacy.bind(globals())' before anything reads "
            "through _legacy" % name)
    try:
        return _BOUND[name]
    except KeyError:
        raise AttributeError(
            "rigcore._legacy has no %r in bridge.py's globals (moved already, or never existed)"
            % name) from None


def lookup(name):
    """bridge.py's own global `name`, by name. `_legacy.<name>` cannot reach `bind`: this module defines a
    `bind` of its own (above), so the attribute is found here and `__getattr__` never runs."""
    if _BOUND is None:
        raise AttributeError("rigcore._legacy.lookup(%r): bind() has not run yet" % name)
    try:
        return _BOUND[name]
    except KeyError:
        raise AttributeError("rigcore._legacy has no %r in bridge.py's globals" % name) from None
