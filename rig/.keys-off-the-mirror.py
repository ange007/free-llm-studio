# -*- coding: utf-8 -*-
"""Five keys in clear text on the MEGA-synced mirror: `/mnt/mega/free-llm/keys.md`.

Found by scanning the whole mirror for the key shapes of every provider we use. The file is 0600 and dated
2026-08-21, and it holds five key-shaped strings - the gateway master key among them. 0600 protects it from
other users on this host; it does nothing about the fact that the directory is a cloud sync, and MEGA keeps
its own version history of everything that has ever been in it.

`kit-export` already refuses to copy it into an exported kit (`DROP_PATHS`), which shows the intent was
"local notes, never shared" - but the mirror *is* the share.

So the file moves to `/root/keys.md` (0600, on the host, not synced), a note takes its place on the mirror
naming no values, and the one reader is pointed at a real source instead:

    oh-model-bench: MK = grep -A1 'Master key' <mirror>/keys.md | grep -oE 'sk-...'
                 -> LITELLM_KEY from /opt/stacks/oh-telegram/.env, which is where this host already keeps
                    the gateway key for the bridge.

What this cannot do: purge MEGA's version history. The keys have been in that account since 21 August, so
rotating the gateway key and the four provider keys is the operator's call - it stops every room mid-run and
is not something to do unannounced at half past midnight.
"""
import io
import os
import shutil
import stat

MIRROR = "/mnt/mega/free-llm/keys.md"
KEEP = "/root/keys.md"
NOTE = """# Keys

The keys are **not** in this tree any more. They were here in clear text from 2026-08-21 until
2026-09-09, which put them in the MEGA account's sync and its version history.

Where they are now:

* `/root/keys.md` on the devtools host (0600, not synced anywhere);
* the working copies each service actually reads: `/etc/litellm/.env` on the gateway container and
  `/opt/stacks/*/.env` on this host - both 0600, both excluded from this mirror;
* the provider dashboards, which are the only authority for a key that has to be replaced.

Nothing in the rig reads this file. `oh-model-bench` used to and now reads `LITELLM_KEY` from
`/opt/stacks/oh-telegram/.env`.

Because the old copies are in MEGA's version history, the gateway master key and the provider keys that
were listed here should be rotated when it is convenient to interrupt the rooms.
"""

TOOL = "/usr/local/bin/oh-model-bench"

moved = False
if os.path.exists(MIRROR):
    shutil.copy2(MIRROR, KEEP)
    os.chmod(KEEP, 0o600)
    os.unlink(MIRROR)
    io.open(MIRROR, "w", encoding="utf-8", newline="\n").write(NOTE)
    os.chmod(MIRROR, 0o644)
    moved = True
    print("  keys.md moved to %s (0600); a note with no values took its place on the mirror" % KEEP)
else:
    print("  %s is already gone" % MIRROR)

text = io.open(TOOL, encoding="utf-8").read().replace("\r\n", "\n")
OLD = '''MK = subprocess.check_output(
    ["bash", "-c",
     "grep -A1 -i 'Master key' %s/%s/keys.md | grep -oE 'sk-[A-Za-z0-9_-]+' | head -1"
     % (rigconf.get('PROJECTS_ROOT', '/mnt/mega'), rigconf.get('KIT_DIR', 'free-llm'))]
).decode().strip()'''
NEW = '''def _gateway_key():
    """The gateway key from the file this host already keeps it in - not from a note on the mirror.

    It used to be grepped out of `<mirror>/keys.md`, which put the master key in a cloud-synced directory
    and in MEGA's version history. `/opt/stacks/oh-telegram/.env` is where the bridge reads the same key
    from, it is 0600, and it is not mirrored.
    """
    for path in ("/opt/stacks/oh-telegram/.env", "/root/keys.md"):
        try:
            for line in io.open(path, encoding="utf-8"):
                if line.startswith("LITELLM_KEY=") or line.startswith("LITELLM_MASTER_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
        except OSError:
            continue
    raise SystemExit("no LITELLM_KEY in /opt/stacks/oh-telegram/.env - the bench has nothing to send")


MK = _gateway_key()'''
if "_gateway_key" in text:
    print("  oh-model-bench already reads the key from the environment file")
else:
    assert OLD in text, "the key lookup in oh-model-bench is not as expected"
    text = text.replace(OLD, NEW, 1)
    if "\nimport io\n" not in text:
        text = text.replace("\nimport json", "\nimport io\nimport json", 1)
    import ast
    ast.parse(text)
    io.open(TOOL + ".bak-keysource", "w", encoding="utf-8").write(io.open(TOOL, encoding="utf-8").read())
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
    os.chmod(TOOL, 0o755)
    print("  oh-model-bench reads LITELLM_KEY from /opt/stacks/oh-telegram/.env")

print("  mirror now: %s" % ("a note" if moved else "unchanged"))
print("  file mode of the kept copy: %o" % stat.S_IMODE(os.stat(KEEP).st_mode) if os.path.exists(KEEP)
      else "  no kept copy")
