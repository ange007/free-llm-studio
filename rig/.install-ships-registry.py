# -*- coding: utf-8 -*-
"""Ship the provider registry with the core, install it, and build the key menu from it.

Three faults, one cause - the registry was treated as ours rather than as part of the product:

1. **The core build ships no registry at all.** `find` over the build finds nothing matching *registry*, so
   on a clean host `provider-discover`, `provider-state` and `provider-audit` have nothing to read - and the
   installer's own closing lines recommend two of them by name.
2. **The key menu is a hardcoded seven.** The registry now holds 49 providers, 14 of them with a standing
   free tier; a reader was offered NVIDIA, OpenRouter, Google, Mistral, Groq, Cerebras and SambaNova, and
   never told the rest exist. LLM7 - the one that needs no card at all - was not among them.
3. **`--unattended` scanned the same seven names**, so a CI run holding, say, `LLM7_API_KEY` was told "no
   key in the environment" while holding one.

So: the registry joins the manifest, the installer copies it to `/etc/litellm/providers-registry.json`, and
both the menu and the environment scan are generated from it. The menu prints the provider's own `why` line,
which is where the measured facts already live, rather than a second description that can drift from it.
"""
import io

# ---------------------------------------------------------------- 1. the manifest
MANIFEST = "/mnt/mega/free-llm/rig/core-manifest.py"
text = io.open(MANIFEST, encoding="utf-8").read().replace("\r\n", "\n")

OLD = '    ("docs/contract.md", "what a consumer may rely on, versioned"),'
NEW = ('    ("docs/providers-registry.json", "the 49 providers: base URL, environment variable, class, '
       'access terms and the documented limits of each - every provider tool reads this, and without it a '
       'clean host has nothing to discover"),\n'
       '    ("docs/contract.md", "what a consumer may rely on, versioned"),')
if "docs/providers-registry.json" in text:
    print("  the manifest already ships the registry")
else:
    assert OLD in text, "the include list is not as expected"
    io.open(MANIFEST, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
    print("  the core now ships docs/providers-registry.json")

# ---------------------------------------------------------------- 2. the installer
INSTALL = "/mnt/mega/free-llm/install.sh"
text = io.open(INSTALL, encoding="utf-8").read().replace("\r\n", "\n")

OLD_ANY = """have_any_key() {
    grep -qE '^(NVIDIA_NIM|OPENROUTER|GEMINI|MISTRAL|GROQ|CEREBRAS|SAMBANOVA)_API_KEY="[^"]+"' "$ETC/.env" 2>/dev/null
}"""

NEW_ANY = '''# The registry is the product, not our private note: every provider tool reads it, so it is installed
# before anything asks a question about keys.
if [ -f "$HERE/docs/providers-registry.json" ]; then
    if cmp -s "$HERE/docs/providers-registry.json" "$ETC/providers-registry.json"; then
        note "the provider registry is already current"
    else
        install -m644 "$HERE/docs/providers-registry.json" "$ETC/providers-registry.json"
        note "provider registry into $ETC/providers-registry.json ($(python3 -c '
import io, json, sys
data = json.load(io.open(sys.argv[1], encoding="utf-8"))
free = sum(1 for item in data["providers"] if item.get("access") == "free_tier")
print("%d providers, %d with a free tier" % (len(data["providers"]), free))
' "$ETC/providers-registry.json"))"
    fi
fi

# Which environment variables could hold a provider key: asked of the registry, so a new provider does not
# need this file edited. Falls back to the names we know if the registry is missing.
key_names() {
    python3 - "$ETC/providers-registry.json" <<'PY' 2>/dev/null || echo "NVIDIA_NIM_API_KEY OPENROUTER_API_KEY GEMINI_API_KEY MISTRAL_API_KEY GROQ_API_KEY"
import io, json, sys
try:
    data = json.load(io.open(sys.argv[1], encoding="utf-8"))
except OSError:
    raise SystemExit(1)
names = []
for item in data.get("providers") or []:
    for name in item.get("env") or []:
        if name.endswith(("_API_KEY", "_API_TOKEN", "_TOKEN")) and name not in names:
            names.append(name)
print(" ".join(names))
PY
}

have_any_key() {
    for name in $(key_names); do
        grep -qE "^${name}=\\"[^\\"]+\\"" "$ETC/.env" 2>/dev/null && return 0
    done
    return 1
}'''

if "the registry is the product" in text.lower():
    print("  the installer already installs the registry")
else:
    assert OLD_ANY in text, "have_any_key is not as expected"
    text = text.replace(OLD_ANY, NEW_ANY, 1)

OLD_SCAN = """    for name in NVIDIA_NIM_API_KEY OPENROUTER_API_KEY GEMINI_API_KEY MISTRAL_API_KEY GROQ_API_KEY \\
                CEREBRAS_API_KEY SAMBANOVA_API_KEY; do"""
NEW_SCAN = """    for name in $(key_names); do"""
if "for name in $(key_names); do" not in text:
    assert OLD_SCAN in text, "the unattended scan is not as expected"
    text = text.replace(OLD_SCAN, NEW_SCAN, 1)

# ---- the interactive menu, generated from the registry
start = text.find("    cat <<'ASK'")
end = text.find("ASK\n", start)
end2 = text.find("    fi\nfi\nchmod 600", start)
assert start > 0 and end > start and end2 > end, "the interactive block is not as expected"
old_block = text[start:end2]

new_block = '''    # The menu is the registry, printed. Hardcoding seven providers is how LLM7 - the one that needs no
    # card at all - stayed invisible while the registry grew to 49.
    python3 - "$ETC/providers-registry.json" <<'PY'
import io, json, sys, textwrap
try:
    data = json.load(io.open(sys.argv[1], encoding="utf-8"))
except OSError:
    data = {"providers": []}
rows = [item for item in data["providers"]
        if item.get("access") == "free_tier" and (item.get("env") or []) and item.get("api_base") is not None]
print()
print("   Which provider do you have a key for? Every one of these has a free tier:")
print()
for number, item in enumerate(rows, 1):
    why = (item.get("why") or "").split(";")[0].split(" - ")[0].strip()
    print("    %2d  %-18s %s" % (number, item["name"][:18], textwrap.shorten(why, 74)))
print("     0  none for now       (the gateway starts, with nothing to route to)")
print()
print("   %d more providers are in the registry - paid, subscription or cloud - and the panel can add"
      % (len(data["providers"]) - len(rows)))
print("   them later without touching this file.")
io.open("/tmp/install-key-choices", "w", encoding="utf-8").write(
    "\\\\n".join("%d %s" % (n, (item.get("env") or [""])[0]) for n, item in enumerate(rows, 1)))
PY
    printf '   choice [1]: '; read -r choice || choice=1
    VAR="$(awk -v want="${choice:-1}" '$1 == want { print $2 }' /tmp/install-key-choices)"
    [ "${choice:-1}" = "0" ] && VAR=""
    if [ -z "$VAR" ] && [ "${choice:-1}" != "0" ]; then
        VAR="$(awk 'NR == 1 { print $2 }' /tmp/install-key-choices)"
    fi
    rm -f /tmp/install-key-choices
    if [ -n "$VAR" ]; then
        printf '   %s: ' "$VAR"; read -r keyvalue || keyvalue=""
        [ -n "$keyvalue" ] && printf '%s="%s"\\n' "$VAR" "$keyvalue" >> "$ETC/.env"
    fi
'''

if "The menu is the registry, printed" not in text:
    text = text.replace(old_block, new_block, 1)

io.open(INSTALL + ".bak-registry", "w", encoding="utf-8").write(
    io.open(INSTALL, encoding="utf-8").read())
io.open(INSTALL, "w", encoding="utf-8", newline="\n").write(text)
print("  install.sh installs the registry and builds its menu from it")
