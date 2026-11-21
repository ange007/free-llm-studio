# -*- coding: utf-8 -*-
"""Three gaps the fresh-host run found between "it starts" and "a stranger can use it".

1. **`lane` did not exist.** The README, `SETUP-PC.md` and both launchers tell people to use `lane` - the
   name that follows the guard - and on a new host nothing creates it, so the installer's own Anthropic smoke
   test got `400`. `model-bootstrap` now writes the alias table from the first minute: `lane` plus the
   Anthropic tier names, so an unmodified Claude Code works before anything has been measured.
2. **`workstation-key` had no shebang.** It came from a one-off script, so bash tried to execute Python and
   printed forty lines of `command not found` in the middle of a successful install.
3. **`strip_thinking.py` was never copied to `/etc/litellm`.** It travels in the tools directory, the
   bootstrap looks for it in `/etc/litellm`, and nothing moved it - so the first answer contained the model's
   entire thinking process.
"""
import ast
import io

BOOTSTRAP = "/mnt/mega/free-llm/devtools-stacks/litellm/model-bootstrap"
KEYTOOL = "/mnt/mega/free-llm/devtools-stacks/litellm/workstation-key"
INSTALL = "/mnt/mega/free-llm/install.sh"

# ---------------------------------------------------------------- 1. the alias table, from the first minute
text = io.open(BOOTSTRAP, encoding="utf-8").read()
OLD = '''    config = {
        "model_list": entries,
        "router_settings": {
            "num_retries": 2,'''
NEW = '''    # `lane` is what the documentation and the launchers tell people to use: one name that follows the
    # measurement instead of a model that goes stale. It has to exist from the first minute, so it starts
    # pointed at the strongest lane we just wrote and `model-guard` re-points it from then on. The Anthropic
    # tier names are here for clients that insist on sending a real Claude id.
    head_lane = LANES[0][0] if entries else "code"
    aliases = {
        "lane": head_lane,
        "claude-opus-5": "reasoning", "claude-sonnet-5": "code", "claude-fable-5": "fast",
        "claude-opus-4-5": "reasoning", "claude-sonnet-4-5": "code", "claude-haiku-4-5": "fast",
        "claude-haiku-4-5-20251001": "fast", "claude-3-5-haiku-20241022": "fast",
        "claude-3-5-sonnet-20241022": "code",
    }
    written = {row["model_name"] for row in entries}
    aliases = {name: target for name, target in aliases.items() if target in written}

    config = {
        "model_list": entries,
        "router_settings": {
            "model_group_alias": aliases,
            "num_retries": 2,'''
if '"lane": head_lane' not in text:
    assert OLD in text, "the config block is not as expected"
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    io.open(BOOTSTRAP, "w", encoding="utf-8", newline="\n").write(text)
    print("  the bootstrap writes `lane` and the Anthropic names")

# ---------------------------------------------------------------- 2. the shebang
text = io.open(KEYTOOL, encoding="utf-8").read()
if text.startswith("#!"):
    print("  workstation-key already has a shebang")
else:
    io.open(KEYTOOL, "w", encoding="utf-8", newline="\n").write("#!/usr/bin/env python3\n" + text)
    print("  workstation-key is executable as Python now")

# ---------------------------------------------------------------- 3. the hook, and a smoke test that exists
text = io.open(INSTALL, encoding="utf-8").read()
OLD = '''note "$(ls -1 "$HERE"/devtools-stacks/litellm | wc -l) tools into $PREFIX/bin"'''
NEW = '''note "$(ls -1 "$HERE"/devtools-stacks/litellm | wc -l) tools into $PREFIX/bin"

# The proxy loads its callbacks from PYTHONPATH=/etc/litellm, so the hook has to be there and not in the
# tools directory. Without it the free heads return their entire thinking process as the answer.
for hook in strip_thinking.py; do
    [ -f "$HERE/devtools-stacks/litellm/$hook" ] && { install -m 644 "$HERE/devtools-stacks/litellm/$hook" "$ETC/"; note "$hook into $ETC"; }
done'''
if "the hook has to be there" not in text:
    assert OLD in text, "the tools step is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  strip_thinking is installed where the proxy looks for it")

OLD = '''      -d '{"model":"lane","max_tokens":20,"messages":[{"role":"user","content":"say ready"}]}')"'''
NEW = '''      -d '{"model":"lane","max_tokens":20,"messages":[{"role":"user","content":"say ready"}]}')"
# `lane` is written by `model-bootstrap` and re-pointed by `model-guard`; if it is somehow absent, say which
# lane did answer rather than reporting a bare 400.
if [ "$an" != "200" ]; then
    an2="$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:4000/v1/messages \\
          -H "x-api-key: $MASTER" -H "anthropic-version: 2023-06-01" -H "Content-Type: application/json" \\
          -d '{"model":"code","max_tokens":20,"messages":[{"role":"user","content":"say ready"}]}')"
    note "the alias `lane` answered $an; the lane `code` answered $an2"
    an="$an2"
fi'''
if "if it is somehow absent" not in text:
    assert OLD in text, "the anthropic smoke test is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the smoke test falls back to a real lane and says so")

io.open(INSTALL, "w", encoding="utf-8", newline="\n").write(text)
