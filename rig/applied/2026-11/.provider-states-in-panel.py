# -*- coding: utf-8 -*-
"""Show the four real states instead of inferring one from traffic.

"Не додано" was shown whenever a provider had no calls today - so a key entered a minute ago read as absent,
and the obvious response was to enter it again. The gateway knows the truth and now writes it
(`provider-state` -> `providers-state.json`); this carries it across and shows it:

    не додано        no key on the gateway
    чекає            the key is in and nothing has routed to it yet - the first hour of a provider's life
    працює           successful calls today
    помилка          calls today, all of them failing, with the class (402, 429, 401…)

Plus a fifth line that is not a state but matters: how many of its models the catalogue knows. A key with
zero models means discovery has not run, which is a different thing to fix than a missing key.
"""
import ast
import io

CARRY = "/usr/local/bin/provider-request-carry"
SERVER = "/usr/local/bin/review-server"
PAGE = "/tmp/providers-page.html"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused

# ---------------------------------------------------------------- 1. the carrier brings the state across
text = io.open(CARRY, encoding="utf-8").read()
OLD = '''# ---- 3. requests in'''
NEW = '''# ---- 2b. the provider state: which keys exist, what each one did today. Names and counts only, never a
#          key value - the panel needs to stop guessing "not added" from an absence of traffic.
T=$(mktemp)
if pct exec "$DST_CT" -- bash -c 'set -a; . /etc/litellm/.env; set +a; /usr/local/bin/provider-state' >/dev/null 2>&1 \\
   && pct pull "$DST_CT" /etc/litellm/providers-state.json "$T" >/dev/null 2>&1; then
    if [ "$DRY" -eq 0 ]; then
        pct push "$SRC_CT" "$T" "$MIRROR/devtools-stacks/litellm/providers-state.json" >/dev/null 2>&1 \\
            && echo "  provider state carried ($(wc -c < "$T") bytes)"
    else
        echo "  would carry the provider state"
    fi
else
    echo "  [!!] the provider state could not be written or pulled"
fi
rm -f "$T"

# ---- 3. requests in'''
if "provider state carried" in text:
    print("  the carrier already brings the state")
else:
    assert OLD in text, "the carrier is not as expected"
    io.open(CARRY, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
    print("  the carrier brings providers-state.json")

# ---------------------------------------------------------------- 2. the endpoint prefers it over traffic
text = lf(io.open(SERVER, encoding="utf-8").read())
OLD = lf('''        live = {}''')
NEW = lf('''        # What the gateway says about each provider: whether a key exists at all, and what happened
        # today. Traffic alone cannot tell "no key" from "key, nothing routed yet".
        state = {}
        try:
            state = (json.load(io.open(os.path.join(MIRROR, "providers-state.json"),
                                       encoding="utf-8")) or {}).get("providers") or {}
        except Exception:                                          # noqa: BLE001 - then fall back to traffic
            state = {}

        live = {}''')
if "cannot tell \"no key\" from" in text:
    print("  the endpoint already reads the state")
else:
    assert OLD in text, "dash_providers is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = lf('''                "seen": bool(rows), "models": len(rows),''')
NEW = lf('''                "seen": bool(rows), "models": len(rows),
                # From the gateway, not guessed: not_added | waiting | working | failing.
                "state": (state.get(item["id"]) or {}).get("state")
                         or ("working" if rows else "not_added"),
                "key_present": (state.get(item["id"]) or {}).get("key_present"),
                "in_catalogue": (state.get(item["id"]) or {}).get("in_catalogue", 0),
                "last_error": (state.get(item["id"]) or {}).get("last_error") or "",''')
if '"key_present":' not in text:
    assert OLD in text, "the provider row is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the row carries the state, the key flag and the catalogue count")

# in_use for the dashboard follows the state, not the traffic
OLD = lf('''        out["in_use"] = [row for row in out["rows"] if row["seen"]]''')
NEW = lf('''        out["in_use"] = [row for row in out["rows"]
                         if row.get("state") in ("working", "failing") or row["seen"]]''')
if 'row.get("state") in ("working", "failing")' not in text:
    assert OLD in text, "the in_use line is not as expected"
    text = text.replace(OLD, NEW, 1)

ast.parse(text)
io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)
print("  review-server parses")

# ---------------------------------------------------------------- 3. the page shows four states
page = lf(io.open(PAGE, encoding="utf-8").read())
OLD = lf('''        (row.seen ? "<span class='pill run'>" + t("on") + "</span>"
                  : "<span class=pill>" + t("off") + "</span>") +''')
NEW = lf('''        // Four states from the gateway, not one guessed from traffic: a key entered a minute ago used to
        // read as "not added", which is why it kept being entered again.
        (() => {
           const state = row.state || (row.seen ? "working" : "not_added");
           const look = {working: "run", failing: "err", waiting: "wait", not_added: ""}[state] || "";
           return "<span class='pill " + look + "'>" + t("state_" + state) + "</span>" +
                  (state === "failing" && row.last_error
                     ? " <span class=sub>" + esc(row.last_error) + "</span>" : "") +
                  (row.in_catalogue === 0 && row.key_present
                     ? " <span class='pill wait'>" + t("noModels") + "</span>" : "");
         })() +''')
if 'Four states from the gateway' in page:
    print("  the page already shows four states")
else:
    assert OLD in page, "the provider head is not as expected"
    page = page.replace(OLD, NEW, 1)

page = page.replace('    on: "працює", off: "не додано", paid: "платний", free: "безкоштовний",',
                    '    state_working: "працює", state_failing: "помилка", state_waiting: "чекає",\n'
                    '    state_not_added: "не додано", noModels: "моделі не відкриті",\n'
                    '    on: "працює", off: "не додано", paid: "платний", free: "безкоштовний",', 1)
page = page.replace('    on: "in use", off: "not added", paid: "paid", free: "free",',
                    '    state_working: "in use", state_failing: "failing", state_waiting: "waiting",\n'
                    '    state_not_added: "not added", noModels: "no models discovered",\n'
                    '    on: "in use", off: "not added", paid: "paid", free: "free",', 1)

io.open(PAGE, "w", encoding="utf-8", newline="\n").write(page)
print("  providers page written (%d bytes)" % len(page))
