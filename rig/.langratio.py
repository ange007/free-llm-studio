# -*- coding: utf-8 -*-
"""How many of each form's *text* fields are translatable.

The rule the owner wants is "most of the text fields", not "at least one" and not "all fields": a slug or an
identifier is text and is never translated, so counting every input would answer the wrong question. This
counts the text-carrying input types (text, textarea, editor) and how many of those carry `multi_lang`.
"""
import glob
import io
import os
import re

ROOT = "/opt/data/cloud/mega/Domains"
TEXT_TYPES = ("addText(", "addTextarea(", "addEditor(", "TextInput::create(",
              "TextareaInput::create(", "EditorInput::create(")

paths = []
for app in ("kontrl", "vicus", "libs/php-foundation"):
    paths += glob.glob(os.path.join(ROOT, app, "app/Http/Controllers/Api/Admin/**/*.php"), recursive=True)
    paths += glob.glob(os.path.join(ROOT, app, "src/**/Http/Controllers/Admin/*.php"), recursive=True)

rows = []
for path in sorted(set(paths)):
    text = io.open(path, encoding="utf-8", errors="replace").read()
    if "getInputs" not in text:
        continue
    # One entry per declared input, in order, so a `multi_lang` can be attributed to the input above it.
    chunks = re.split(r"(?=addText\(|addTextarea\(|addEditor\(|TextInput::create\(|TextareaInput::create\(|EditorInput::create\()", text)
    total = 0
    translated = 0
    for chunk in chunks[1:]:
        if not chunk.startswith(TEXT_TYPES):
            continue
        total += 1
        head = chunk[:400]
        if "multi_lang" in head:
            translated += 1
    if total:
        name = os.path.relpath(path, ROOT)
        rows.append((translated / total, translated, total, name))

rows.sort(reverse=True)
print("%-6s %-10s %s" % ("share", "text flds", "form"))
for share, translated, total, name in rows:
    mark = "  <- majority" if share > 0.5 else ""
    print("%5.0f%% %2d of %-4d %s%s" % (share * 100, translated, total, name, mark))
