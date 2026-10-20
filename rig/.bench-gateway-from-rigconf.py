#!/usr/bin/env python3
"""`oh-model-bench` carries this rig's gateway as a literal onto every host it is installed on.

`rig-repo-05-core-and-canvas.md` closes on one clause of `rig-host-02`'s acceptance being untrue —
"no gateway address belonging to another rig anywhere on it" — and names the single remaining
occurrence on a fresh host:

    /usr/local/bin/oh-model-bench:42
    URL = "http://192.168.1.162:4000/v1/chat/completions"

192.168.1.162 is LXC 104, *this* rig's gateway. `oh-provision:167` installs this file to
`/usr/local/bin/oh-model-bench` at 0755 on every host it provisions, so a fresh rig's nightly bench
measures somebody else's gateway with its own key — or, more likely, measures nothing and reports
every model dead, because the address is not routable from there. It is the same silent-literal class
this path has now recorded four times (`oh-verify-infra`'s `APPHOST`, `canvas-llm-profiles`'s gateway,
`oh-provision`'s `STACKS=` regex, and `review-server.service`'s two `Environment=` lines).

Fixed the way tonight's other address fixes were: `/etc/rig.conf` through `rigconf`, with this host's
own address as the derived answer and **no literal fallback at all**. That last part is the point —
`bootstrap.sh`'s own prose above the `LITELLM_URL` stanza says why:

    # a wrong answer here is silent rather than loud: a new rig would quietly spend on somebody
    # else's gateway. Export LITELLM_URL before running

so a rig with no `LITELLM_URL` recorded gets exactly the guess `bootstrap.sh` itself would have made
(`http://<this host>:4000`), never another rig's address, and a host that can derive neither says so
and stops. `room_keys.py:83-107` is the same three lines, deliberately.

Two edits, both in `devtools-stacks/canvas-workspace/oh-model-bench`:

* **the import block.** `import rigconf` is already at the top of this file — unguarded, ahead of the
  standard library, and *never used*. It survives only because `bootstrap.sh` step 1 copies
  `rigconf.py` into `/usr/local/bin`, which is `sys.path[0]` for a script run from there; on a host
  where only `oh-provision` step 2 has run, the module is at `/usr/local/lib/rigconf.py` and this
  file dies on its first line of code. Replaced with `room_keys.py`'s guarded form: the
  `/usr/local/lib` path inserted, and an inline fallback class that reads `/etc/rig.conf` with the
  same precedence rather than degrading to a built-in.
* **`URL`.** Derived from `LITELLM_URL`, then from this host's own routable address (a connected UDP
  socket to TEST-NET-1 picks a route without sending a packet — `canvas-mcp-servers.host_address` and
  `room_keys._this_host_address` do exactly this), then `SystemExit` with a reason.

Idempotent: guarded on `rigconf.get("LITELLM_URL"`, which exists only after the patch. `ast.parse` on
the patched text before anything is written, `os.replace` after `fsync`, and
`oh-model-bench.bak-benchgw` kept beside the file.

    python3 rig/.bench-gateway-from-rigconf.py            # dry run
    python3 rig/.bench-gateway-from-rigconf.py --apply
"""

import ast
import os
import sys

SLUG = "benchgw"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "devtools-stacks", "canvas-workspace", "oh-model-bench")
APPLY = "--apply" in sys.argv[1:]
GUARD = 'rigconf.get("LITELLM_URL"'

ANCHOR_IMPORTS = '''import rigconf                      # /etc/rig.conf: where this rig keeps its project root
import io
import json
import re
import subprocess
import sys
import time
'''

ADDITION_IMPORTS = '''import io
import json
import os
import re
import socket
import subprocess
import sys
import time

sys.path.insert(0, "/usr/local/lib")
try:
    import rigconf                     # /etc/rig.conf: what differs between rigs
except ImportError:
    # `oh-provision` step 2 puts `rigconf.py` in /usr/local/lib and `bootstrap.sh` step 1 puts it in
    # /usr/local/bin, so on a half-installed host the module can be missing while the file it reads
    # is already correct. Read /etc/rig.conf directly, with the same precedence, rather than falling
    # through to a built-in address - which is the silent failure this whole change exists to end.
    class rigconf:                     # noqa: N801
        @staticmethod
        def get(name, fallback=""):
            if os.environ.get(name):
                return os.environ[name]
            try:
                for line in io.open("/etc/rig.conf", encoding="utf-8", errors="replace"):
                    line = line.split("#", 1)[0].strip()
                    if line.startswith(name + "=") or line.startswith("export " + name + "="):
                        return line.split("=", 1)[1].strip().strip('"').strip("'")
            except OSError:
                pass
            return fallback
'''

ANCHOR_URL = '''MK = _gateway_key()
URL = "http://192.168.1.162:4000/v1/chat/completions"
'''

ADDITION_URL = '''def _this_host_address():
    """This host's own routable address. A connected UDP socket only picks a route - no packet is
    sent, and nothing has to be listening. `canvas-mcp-servers.host_address` and
    `room_keys._this_host_address` are the same six lines."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 9))          # TEST-NET-1, routed nowhere
        return sock.getsockname()[0]
    except OSError:
        return ""
    finally:
        sock.close()


def _gateway():
    """Where this rig's gateway is - never where another rig's is.

    This line used to be one literal address on port 4000 - the gateway container of the rig this
    file was written on - and `oh-provision` installs this file onto every host it touches. A fresh
    rig would have benched somebody else's gateway with its own key, or benched nothing at all and
    called every model dead. The address stays out of this docstring on purpose: an address in prose
    is still an address `rig-host-29`'s sweep has to explain away.

    No literal fallback, for the reason `bootstrap.sh` gives above its own `LITELLM_URL` stanza: a
    wrong answer here is silent rather than loud. A rig that has recorded nothing gets the same guess
    `bootstrap.sh` would have written for it - this host, port 4000 - and a host that cannot even
    derive that is told why instead of measuring the wrong machine.
    """
    url = rigconf.get("LITELLM_URL", "").strip().rstrip("/")
    if url:
        return url
    address = _this_host_address()
    if address:
        return "http://%s:4000" % address
    raise SystemExit("no LITELLM_URL in /etc/rig.conf and this host's own address could not be "
                     "derived - the bench has no gateway to ask")


MK = _gateway_key()
URL = _gateway() + "/v1/chat/completions"
'''


def main():
    with open(TARGET, encoding="utf-8", newline="") as fh:
        before = fh.read()
    if GUARD in before:
        print("  oh-model-bench: already patched (%r present) -- skipped" % GUARD)
        return 0

    text = before
    for label, anchor, addition in (("imports", ANCHOR_IMPORTS, ADDITION_IMPORTS),
                                    ("URL", ANCHOR_URL, ADDITION_URL)):
        found = text.count(anchor)
        if found != 1:
            print("  [!!] %s anchor appears %d times, expected 1" % (label, found))
            return 1
        line = text[:text.index(anchor)].count("\n") + 1
        text = text.replace(anchor, addition, 1)
        print("  oh-model-bench: %-7s line %d, %d -> %d lines"
              % (label, line, anchor.count("\n"), addition.count("\n")))

    try:
        ast.parse(text)
    except SyntaxError as exc:
        print("  [!!] ast.parse: %s" % exc)
        return 1
    print("       ast.parse ok")

    if "192.168.1.162" in text:
        print("  [!!] the literal is still there - refusing to write")
        return 1
    print("       no gateway literal left in the file")

    if not APPLY:
        print("       [ ? ] would write (%d -> %d bytes)" % (len(before), len(text)))
        return 0

    bak = TARGET + ".bak-" + SLUG
    if not os.path.exists(bak):
        with open(bak, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(before)
            fh.flush()
            os.fsync(fh.fileno())
    tmp = TARGET + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, TARGET)
    print("       [ -> ] written, oh-model-bench.bak-%s kept" % SLUG)
    return 0


if __name__ == "__main__":
    sys.exit(main())
