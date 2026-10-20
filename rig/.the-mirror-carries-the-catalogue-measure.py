#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only: one file's size, mtime and `keyless` count. Run on the gateway and on the devtools host.

Argument is the path. Printed so the two copies can be compared without paraphrase.
"""
import datetime
import io
import json
import os
import sys

path = sys.argv[1]
stat = os.stat(path)
text = io.open(path, encoding="utf-8").read()
try:
    data = json.loads(text)
    models = data.get("models") or {}
    baskets = len(models)
    rows = sum(len(v or []) for v in models.values())
except Exception as error:                                            # noqa: BLE001
    baskets, rows = "unparsed (%s)" % str(error)[:40], "-"
print("%s\n  bytes %d  mtime %s  \"keyless\" %d  baskets %s  rows %s"
      % (path, stat.st_size,
         datetime.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
         text.count('"keyless"'), baskets, rows))
