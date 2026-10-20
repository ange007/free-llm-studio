"""`rigcore.common` - the state-free, no-network bottom layer (design L0): `log`, the two caches
(`cached`/`cache_drop`), and the wake/poll helpers a lower module can call without importing
`rigcore.loop` itself (design 3.3 - `poll_now`/`wake_poller` let any module ask for an earlier
cycle, the mechanism `loop` actually runs stays private to it). `wake_watcher` stays in bridge.py
for now: it is the only reader of `WATCH_DEBOUNCE`, itself a pre-existing duplicate top-level
assignment (two definitions, same name, different env vars and defaults - the second silently
wins) filed separately rather than quietly resolved inside this move."""
import threading
import time
from datetime import datetime

import rigcore.common.backend as _backend


NL = chr(10)


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


_CACHE = {}


def cached(name, ttl, fn):
    # keyed by backend: the two speak the same shapes about different worlds
    name = _backend.cur_backend() + ":" + name
    """Memoise a call for ttl seconds. Deliberately crude: one process, one thread pair."""
    now = time.time()
    hit = _CACHE.get(name)
    if hit and now - hit[0] < ttl:
        return hit[1]
    value = fn()
    _CACHE[name] = (now, value)
    return value


def cache_drop(prefix=""):
    for k in [k for k in _CACHE if k.startswith(prefix)]:
        _CACHE.pop(k, None)


_DUE = {}          # binding key -> earliest time to poll it again


def poll_now(key):
    """Ask for the next cycle to include this binding immediately."""
    _DUE[key] = 0.0


_WAKE = threading.Event()


def wake_poller():
    """Ask the event loop not to sleep out the rest of its timeout."""
    _WAKE.set()


__all__ = ['NL', '_CACHE', '_DUE', '_WAKE', 'cache_drop', 'cached', 'log', 'poll_now', 'wake_poller']
