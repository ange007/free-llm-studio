# -*- coding: utf-8 -*-
"""My own insertion was off by a newline, and the test caught it before anything real was written.

Run against a copy of the policy, `enable("sambanova")` produced

    - llm7- sambanova        # added from the panel on 2026-09-09

- the new item was appended to the *end of the last item's text* instead of after the line that holds it,
because `list_items` returned the offset of the last character rather than of the newline that terminates
it. The list then parsed as one item called `llm7- sambanova`, which is also why the second call did not
recognise it and appended again.

Both functions now speak in one unit: `insert_at` is the index of the newline to insert **before**, which
is the same thing for an empty list (the newline after the key) and for a list with items (the newline
after the last one).
"""
import ast
import io

TOOL = "/usr/local/bin/provider-apply"
text = io.open(TOOL, encoding="utf-8").read().replace("\r\n", "\n")

start = text.find("def list_items(text, key):")
end = text.find("\ndef enable(provider, item):")
assert start > 0 and end > start, "the helpers are not where they were left"

BODY = '''def list_items(text, key):
    """(names, indent, insert_at) for a YAML block list under `key`, as written - not as assumed.

    `insert_at` is the index of the newline a new item goes **before**: the newline after the last item, or
    the one right after the key when the list is empty. Getting that wrong appended the new name to the end
    of the previous one - `- llm7- sambanova` - which then parsed as a single item and defeated the
    idempotence check as well.

    The indentation is whatever the file uses. This policy writes `enabled:` items at column zero while the
    previous version of this code looked for two spaces, read an empty list, and produced an invalid
    document every time the panel tried to enable anything.
    """
    head = re.search(r"^%s:[ \\t]*$" % re.escape(key), text, re.M)
    if not head:
        return None, "", -1
    names, indent, insert_at = [], None, head.end()
    cursor = head.end() + 1
    for line in text[cursor:].split("\\n"):
        line_end = cursor + len(line)
        cursor = line_end + 1
        if not line.strip():
            continue                                              # a blank line inside a list is allowed
        item = re.match(r"^([ \\t]*)-[ \\t]+(\\S+)", line)
        if not item:
            break                                                 # the next key: the list ended above
        if indent is None:
            indent = item.group(1)
        names.append(item.group(2).rstrip(","))
        insert_at = line_end
    return names, ("" if indent is None else indent), insert_at


def add_to_list(text, key, value, comment):
    """Append `value` to the block or flow list under `key`. Returns (text, note); note is None if present.

    Both forms exist in the wild: `enabled: [a, b]` on one line, and a block list with a comment per line
    explaining why each provider is there. The block form is documentation, so it is appended to rather
    than rewritten.
    """
    flow = re.search(r"^%s:\\s*\\[([^\\]]*)\\]" % re.escape(key), text, re.M)
    if flow:
        have = [name.strip() for name in flow.group(1).split(",") if name.strip()]
        if value in have:
            return text, None
        return (text[:flow.start()] + "%s: [%s]" % (key, ", ".join(have + [value]))
                + text[flow.end():]), "%s += %s" % (key, value)

    names, indent, insert_at = list_items(text, key)
    if names is None:
        return text, "could not find `%s` in the policy - add %s by hand" % (key, value)
    if value in names:
        return text, None
    line = "%s- %-16s # %s" % (indent, value, comment)
    return text[:insert_at] + "\\n" + line + text[insert_at:], "%s += %s" % (key, value)

'''
text = text[:start] + BODY + text[end + 1:]
ast.parse(text)
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  the insertion happens after the line, not inside it")
