#!/usr/bin/env python3
"""Move the gateway's local model to its own container by forwarding its old address.

Measurement (2026-09-22): Ollama ran inside the gateway container CT 104, beside LiteLLM, its Postgres
and open-webui - 4 cores and one memory cap shared with the proxy every room needs. A new container,
CT 110 `llm-local` (192.168.1.112), was built with install-local-model.sh and measured at parity on the
same prompts: qwen3:4b 82.3 vs 80.7 tok/s prompt, 11.0 vs 11.1 tok/s generation; qwen2.5-coder:7b
58.1 vs 57.7 and 8.1 vs 8.1. Its ollama-floor refused qwen3:14b with the reason (3977 MB would have
remained, floor 4096) while the two smaller models loaded.

Over three days every client of the gateway's Ollama was on loopback (2139 requests from 127.0.0.1,
831 from ::1 - LiteLLM), and `localhost:11434` is written into config.yaml, model-catalog and the
provider registry. So nothing is re-pointed: ollama-remote.socket takes the old loopback address and
systemd-socket-proxyd forwards it to CT 110. The local Ollama and its watchdog are stopped and disabled,
not removed - `--rollback` puts them back in seconds.

Run on the gateway as root, with the two unit files in --src:
    python3 this.py --src /tmp/local-model [--remote 192.168.1.112:11434]
    python3 this.py --src /tmp/local-model --rollback
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

UNITS = ("ollama-remote.socket", "ollama-remote.service")
UNIT_DIR = "/etc/systemd/system"
DEFAULTS = "/etc/default/ollama-remote"
PROXYD = "/lib/systemd/systemd-socket-proxyd"


def sh(*cmd, check=True):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        sys.exit("failed: %s\n%s" % (" ".join(cmd), r.stderr.strip()))
    return r


def md5(path):
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def atomic_write(path, text, mode=0o644):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def tags(base, timeout=10):
    with urllib.request.urlopen(base + "/api/tags", timeout=timeout) as r:
        return sorted(m["name"] for m in json.load(r).get("models") or [])


def chat_ok(base, model):
    body = json.dumps({"model": model, "stream": False, "think": False,
                       "messages": [{"role": "user", "content": "Reply with one word: ok"}],
                       "options": {"num_predict": 8}}).encode()
    req = urllib.request.Request(base + "/api/chat", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.status == 200 and bool(json.load(r).get("message", {}).get("content"))


def active(unit):
    return sh("systemctl", "is-active", unit, check=False).stdout.strip()


def forward(args):
    remote = "http://" + args.remote
    for u in UNITS:
        if not os.path.isfile(os.path.join(args.src, u)):
            sys.exit("anchor miss: %s not in %s" % (u, args.src))
    if not os.path.exists(PROXYD):
        sys.exit("anchor miss: %s does not exist" % PROXYD)

    # The remote must carry every model this host carries, or some lane loses its model on the switch.
    here = tags("http://127.0.0.1:11434") if active("ollama") == "active" else None
    there = tags(remote)
    if here is not None:
        missing = sorted(set(here) - set(there))
        if missing:
            sys.exit("refusing: %s lacks %s, which this host serves" % (args.remote, ", ".join(missing)))
    print("remote %s carries %s" % (args.remote, ", ".join(there)))

    for u in UNITS:
        dst = os.path.join(UNIT_DIR, u)
        src = os.path.join(args.src, u)
        if os.path.exists(dst) and md5(dst) == md5(src):
            print("%s already installed" % u)
            continue
        if os.path.exists(dst) and not os.path.exists(dst + ".bak-the-local-model-moves-out"):
            with open(dst) as a, open(dst + ".bak-the-local-model-moves-out", "w") as b:
                b.write(a.read())
        atomic_write(dst, open(src).read())
        print("installed %s md5 %s" % (dst, md5(dst)))
    atomic_write(DEFAULTS, "OLLAMA_REMOTE=%s\n" % args.remote)

    sh("systemctl", "daemon-reload")
    sh("systemctl", "disable", "--now", "ollama-watchdog.timer", check=False)
    sh("systemctl", "disable", "ollama", check=False)
    sh("systemctl", "stop", "ollama", check=False)
    sh("systemctl", "enable", "--now", "ollama-remote.socket")

    # Post-install assertions: the old address, over both loopbacks, now answers with the remote's models
    # and no Ollama runs here.
    time.sleep(1)
    for base in ("http://127.0.0.1:11434", "http://[::1]:11434", "http://localhost:11434"):
        got = tags(base)
        if got != there:
            sys.exit("post-install assertion failed: %s lists %s, remote lists %s" % (base, got, there))
        print("%s -> %s models, same as the remote" % (base, len(got)))
    if active("ollama") == "active":
        sys.exit("post-install assertion failed: the local ollama is still running")
    probe = "qwen3:4b" if "qwen3:4b" in there else there[0]
    if not chat_ok("http://[::1]:11434", probe):
        sys.exit("post-install assertion failed: a chat to %s over the forwarded address did not answer" % probe)
    print("chat to %s over [::1]:11434 answered from %s; local ollama is %s, its watchdog timer is %s"
          % (probe, args.remote, active("ollama"), active("ollama-watchdog.timer")))


def rollback(_args):
    sh("systemctl", "disable", "--now", "ollama-remote.socket", check=False)
    sh("systemctl", "stop", "ollama-remote.service", check=False)
    sh("systemctl", "enable", "--now", "ollama")
    sh("systemctl", "enable", "--now", "ollama-watchdog.timer")
    for _ in range(20):
        try:
            print("rolled back: local ollama serves %s" % ", ".join(tags("http://127.0.0.1:11434", 3)))
            return
        except OSError:
            time.sleep(1)
    sys.exit("rollback assertion failed: the local ollama does not answer")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--src", default="/tmp/local-model")
    p.add_argument("--remote", default="192.168.1.112:11434")
    p.add_argument("--rollback", action="store_true")
    args = p.parse_args()
    (rollback if args.rollback else forward)(args)


if __name__ == "__main__":
    main()
