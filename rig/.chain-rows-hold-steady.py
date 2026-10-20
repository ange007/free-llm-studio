#!/usr/bin/env python3
"""rig-model-17 proof: run the real write path N times and show the chain lists do not grow.

A single before/after cannot tell a fix from a cleanup - `rig-model-14`'s unroute shrank `fallbacks` from
141 rows to 92 and the count was back over 200 within a day. So this measures all three chain lists, then
runs `model-plan --apply --write` the way `model-repair` does (several times a day, per tier), measuring
again after every pass. A fixed writer holds the count steady from the second pass on; the old one climbs.

  measure        report the live config and exit
  run N          measure, then N real write passes with a measurement after each
  run N --tier T the per-tier form `model-repair` actually calls

Dangling means: a row's head, or one of its links, is neither a deployment group in this file nor a key of
`model_group_alias` (an alias onto a live group resolves - that is `rig-model-14`'s lesson).
"""
import collections
import io
import subprocess
import sys

import yaml

CONFIG = "/etc/litellm/config.yaml"
PLAN = "/usr/local/bin/model-plan"
KINDS = ("fallbacks", "content_policy_fallbacks", "context_window_fallbacks")


def measure(path=CONFIG):
    cfg = yaml.safe_load(io.open(path, encoding="utf-8").read()) or {}
    settings = cfg.get("router_settings") or {}
    known = {str(item.get("model_name")) for item in (cfg.get("model_list") or [])}
    known |= {str(key) for key in (settings.get("model_group_alias") or {})}
    out = {}
    for kind in KINDS:
        rows = settings.get(kind) or []
        pairs, heads, dangling = collections.Counter(), collections.Counter(), set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            for head, links in row.items():
                pairs[(str(head), tuple(str(x) for x in (links or [])))] += 1
                heads[str(head)] += 1
                if str(head) not in known:
                    dangling.add("HEAD " + str(head))
                for link in links or []:
                    if str(link) not in known:
                        dangling.add("LINK " + str(link))
        out[kind] = {
            "rows": len(rows),
            "unique": len(pairs),
            "heads": len(heads),
            "maxdup": max(list(pairs.values()) or [0]),
            "dangling": sorted(dangling),
        }
    out["_deployments"] = len(cfg.get("model_list") or [])
    return out


def show(label, m):
    print("%-22s deployments=%d" % (label, m["_deployments"]))
    for kind in KINDS:
        r = m[kind]
        print("  %-26s %4d rows  %4d unique  %3d heads  maxdup=%-2d  dangling=%s"
              % (kind, r["rows"], r["unique"], r["heads"], r["maxdup"],
                 r["dangling"] if r["dangling"] else "none"))
    sys.stdout.flush()


def main(argv):
    if not argv or argv[0] == "measure":
        show("live", measure())
        return 0
    if argv[0] != "run":
        print(__doc__)
        return 2
    passes = int(argv[1])
    extra = argv[2:]
    show("pass 0 (before)", measure())
    history = []
    for n in range(1, passes + 1):
        cmd = [PLAN, "--apply", "--write", "--no-verify"] + extra
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        tail = [ln for ln in (r.stdout or "").splitlines()
                if "chain row" in ln or "duplicate" in ln or "Wrote " in ln
                or "Proxy restart" in ln or "removed " in ln]
        print("\n-- pass %d: %s -> exit %d" % (n, " ".join(cmd), r.returncode))
        for ln in tail:
            print("   " + ln.strip())
        if r.returncode != 0:
            print("   STDERR: " + (r.stderr or "")[:400])
        m = measure()
        show("pass %d (after)" % n, m)
        history.append(m["fallbacks"]["rows"])
    print("\nfallbacks rows after each pass: %s" % history)
    steady = len(set(history[1:])) <= 1 if len(history) > 2 else len(set(history)) <= 1
    print("holds steady across repetition: %s" % ("YES" if steady else "NO"))
    final = measure()
    bad = [k for k in KINDS if final[k]["dangling"] or final[k]["maxdup"] > 1]
    print("lists with a dangling link or a duplicate row: %s" % (bad or "none"))
    return 0 if steady and not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
