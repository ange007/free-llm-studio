# -*- coding: utf-8 -*-
"""Two things the tools-ok work reported in passing, checked here rather than taken on trust.

1. `CLINE_API_KEY` is said to be absent, which would make every cline deployment answer 500 - and one of
   them is a lane's first fallback, so the fallback chain would be a step shorter than it looks.
2. `model-plan --check` prints "the local model cannot call tools (qwen3:8b) - it is absent from this tier"
   four times, which is either a stale reference or a model that was never installed.

Prints names, presence and counts. No key values, ever.
"""
import io
import re
import subprocess

ENV = "/etc/litellm/.env"
CONFIG = "/etc/litellm/config.yaml"

env_text = io.open(ENV, encoding="utf-8").read()
names = sorted({line.split("=", 1)[0].strip() for line in env_text.split("\n")
                if "=" in line and not line.lstrip().startswith("#")})
print("=== %d names in .env (values never read): %s" % (len(names), ", ".join(names)))

config = io.open(CONFIG, encoding="utf-8").read()
referenced = sorted(set(re.findall(r"os\.environ/([A-Z0-9_]+)", config)))
print("=== %d key names the config asks for" % len(referenced))
missing = [name for name in referenced if name not in names]
print("   present: %s" % ", ".join(n for n in referenced if n in names))
print("   MISSING: %s" % (", ".join(missing) or "none"))

for name in missing:
    users = [line.strip() for line in config.split("\n") if name in line]
    print("=== %s is asked for by %d deployment line(s)" % (name, len(users)))
    # which model names sit above those lines - that is what a caller would be routed to
    lines = config.split("\n")
    for index, line in enumerate(lines):
        if name in line:
            for back in range(index, max(index - 8, 0), -1):
                if lines[back].strip().startswith("- model_name:"):
                    print("   %s" % lines[back].strip())
                    break

print("=== is the local model the check names actually there")
print("   qwen3:8b in config: %d line(s)" % config.count("qwen3:8b"))
ollama = subprocess.run(["sh", "-c", "curl -s -m 8 http://127.0.0.1:11434/api/tags || true"],
                        capture_output=True, text=True, timeout=30)
body = (ollama.stdout or "").strip()
print("   ollama on this host: %s" % (("answers, %d bytes" % len(body)) if body else "no answer"))
print("   qwen3 among its tags: %s" % ("qwen3" in body))
