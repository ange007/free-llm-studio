# -*- coding: utf-8 -*-
"""Name the basket each provider spends from, or the panel says the two biggest ones are not installed.

The registry keys providers by their LiteLLM id (`nvidia_nim`, `openrouter`); the usage snapshot keys
allowances by **basket** - the name the catalogue and the policy use (`nim`, `openrouter-free`,
`opencode-go`). They are not the same word, so the Providers section showed NVIDIA NIM and OpenRouter as
`seen=False` while they were carrying 2,094 and 1,792 calls today.

One field fixes it, and it is worth having explicitly rather than guessed: `allowance` says which basket a
provider's numbers arrive under.
"""
import io
import json

REGISTRY = "/mnt/mega/free-llm/docs/providers-registry.json"
SERVER = "/usr/local/bin/review-server"

# provider id -> the basket its allowance row uses
BASKET = {
    "nvidia_nim": "nim",
    "openrouter": "openrouter-free",
    "google": "google",
    "mistral": "mistral",
    "groq": "groq",
    "ollama": "ollama",
    "opencode": "opencode-go",
    # the ones not installed yet: the basket name they will get when they are added
    "cerebras": "cerebras",
    "sambanova": "sambanova",
    "cloudflare": "cloudflare",
    "nebius": "nebius",
    "wandb": "wandb",
    "together": "together",
    "deepinfra": "deepinfra",
}

data = json.load(io.open(REGISTRY, encoding="utf-8"))
touched = 0
for item in data.get("providers") or []:
    want = BASKET.get(item["id"])
    if want and item.get("allowance") != want:
        item["allowance"] = want
        touched += 1
data["note"] = data.get("note", "") + (
    " `allowance` is the basket a provider's numbers arrive under in usage.json - the catalogue's name for it,"
    " which is not always the LiteLLM id."
    if touched and "allowance` is the basket" not in data.get("note", "") else "")
io.open(REGISTRY, "w", encoding="utf-8", newline="\n").write(json.dumps(data, ensure_ascii=False, indent=1))
print("  registry: %d providers now name their basket" % touched)

lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(SERVER, encoding="utf-8").read())
OLD = lf('''        for item in registry.get("providers") or []:
            rows = live.get(item["id"]) or []''')
NEW = lf('''        for item in registry.get("providers") or []:
            # The snapshot keys allowances by basket, not by LiteLLM id: `nim`, not `nvidia_nim`.
            rows = live.get(item.get("allowance") or item["id"]) or []''')
if 'item.get("allowance")' in text:
    print("  the server already matches on the basket")
else:
    assert OLD in text, "the provider loop is not as expected"
    text = text.replace(OLD, NEW, 1)
    import ast
    ast.parse(text)
    io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)
    print("  the server matches allowances by basket")
