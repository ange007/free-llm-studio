# -*- coding: utf-8 -*-
"""Pull health.json into its own temporary file: the copied block reused `$T` and carried the wrong content.

The mirror ended up with the provider state under the name `health.json` - same 11,797 bytes, `"providers"`
at the top instead of `"routes"`. A block copy that keeps the source's variables is exactly how that
happens, and the byte count being identical is what gave it away.
"""
import io

CARRIER = "/usr/local/bin/provider-request-carry"
text = io.open(CARRIER, encoding="utf-8").read().replace("\r\n", "\n")

OLD = '''        pct push "$SRC_CT" "$T" "$MIRROR/devtools-stacks/litellm/health.json" >/dev/null 2>&1 \\
            && echo "  route health carried ($(wc -c < "$T") bytes)"'''

NEW = '''        # Its own file: `$T` holds the provider state, and reusing it carried that state under this name.
        # `model-health` runs on its own timer, so this only moves what is already there.
        H=$(mktemp)
        if pct pull "$DST_CT" /etc/litellm/health.json "$H" >/dev/null 2>&1; then
            pct push "$SRC_CT" "$H" "$MIRROR/devtools-stacks/litellm/health.json" >/dev/null 2>&1 \\
                && echo "  route health carried ($(wc -c < "$H") bytes)"
        fi
        rm -f "$H"'''

if "Its own file" in text:
    print("  already fixed")
else:
    assert OLD in text, "the health push is not as expected"
    io.open(CARRIER + ".bak-healthfile", "w", encoding="utf-8").write(text)
    io.open(CARRIER, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
    print("  health.json is pulled into its own file")
