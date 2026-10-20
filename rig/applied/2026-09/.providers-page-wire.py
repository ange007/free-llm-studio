# -*- coding: utf-8 -*-
"""Give providers their own page, tell the dashboard to show only the ones in use, and carry the new fields.

Three of the four requests in one patch, because they touch the same three functions:

* **`/providers`** is its own page now. There is a lot of data there - twenty providers, five classes, four
  limits each and a money switch - and it has no business inside a settings dialog.
* **the dashboard shows only providers that are actually in use.** Fourteen rows of zeros took a screenful
  and said nothing. The block now lists what carried traffic today (and what has a key but no traffic, in one
  line), with a pointer to the page for the rest.
* **the endpoint carries what the page needs**: each provider's documented limits, whether paid requests are
  switched on, and which requests are still waiting for the gateway to pull them - so a save that has not
  landed yet looks pending rather than lost.
"""
import ast
import io

SERVER = "/usr/local/bin/review-server"
PAGE = "/tmp/providers-page.html"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused

page = lf(io.open(PAGE, encoding="utf-8").read())
if '"""' in page:
    raise SystemExit("  [!!] the page contains a triple quote")

text = lf(io.open(SERVER, encoding="utf-8").read())

# ---- 1. the page constant and the route
if "PAGE_PROVIDERS = r" in text:
    start = text.index('PAGE_PROVIDERS = r"""') + len('PAGE_PROVIDERS = r"""')
    end = text.index('"""', start)
    text = text[:start] + page + text[end:]
    print("  PAGE_PROVIDERS refreshed (%d bytes)" % len(page))
else:
    anchor = 'PAGE_SETTINGS = r"""'
    assert anchor in text, "PAGE_SETTINGS is not where expected"
    text = text.replace(anchor, 'PAGE_PROVIDERS = r"""' + page + '"""\n\n' + anchor, 1)
    print("  PAGE_PROVIDERS added (%d bytes)" % len(page))

OLD = lf('''        if parts.path == "/settings":''')
NEW = lf('''        if parts.path == "/providers":
            # Its own page: twenty providers with four limits each do not belong in a settings dialog.
            body = PAGE_PROVIDERS.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parts.path == "/settings":''')
if '"/providers"' not in text.split("def do_GET")[1][:4000]:
    assert OLD in text, "the /settings route moved"
    text = text.replace(OLD, NEW, 1)
    print("  GET /providers added")

# ---- 2. the endpoint carries limits, paid state and pending requests
OLD = lf('''                "klass": item.get("class") or "other",''')
NEW = lf('''                "klass": item.get("class") or "other",
                # The documented limits for THIS provider - the page offers these as the defaults instead
                # of one generic number for all twenty.
                "limits": item.get("limits") or {},
                "paid_on": bool(paid_state.get(item.get("allowance") or item["id"])),''')
if '"paid_on"' not in text:
    assert OLD in text, "the provider row is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the row carries limits and the paid state")

OLD = lf('''        out["classes"] = registry.get("classes") or {}''')
NEW = lf('''        out["classes"] = registry.get("classes") or {}
        # Which providers have paid requests switched on, read from the policy the gateway actually uses.
        paid_state = {}
        try:
            policy = yaml.safe_load(io.open(os.path.join(MIRROR, "providers.yaml"), encoding="utf-8").read())
            paid_state = {name: bool(on) for name, on in (policy.get("paid") or {}).items()}
        except Exception:                                          # noqa: BLE001 - then nothing shows as paid
            paid_state = {}''')
if "paid_state = {}" not in text:
    assert OLD in text, "the classes line is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = lf('''        out["results"] = results
        return out''')
NEW = lf('''        out["results"] = results
        # A save that has not been picked up yet: the request file is still in the mirror. Without this a
        # save looks lost for the two minutes before the carrier runs.
        pending = []
        try:
            for name in sorted(os.listdir(REQUEST_DIR)):
                if name.endswith(".json") and not name.endswith(".result.json"):
                    pending.append(name)
        except OSError:
            pass
        out["pending"] = pending
        return out''')
if '"pending"' not in text:
    assert OLD in text, "the results tail is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  pending requests are reported")

# ---- 3. the dashboard shows only what is in use
OLD = lf('''        out["rows"].sort(key=lambda row: (not row["seen"], not row["free"], row["name"].lower()))''')
NEW = lf('''        out["rows"].sort(key=lambda row: (not row["seen"], not row["free"], row["name"].lower()))
        # For the dashboard: the ones actually carrying traffic. Fourteen rows of zeros took a screenful
        # and said nothing; the rest live on /providers, where they can be configured.
        out["in_use"] = [row for row in out["rows"] if row["seen"]]
        out["idle_count"] = len(out["rows"]) - len(out["in_use"])''')
if '"in_use"' not in text:
    assert OLD in text, "the sort line is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the endpoint separates in-use from idle")

ast.parse(text)
io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)
print("  review-server parses")
