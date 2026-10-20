"""`rigcore.common.backend` - which backend is in effect (`use_backend`/`cur_backend`/`backend`,
backed by `_CUR`) and the three URL pieces every canvas client call is built from
(`api_base`/`oh_base`/`oh_key`). Both backends are served at once today (`BACKENDS` has one entry,
canvas; the old app server's record lives on in old bindings, `use_backend` just has to ignore it
gently, per `is_canvas`'s own note)."""
import rigcore.common.config as _config


_CUR = {"name": _config.DEFAULT_BACKEND}


def use_backend(name):
    """Point subsequent API calls at one backend. Returns the name in effect."""
    if name in _config.BACKENDS:
        _CUR["name"] = name
    return _CUR["name"]


def cur_backend():
    return _CUR["name"]


def backend():
    return _config.BACKENDS[_CUR["name"]]


def is_canvas():
    """Always this: there is no other backend.

    The old server (openhands-app) has been removed — the container, the unit, the route. The function stays
    because twenty places lean on it, but it no longer makes a choice: the legacy branches are unreachable
    and will go in a cleanup of their own.
    """
    return True


def api_base():
    return backend()["base"] + backend()["suffix"]


def oh_base():
    return backend()["base"]


def oh_key():
    return backend()["key"]


__all__ = ['_CUR', 'api_base', 'backend', 'cur_backend', 'is_canvas', 'oh_base', 'oh_key', 'use_backend']
