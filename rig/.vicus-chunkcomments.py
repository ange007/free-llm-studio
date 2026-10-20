# -*- coding: utf-8 -*-
"""Repair the comment a shell ate, and finish translating the two blocks around it."""
import io

PATH = "/opt/data/cloud/mega/Domains/vicus/vite.config.ts"
text = io.open(PATH, encoding="utf-8").read()

SWAPS = [
    ("                    // Виключення - раніше за все інше: `manualChunks` сильніший за межу\n"
     "                    // динамічного імпорту, тож призначений у частину модуль потрапляє туди\n"
     "                    // навіть тоді, коли єдиний його імпорт лінивий.",
     "                    // The exceptions come before everything else: `manualChunks` outranks the\n"
     "                    // dynamic-import boundary, so a module assigned to a chunk lands in it even when\n"
     "                    // its only import is a lazy one."),
    ("                        // Плагіни полів форми тягнуть редактор коду, редактор тексту й карти\n"
     "                        // (~700 КБ). Потрібні лише в панелі, вантажаться при вході в неї.",
     "                        // The form-input plugins pull the code editor, the rich-text editor and the\n"
     "                        // maps (~700 KB). Needed only in the panel, loaded on entry to it."),
    ("                        // panel. Without this exception the  group below claims it -",
     "                        // panel. Without this exception the `vendor-ui` group below claims it -"),
]

for old, new in SWAPS:
    if old not in text:
        raise SystemExit("  [!!] not found: %s" % old.strip().splitlines()[0][:60])
    text = text.replace(old, new, 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  repaired the eaten comment and translated the two blocks above it")
