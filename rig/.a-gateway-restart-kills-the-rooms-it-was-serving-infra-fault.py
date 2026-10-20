#!/usr/bin/env python3
"""Install the shared `infra_fault` classifier `canvas-lane-follow` and `rig-autodispatch` both import.

Measurement (2026-09-28, 109): two rooms ended `error` on a gateway fault (an `LLMServiceUnavailableError`
- a "Connection error" and a Gemini 503) and were treated identically to a genuine project failure by
both `rig-autodispatch`'s failure breaker and by having no auto-resume path at all. One classifier,
shared rather than copied, so the two places that need "was this the gateway's fault" agree by
construction. See docs/TASKS/proposed/rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-
serving.md.

Unlike a text patch, this installs a brand-new file: the source is read from `infra_fault.py` sitting
beside this script (ship both together), not embedded here, so there is exactly one copy of the module's
text to keep in sync with the repo.

Run on the canvas host (109) as root: python3 this.py [/usr/local/lib/free-llm/infra_fault.py]
(with infra_fault.py copied into the same directory as this script first)
"""
import ast
import hashlib
import os
import sys
import tempfile

TARGET = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/lib/free-llm/infra_fault.py"
SOURCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "infra_fault.py")
BAK = TARGET + ".bak-a-gateway-restart-kills-the-rooms-it-was-serving"
MARK = "INFRA_CODES"


def main():
    if not os.path.isfile(SOURCE):
        sys.exit("expected %s next to this script - copy infra_fault.py alongside it first" % SOURCE)
    with open(SOURCE, encoding="utf-8") as fh:
        text = fh.read()
    ast.parse(text)
    if MARK not in text:
        sys.exit("source at %s does not look like infra_fault.py (no %r)" % (SOURCE, MARK))

    if os.path.isfile(TARGET):
        with open(TARGET, encoding="utf-8") as fh:
            current = fh.read()
        if current == text:
            print("already installed, nothing to do (md5 %s)" % hashlib.md5(text.encode()).hexdigest()[:8])
            return
        if not os.path.exists(BAK):
            with open(BAK, "w", encoding="utf-8") as out:
                out.write(current)
        mode = os.stat(TARGET).st_mode & 0o777
    else:
        os.makedirs(os.path.dirname(TARGET), exist_ok=True)
        mode = 0o644

    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(TARGET), prefix=".infra_fault.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, TARGET)

    with open(TARGET, encoding="utf-8") as fh:
        check = fh.read()
    if check != text:
        sys.exit("post-install assertion failed: installed content does not match source")
    print("installed, md5 %s" % hashlib.md5(check.encode()).hexdigest()[:8])


if __name__ == "__main__":
    main()
