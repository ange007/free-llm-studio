# -*- coding: utf-8 -*-
"""Add the provider-state step to the carrier. As a file, because inline shell quoting has eaten this patch
twice already tonight.

The gateway writes `providers-state.json` - which keys exist, what each provider did today, and the state
that follows from it. The panel cannot see the gateway, so the carrier brings it across on the same pass
that carries requests. Names and counts only; a key value never leaves the gateway.
"""
import io

CARRY = "/usr/local/bin/provider-request-carry"
text = io.open(CARRY, encoding="utf-8").read()

if "provider state carried" in text:
    print("  the carrier already brings the state")
    raise SystemExit(0)

ANCHOR = "# ---- 3. requests in"
assert ANCHOR in text, "the carrier is not as expected"

STEP = '''# ---- 2b. the provider state: which keys exist and what each one did today. Names and counts only,
#          never a key value - the panel had to guess "not added" from an absence of traffic, and a key
#          entered a minute ago read as missing.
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

'''

io.open(CARRY, "w", encoding="utf-8", newline="\n").write(text.replace(ANCHOR, STEP + ANCHOR, 1))
print("  the carrier brings providers-state.json")
