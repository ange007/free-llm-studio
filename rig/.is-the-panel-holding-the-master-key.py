# -*- coding: utf-8 -*-
"""Does the key the panel and the bridge use equal the gateway's master key?

The rule is that the master key stays on the gateway host. The panel reads `LITELLM_KEY` out of the
bridge's `.env` on the devtools host, so either that is a virtual key (fine) or a copy of the master
(a rule broken). This answers it by comparing **hashes**, never values: it prints a prefix of each
sha256 and whether they match, and nothing else. Run separately on each host and compare the printed
digests by eye.
"""
import hashlib
import io
import sys

NAMES = ("LITELLM_MASTER_KEY", "LITELLM_KEY", "LITELLM_SALT_KEY")


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def main(path):
    try:
        text = io.open(path, encoding="utf-8", errors="replace").read()
    except OSError as error:
        print("%s: unreadable (%s)" % (path, error.__class__.__name__))
        return 1
    found = {}
    for line in text.split("\n"):
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        name, _, value = line.partition("=")
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name in NAMES and value:
            found[name] = value
    if not found:
        print("%s: none of %s present" % (path, ", ".join(NAMES)))
        return 0
    for name in NAMES:
        if name in found:
            value = found[name]
            print("%-22s %-18s len=%-3d sha256=%s…" % (path, name, len(value), digest(value)[:16]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
