# -*- coding: utf-8 -*-
"""Bring the key-step fix into the mirror, where the build takes it from.

The fix was applied straight onto the test container and never to the mirror, so the built installer still
called `workstation-key` on a host with no database and printed a Python traceback in the middle of an
otherwise successful run. Virtual keys are rows in LiteLLM's Postgres; without it there is one key, the
master key, and the honest thing is to say so.

(Fifth reminder tonight: this patch travels as a file. Written inline, the apostrophe in "LiteLLM's" ends
the shell string and the rest of the script is interpreted as commands.)
"""
import io

INSTALL = "/mnt/mega/free-llm/install.sh"
text = io.open(INSTALL, encoding="utf-8").read()

if "Virtual keys are rows" in text:
    print("  the installer already explains it")
    raise SystemExit(0)

start = text.index('step "a key for your agents"')
end = text.index("cat <<DONE", start)
NEW = '''step "a key for your agents"
if [ "$WITH_DB" != "1" ]; then
    # Virtual keys are rows in LiteLLM's database. Without it there is one key - the master key - and it
    # opens everything, which is why it must not travel to a laptop.
    note "no spend-log database, so there are no per-agent keys yet."
    note "the master key in $ETC/.env works from this host; run install.sh --with-db to get keys you can"
    note "hand out (free lanes only, its own ceiling, revocable)."
elif [ -x "$PREFIX/bin/workstation-key" ]; then
    "$PREFIX/bin/workstation-key" 2>&1 | sed 's/^/   /'
else
    note "workstation-key is not in the tree; use the master key only on this host"
fi

'''
io.open(INSTALL, "w", encoding="utf-8", newline="\n").write(text[:start] + NEW + text[end:])
print("  the key step explains itself instead of failing")
