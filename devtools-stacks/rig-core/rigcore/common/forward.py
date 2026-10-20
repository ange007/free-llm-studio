"""`rigcore.common.forward` - lets a host script keep its names while its code lives in rigcore modules.

A script that moved its functions into a package and star-imports them back (`from rigcore.audit.judge import *`) holds a COPY of each name. A test (or a one-off run)
that sets `script.judge_room = stub` changes the copy, and the module that calls `judge_room` never sees it. `install` makes a name set on the script reach the module
that owns it: after it, `setattr(script, name, value)` also writes `value` into that module's globals, so a stub reaches every caller exactly as it did while the
function lived in the script. `bridge.py` and review-server do the same through `moves.json`; a script with no such table names its modules here and the owner of a name is
whichever of them lists it in `__all__`.
"""
import importlib
import sys


def owners_of(modules):
    """{name: module} for every name a module lists in its `__all__`."""
    owners = {}
    for module in modules:
        for name in getattr(module, "__all__", ()) or ():
            owners[name] = module
    return owners


def install(script_name, modules):
    """Make `setattr` on the loaded script `script_name` also write to the module in `modules` (objects or dotted names) that owns the name.

    Returns the {name: module} table. Does nothing when the script is not in `sys.modules` (it is then not importable by name and there is nothing to set on)."""
    loaded = [importlib.import_module(m) if isinstance(m, str) else m for m in modules]
    owners = owners_of(loaded)
    script = sys.modules.get(script_name)
    if script is None:
        return owners
    base = type(script)

    class Forwarding(base):
        def __setattr__(self, name, value):
            base.__setattr__(self, name, value)
            owner = owners.get(name)
            if owner is not None:
                owner.__dict__[name] = value

    script.__class__ = Forwarding
    return owners


__all__ = ['install', 'owners_of']
