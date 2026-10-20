#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Teach `/etc/litellm/strip_thinking.py` to strip DeepSeek's own tool-call token family, not just the
XML-ish one it already knew.

Measured 2026-09-22 (`rig-model-2026-09-22-deepseeks-own-tool-markup-reaches-the-panel`): sweeping every
canvas room's events for `｜` (U+FF5C, full-width bar, not the ASCII pipe) and `▁` (U+2581) found 39
occurrences of one marker, `<｜DSML｜ calls>` - every one of them in the `thought` field of an `ActionEvent`,
and every one of those events still carrying its parsed `action`. Source: `deepseek-ai/deepseek-v4.1-flash`,
which headed six lanes (`code`, `review`, `reasoning`, `plan`, `bulk`, `fast`) until `model-guard` demoted
it the same day. DeepSeek's real special tokens are `<｜tool▁calls▁begin｜>`, `<｜tool▁sep｜>`,
`<｜tool▁calls▁end｜>` and friends; what surfaced is already a mangled remnant of that family rather than a
well-formed token, so a literal-string list (the shape `MARKUP` already uses for `<tool_call>`,
`</function>`, …) would miss the next variant exactly as it missed this one. `DEEPSEEK_MARKUP_RE` below is
a bounded pattern instead: a `<...>` span no wider than a real token, carrying `｜` or `▁` somewhere inside.
Checked against captured real samples (the literal `\n\n<｜DSML｜ calls>\n`, the well-formed
`<｜tool▁calls▁begin｜>…<｜tool▁calls▁end｜>` family, and ordinary CJK prose that uses `｜` as legitimate
punctuation with no adjacent angle brackets) before this script was written; see the sibling
`.scratch`-run proof in the task's own record, not shipped here.

Where it strips, and where it only logs: `async_post_call_success_hook` already had one guarantee worth
keeping - it edits `message.content` (display text) and never touches `message.tool_calls` (the parsed
action). The new DeepSeek pass keeps that split explicit rather than accidental: it strips only when
`message.tool_calls` is truthy, i.e. exactly the case measured - a marker beside a call that already
parsed. When the marker is present and there is *no* parsed action, that is a different bug (the whole
call arrived as text with nothing structured to show for it) and the opposite fix (do not delete evidence
of an attempted call) - so that branch only logs.

Idempotent: a second run sees `DEEPSEEK_MARKUP_RE` already defined and does nothing. Syntax is checked
(`ast.parse`) before anything is written, the previous file is kept alongside as
`.bak-model-deepseek-markup`, the write goes through a temp file + `fsync` + `os.replace`, and the
original file's mode is preserved on the replacement (the temp file is created before the target exists
in some deployments, and `open()` alone would hand it back a fresh, narrower mode).
"""
import ast
import io
import os
import shutil
import stat
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else "/etc/litellm/strip_thinking.py"
BAK = HOOK + ".bak-model-deepseek-markup"

MARKER = "DEEPSEEK_MARKUP_RE"

FUNC_ANCHOR = '''    out = re.sub(r"</?parameter[^>]*>", "", out)
    return out
'''

FUNC_NEW = '''    out = re.sub(r"</?parameter[^>]*>", "", out)
    return out


# DeepSeek's own tool-call token alphabet, built on U+FF5C (full-width bar `｜`, not ASCII `|`) and
# U+2581 (`▁`, SentencePiece's word-boundary glyph): `<｜tool▁calls▁begin｜>`, `<｜tool▁sep｜>`,
# `<｜tool▁calls▁end｜>`. Measured 2026-09-22 (rig-model-2026-09-22-deepseeks-own-tool-markup-reaches-
# the-panel): 39 occurrences across every canvas room, all in the `thought` field of an `ActionEvent`,
# all beside a call that still parsed - what surfaced was not a well-formed token but a mangled remnant,
# `<｜DSML｜ calls>`. A literal list would have missed that remnant exactly as it missed this one; the fix
# is a bounded pattern over the family's own shape - a `<...>` span no wider than a real token, carrying
# `｜` or `▁` somewhere inside - not a list of the one string actually seen.
DEEPSEEK_MARKUP_RE = re.compile(r"<[^<>\\n]{0,40}[｜▁][^<>\\n]{0,40}>")


def _clean_deepseek_markup(text):
    """Текст без залишків власної розмітки DeepSeek. Порожньо краще за рядок токенів."""
    if not text or not isinstance(text, str):
        return text
    return DEEPSEEK_MARKUP_RE.sub("", text)
'''

HOOK_ANCHOR = '''    async def async_post_call_success_hook(self, data, user_api_key_dict, response):
        # Спершу прибираємо розмітку викликів із тексту: інакше `</function>` доїжджає до чату.
        try:
            for choice in (getattr(response, "choices", None) or []):
                message = getattr(choice, "message", None)
                if message is None:
                    continue
                content = getattr(message, "content", None)
                if isinstance(content, str) and any(tag in content for tag in MARKUP):
                    cleaned = _clean_markup(content).strip()
                    message.content = cleaned
                    print("strip_thinking: прибрано розмітку викликів із тексту (%d символів)"
                          % (len(content) - len(cleaned)))
        except Exception:                                    # noqa: BLE001 — відповідь важливіша
            pass
'''

HOOK_NEW = '''    async def async_post_call_success_hook(self, data, user_api_key_dict, response):
        # Спершу прибираємо розмітку викликів із тексту: інакше `</function>` доїжджає до чату.
        try:
            for choice in (getattr(response, "choices", None) or []):
                message = getattr(choice, "message", None)
                if message is None:
                    continue
                content = getattr(message, "content", None)
                if isinstance(content, str) and any(tag in content for tag in MARKUP):
                    cleaned = _clean_markup(content).strip()
                    message.content = cleaned
                    print("strip_thinking: прибрано розмітку викликів із тексту (%d символів)"
                          % (len(content) - len(cleaned)))
                # DeepSeek's own token family (`｜`/`▁`) leaks the same way - see DEEPSEEK_MARKUP_RE
                # above. Stripped only beside a call that already parsed (`message.tool_calls`): with no
                # parsed action, the whole call may have arrived as text with nothing to show for it,
                # which is a different bug with the opposite fix - logged here, never deleted.
                content = getattr(message, "content", None)
                if isinstance(content, str) and DEEPSEEK_MARKUP_RE.search(content):
                    if getattr(message, "tool_calls", None):
                        cleaned = _clean_deepseek_markup(content).strip()
                        if cleaned != content:
                            message.content = cleaned
                            print("strip_thinking: прибрано DeepSeek-розмітку викликів із тексту "
                                  "(%d символів)" % (len(content) - len(cleaned)))
                    else:
                        print("strip_thinking: DeepSeek-розмітка викликів без розпізнаного виклику - "
                              "не чіпаю (можливо, весь виклик прийшов текстом): %r" % content[:200])
        except Exception:                                    # noqa: BLE001 — відповідь важливіша
            pass
'''


def main():
    src = io.open(HOOK, encoding="utf-8").read()

    if MARKER in src:
        print("вже застосовано - нічого не роблю")
        return 0

    if src.count(FUNC_ANCHOR) != 1:
        print("не знайдено рівно один якір для кінця _clean_markup (%d) - нічого не міняю"
              % src.count(FUNC_ANCHOR))
        return 1
    if src.count(HOOK_ANCHOR) != 1:
        print("не знайдено рівно один якір для async_post_call_success_hook (%d) - нічого не міняю"
              % src.count(HOOK_ANCHOR))
        return 1

    new = src.replace(FUNC_ANCHOR, FUNC_NEW, 1)
    new = new.replace(HOOK_ANCHOR, HOOK_NEW, 1)

    ast.parse(new)  # syntax checked before anything is written

    for must in (MARKER, "_clean_deepseek_markup", "tool_calls"):
        if must not in new:
            print("правка неповна, немає %r - нічого не міняю" % must)
            return 1
    # The existing guarantee (strip only display text, never the parsed call) must still hold in source:
    # `message.tool_calls` itself must never be assigned to anywhere in this file.
    if "tool_calls =" in new or "tool_calls=" in new.replace(" ", ""):
        print("правка чіпає tool_calls як призначення - нічого не міняю")
        return 1

    try:
        mode = stat.S_IMODE(os.stat(HOOK).st_mode)
    except OSError:
        mode = None

    if not os.path.exists(BAK):
        shutil.copy2(HOOK, BAK)
    tmp = HOOK + ".tmp-deepseek-markup"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(new)
        fh.flush()
        os.fsync(fh.fileno())
    if mode is not None:
        os.chmod(tmp, mode)
    os.replace(tmp, HOOK)
    print("записано; попередній файл - %s" % BAK)
    return 0


if __name__ == "__main__":
    sys.exit(main())
