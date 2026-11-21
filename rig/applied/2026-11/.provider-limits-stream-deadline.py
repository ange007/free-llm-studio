#!/usr/bin/env python3
"""Install /etc/litellm/stream_deadline.py - the wall clock a streamed call's `timeout` never had.

Measured 2026-09-23 on LXC 104 (litellm 1.99.0): `code-fb2` (nvidia_nim/z-ai/glm-5.3, `timeout: 120`)
answered pilot room 9d187aa5 in 469 s and 316 s, first token at 2.5 s / 14.5 s; 29 of 98 glm-5.3 calls in
two days ran past 120 s. Straight against NIM, a streamed glm-5.3 call: headers at 0.3 s, 915 reads, the
longest gap 1.1 s - `timeout` is httpx's per-read timeout and a thinking model never goes quiet for it.
The module's docstring carries the rest. `model-plan` lists `stream_deadline.handler` in
`litellm_settings.callbacks` once this file exists (.provider-limits-model-plan.py).

Usage: .provider-limits-stream-deadline.py SOURCE [TARGET]   (TARGET default /etc/litellm/stream_deadline.py)
Idempotent: "already installed" when TARGET has SOURCE's bytes.
"""
import ast
import hashlib
import os
import shutil
import sys
import tempfile

SLUG = "provider-limits"
SOURCE = sys.argv[1]
TARGET = sys.argv[2] if len(sys.argv) > 2 else "/etc/litellm/stream_deadline.py"


def md5(data):
    return hashlib.md5(data).hexdigest()


def main():
    with open(SOURCE, "rb") as fh:
        new = fh.read()
    ast.parse(new.decode("utf-8"))
    for needle in (b"CustomStreamWrapper.__anext__ = _bounded", b"is_pre_first_chunk=True", b"handler = StreamDeadline()"):
        if needle not in new:
            print("source is not the stream_deadline module: %r missing" % needle)
            return 1
    if os.path.exists(TARGET):
        with open(TARGET, "rb") as fh:
            old = fh.read()
        if old == new:
            print("already installed at %s (md5 %s)" % (TARGET, md5(new)[:8]))
            return 0
        backup = TARGET + ".bak-" + SLUG
        if not os.path.exists(backup):
            shutil.copy2(TARGET, backup)
        mode = os.stat(TARGET).st_mode & 0o7777
    else:
        mode = 0o644                                  # as the other modules in /etc/litellm
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(TARGET)), prefix=".stream_deadline.")
    with os.fdopen(fd, "wb") as fh:
        fh.write(new)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, TARGET)
    with open(TARGET, "rb") as fh:
        check = fh.read()
    assert md5(check) == md5(new), "post-install: bytes differ"
    assert (os.stat(TARGET).st_mode & 0o7777) == mode, "post-install: mode"
    print("installed %s (md5 %s, mode %o)" % (TARGET, md5(new)[:8], mode))
    return 0


if __name__ == "__main__":
    sys.exit(main())
