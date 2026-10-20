"""Migration-only shim: rig-autodispatch's own version of `_legacy_panel.py` (design section 4.1). Makes a name still defined in the
`rig-autodispatch` script reachable from a `rigcore.dispatcher` module as `_legacy_dispatcher.<name>`, before that name has itself moved.

A **separate** module, with its own `_BOUND` slot: bridge.py, review-server and rig-autodispatch load in one pytest session routinely, and
a slot shared between them would read whichever script loaded last (all three define names such as `main` and `run`).

`bind(g)` is called once, by the script, right after its own imports, with its `globals()`. `install(module)` is called after the script has
star-imported the dispatcher modules: it makes an attribute set on the script's module (`monkeypatch.setattr(ad, "panel_get", stub)`) reach the
rigcore module the name moved to (`moves.json`) - the same forwarding `review-server` and `bridge.py` carry inline, kept here so the script
stays small.
"""
import sys

PACKAGE = "dispatcher"
_BOUND = None


def bind(g):
    """Record `g` (the script's `globals()`) as where `_legacy_dispatcher.<name>` looks things up. Safe to call again: only the most recent
    binding is read (a test that re-imports the script under a fresh name binds its own, unrelated dict)."""
    global _BOUND
    _BOUND = g


def __getattr__(name):
    if _BOUND is None:
        raise AttributeError(
            "rigcore._legacy_dispatcher.%s: bind() has not run yet - rig-autodispatch must execute "
            "'from rigcore import _legacy_dispatcher; _legacy_dispatcher.bind(globals())' before anything "
            "reads through _legacy_dispatcher" % name)
    try:
        return _BOUND[name]
    except KeyError:
        raise AttributeError(
            "rigcore._legacy_dispatcher has no %r in rig-autodispatch's globals (moved already, or never existed)" % name) from None


def read_moves():
    """The one `moves.json` bridge.py and review-server read, resolved the same way (`realpath` first, so an installed release behind a
    symlink still finds the file beside its package)."""
    import json
    import os
    here = os.path.dirname(os.path.realpath(__file__))
    for base in (here, os.path.dirname(os.path.abspath(__file__))):
        candidate = os.path.abspath(os.path.join(base, "..", "moves.json"))
        if os.path.isfile(candidate):
            try:
                with open(candidate, encoding="utf-8") as handle:
                    return json.load(handle)
            except (OSError, ValueError):
                return {}
    return {}


def owners():
    """`{name: module object}` for every name `moves.json` sent into `rigcore.dispatcher` and whose module is imported now. The module OBJECT, not
    its dotted name: a test may purge `rigcore` from `sys.modules` and import it again, and a patch must reach the module the moved functions
    were imported with, not a second copy of it. Only this package's names: `moves.json` is one file for three scripts, and `ad.STATE = path`
    must never reach the bridge's `STATE`."""
    found = {}
    for name, target in read_moves().items():
        if target.startswith(PACKAGE + "."):
            module = sys.modules.get("rigcore." + target)
            if module is not None:
                found[name] = module
    return found


def install(module):
    """Forward an attribute set on `module` (the script) to the rigcore module that owns the name (`owners`)."""
    held = owners()
    base = type(module)

    class _Forwarding(base):
        def __setattr__(self, name, value):
            base.__setattr__(self, name, value)
            owner = held.get(name)
            if owner is not None:
                owner.__dict__[name] = value

    module.__class__ = _Forwarding
