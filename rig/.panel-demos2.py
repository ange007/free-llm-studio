# -*- coding: utf-8 -*-
"""The panel should report what is actually up, and hand out the address that resolves.

Two corrections after raising demos for real:

* the address. `new-app` now prints three: `<slug>.demo.local` (published over mDNS, works on any machine
  here), `<host>:<port>` (works even where mDNS is blocked) and `<name>.now` (only where a hosts line
  exists). The panel kept the last non-`.now` line, which was the port. It now keeps the `.local` one as the
  link and the port as the fallback beside it.
* what counts as raised. It was whatever the panel itself had raised, remembered in a file - so the two
  demos the owner raised through the page and I then re-created from the command line showed as candidates.
  The state is now **measured**: for every candidate and every remembered demo the panel asks
  `compose_status`, and a stack with a running container is up regardless of who started it.
"""
import io
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "devtools-stacks/host-scripts/review-server"
text = io.open(PATH, encoding="utf-8").read()

OLD_PARSE = '''                    direct = ""
                    for line in (answer.get("output") or "").splitlines():
                        if "URL:" in line and ":" in line.split("URL:", 1)[1] and ".now" not in line:
                            direct = line.split("URL:", 1)[1].split("(")[0].strip()
                    known = demos_known()
                    known[name] = {"subdir": subdir, "kind": kind, "since": int(time.time()),
                                   "url": direct or ("http://%s.now" % name),
                                   "url_name": "http://%s.now" % name}'''
NEW_PARSE = '''                    urls = [line.split("URL:", 1)[1].split("(")[0].strip()
                            for line in (answer.get("output") or "").splitlines() if "URL:" in line]
                    local = next((u for u in urls if ".demo.local" in u), "")
                    port = next((u for u in urls if u.rsplit(":", 1)[-1].isdigit()), "")
                    known = demos_known()
                    known[name] = {"subdir": subdir, "kind": kind, "since": int(time.time()),
                                   "url": local or port or ("http://%s.now" % name),
                                   "url_alt": port if local else ""}'''
if OLD_PARSE not in text:
    raise SystemExit("  [!!] the URL parser is not what this patch expects")
text = text.replace(OLD_PARSE, NEW_PARSE, 1)

OLD_DEMOS = '''        return {"candidates": candidates, "raised": demos_known()}
    return cached("dash_demos", 120, produce)'''
NEW_DEMOS = '''        # What is up is asked of the application host, not remembered here: a demo raised from the
        # command line is just as up as one raised from this page.
        known = demos_known()
        names = {c["suggested"] for c in candidates} | set(known)
        raised = {}
        for name in sorted(names):
            answer = mcp_call("compose_status", {"app": name}, timeout=120)
            output = str(answer.get("output") or "")
            if "-app-1" not in output or "Up" not in output:
                continue
            row = dict(known.get(name) or {})
            slug = name[:-5] if name.endswith("-demo") else name
            row.setdefault("url", "http://%s.demo.local" % slug)
            row.setdefault("subdir", next((c["subdir"] for c in candidates
                                           if c["suggested"] == name), "?"))
            raised[name] = row
        return {"candidates": candidates, "raised": raised}
    return cached("dash_demos", 120, produce)'''
if OLD_DEMOS not in text:
    raise SystemExit("  [!!] dash_demos is not what this patch expects")
text = text.replace(OLD_DEMOS, NEW_DEMOS, 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  the panel measures what is up and links the address that resolves")
