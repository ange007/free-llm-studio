# -*- coding: utf-8 -*-
"""Take the login shell out of `provider-apply`, and stop hand-writing this patch into a heredoc.

Fourth time tonight that `bash -lc` has captured the container's MOTD as data - as a filename in the
carrier, as a discovery result and as a plan line here. The login shell buys nothing: every call already
sources `/etc/litellm/.env` explicitly, which is the only thing the profile would have added.

Second lesson, also fourth time: this patch has to travel as a file. Written inline, the shell ate the
quotes and the script tried to evaluate `bash` as a name.
"""
import ast
import io

TOOL = "/usr/local/bin/provider-apply"
text = io.open(TOOL, encoding="utf-8").read()

count = text.count('"bash", "-lc"')
if not count:
    print("  no login shells left")
else:
    text = text.replace('"bash", "-lc"', '"bash", "-c"')
    ast.parse(text)
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
    print("  %d login shell(s) replaced in provider-apply" % count)
