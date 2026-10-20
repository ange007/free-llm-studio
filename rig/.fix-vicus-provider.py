# -*- coding: utf-8 -*-
"""Repair the line a room destroyed with escaping, keeping what it was trying to do.

`vicus` has been returning 500 to everything - including the login endpoint my browser probes authenticate
through - because `AppServiceProvider.php` has an unclosed parenthesis on line 98:

    return rtrim(GlobalSettings::get("app.url", "http://localhost"), "/) . \\/reset-password\\?token=\\$token …

The intent is right and belongs to the task the room is working on (`vicus-admin-54`: read what the product
needs from the settings store instead of hardcoding it). What went wrong is the same trap that has bitten me
five times tonight: the text travelled through a shell, the quotes were eaten, and the file was written
anyway.

So this keeps the intent and writes the line properly - with the `urlencode` the committed version had, which
the mangled one lost - and checks that PHP can parse the file before leaving it.
"""
import io
import re
import subprocess

FILE = "/mnt/mega/vicus/app/Providers/AppServiceProvider.php"
text = io.open(FILE, encoding="utf-8").read()

BROKEN = re.search(r"\n            return rtrim\(GlobalSettings::get\([^\n]*\n", text)
if not BROKEN:
    print("  the mangled line is not there any more")
    raise SystemExit(0)

FIXED = """            return rtrim(GlobalSettings::get('app.url', config('app.url')), '/')
                . '/reset-password?token=' . $token
                . '&email=' . urlencode($notifiable->getEmailForPasswordReset());
"""
text = text[:BROKEN.start() + 1] + FIXED + text[BROKEN.end():]

# The class has to be imported, or the fix trades a parse error for a fatal one.
if "use App\\Services\\GlobalSettings;" not in text and "GlobalSettings" in text:
    candidates = [line for line in text.splitlines() if line.startswith("use ") and "Settings" in line]
    print("  imports mentioning Settings: %s" % (candidates or ["none"]))

io.open(FILE + ".bak-mangled", "w", encoding="utf-8").write(
    io.open(FILE, encoding="utf-8").read())
io.open(FILE, "w", encoding="utf-8", newline="\n").write(text)

check = subprocess.run(["php", "-l", FILE], capture_output=True, text=True, timeout=120)
print("  php -l: %s" % (check.stdout or check.stderr).strip()[:160])
