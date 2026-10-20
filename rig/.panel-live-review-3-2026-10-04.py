#!/usr/bin/env python3
"""Install the live-review-3 fixes of the panel pages (Зараз, Потребує мене, the task page, Проєкти) on devtools (LXC 109).

What it carries: the panel's own files (panel.js, cards.js, review.js, review.css, pages now / inbox / task / projects) and
`/usr/local/bin/rig-autodispatch` (it writes a reason `code` on every held group of `last.json`; the queue on Зараз words it).
The rigcore half (panel.stages, panel.holds, ending, inbox, now, projects, states, taskpage) is NOT here: it goes first, by
`devtools-stacks/rig-core/install --ref <sha>`. Then this script, then `systemctl restart review-server` (the operator's).
The next rig-autodispatch tick (a few minutes) writes the codes: until then the queue shows the dispatcher's sentences as before.

The live files are those committed in 1feb133 (what the Projects install left on 109). A file is replaced only when its live md5
is exactly that; the md5 of the target means "already installed"; anything else is drift and nothing at all is written. A change
travels as anchored hunks applied to the live text (an anchor found other than once is drift too), and the result must have the
repo's md5. A `.bak-panel-live-review-3-2026-10-04` copy is kept beside each file it replaces.

    python3 .panel-live-review-3-2026-10-04.py            check, change nothing (exit 1 on drift)
    python3 .panel-live-review-3-2026-10-04.py --apply    write
    --root DIR                  prefix every live path (tests)
"""
import argparse
import base64
import gzip
import hashlib
import json
import os
import shutil
import sys
import tempfile

SLUG = "panel-live-review-3-2026-10-04"

# (live path, md5 live now = 1feb133, md5 after = the repo's file, payload key, "file" | "hunks")
ENTRIES = [
    ['/usr/local/share/review-panel/panel.js', '5e121c0575de04ffe4a12f68f2b4f89d', 'b1a89f75f4e621c920009412a2c64449', 'review_panel_panel_js', 'hunks'],
    ['/usr/local/share/review-panel/cards.js', '1c59810f8ce9712571cb291835587c93', 'f70bb7884e59dc7fa6b552119586494e', 'review_panel_cards_js', 'hunks'],
    ['/usr/local/share/review-panel/review.js', '5a8cc2f354955021f1470f1012c40c4e', '6a24e7d85e9722afd4991021251ee707', 'review_panel_review_js', 'hunks'],
    ['/usr/local/share/review-panel/review.css', 'eee95c07ccf3cf1ed71dd2ba2bf3b39e', 'd6cac893a417f2419143f26a72235b7c', 'review_panel_review_css', 'hunks'],
    ['/usr/local/share/review-panel/pages/now.html', '0f5b13c7f9fe8d696e832a17e473ac03', 'e6234c6987c93c74f1876c93856df64c', 'review_panel_pages_now_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/inbox.html', '45d28031bf2e78abfa0577e5116bac97', '69a089cacdeafa60761a120aa857fc12', 'review_panel_pages_inbox_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/task.html', 'aa8f4226a5da9e06b43c34eb7de0dd3e', '8a7f4ba609cb940c77bf5c0a3451415f', 'review_panel_pages_task_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/projects.html', 'e46ec88c4063f21dd91b297bece09013', '19d0b4f0fe806638663faf481d4b694b', 'review_panel_pages_projects_html', 'hunks'],
    ['/usr/local/bin/rig-autodispatch', '2dc210dd61ef53b2282ac78e6e067c27', 'f036a49321d647787719d1d62bdae076', 'host_scripts_rig_autodispatch', 'hunks'],
]

PAYLOADS = {
    'review_panel_panel_js': (
        'H4sIAAAAAAAC/+1UwW7bMAz9FS4YUhtzbOzaIit66K3Yiq07xSmqyHQkRJEMSW4aLPn3kbKzFOuww867xKBEvvf4yGixmAAc86vaHmtb26qCB6UDtNog0Nc40WADIoAA'
        'aUQIWkKQXncRVnuICqF1vYdOWDT0u8ZQQINGr9CLiGYPGecoJBQP0m23aGNiCWIfYKf2lxCU8ESxNm4lDJVbF4ls65reYF7CDXx2DULEEEFvO+ejtuvE3PUeR1GtRl9Z'
        'N2uIaIa2CYmj7a2M2lkSv3LPqR+ucxYBXyR2fAczWPfCc5PBgY4glbDUBstQzNQ6n6pW3u0C+oJEa6nA4jP62k4K+N2/m+QDuA4tge50VPB03Rmh7fzj0+BHioB7OcGF'
        'je4GdQ9334AkNDNS7HPYINIF6SKpTLkHo+0GtI1uMIGdvyTD+DjxM6PrI9fsXG+ahDbkog8Ew8AwljMb6yDAFG9109DkXUuIO2E2dOhdv1YjFxlTwhfyjzENwbA7Z1nF'
        'IEDR6Jlj8IHmTv5C43FHmi4TkvLY8jhoIzqDkX1SOCgY2gvQBzrNBETRFSRmg/uVYxxBI30WPDo+HvVKo+UmL2ur26xaXE+Xo9/Z9PA+r0pensw4mcrKgMJLlec/aguk'
        'wNJiscv3aShzbsdGmH+CdH/KSLLGyzIKv8ZYSuMCr+V0+sfzrJ6IBXf6OL+oLpb1hLeEEUnku4R3OED1WNdVJjp9CJHkyZzCk2BKKQnvJkavV31EAmQ4Aspz8Bh7b69e'
        'a+y9IYmWfP7+9e5v5QX8MsN5vdb2tTJCGS26F15sQ6lEoNLkKFOPtgC8SQwYz4kF1JOP554hOcgpb/UUCaoTUVmxRfjwCnkMSII6IR35c0zBop6kyQ9son8Zo2VJe3kr'
        'pMoSIM2ycbLnt6cUTXPLs7rTIdIf1KeM4rwABUTfY/7/QfzXB3G5/Anb7MnTUwYAAA=='
    ),
    'review_panel_cards_js': (
        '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'
    ),
    'review_panel_review_js': (
        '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'
        'bv4XQFEPNmIgAAA='
    ),
    'review_panel_review_css': (
        'H4sIAAAAAAAC/+1V7W6bMBR9FavSpKaK02T9UGVre5EsPwy+gFVjI9sEMtR33zUQmjRp12napH38QXBtn3vvOeea9fpi4bY0WKvXwilBKwfeg/wUXA2bLhHpY+5sbSTb'
        'CndJqQ+0BJeDSDTQJJ/xxDoJjqZWW3dmz+zpi9knYFL5GJPd4W6pygnFh50GJoUvQPK0dh53GRuo0No2IBHr+oqEAkhqJZDEtoyoQHzqrNaeeCWhETtPlImvuORBZ/P+'
        'QCVyIAa24Ii04DnRymCgLhNwflxonKjI1TUWHOE7i7EM89KWiTpYnlkTaCZKpXdj6dhXaY2dDUtefQW2+ri4q1oe0WkBKi8CWy3u7jhtIHlUgU6gQ9HK5CzYOi2exqxk'
        'oQ11tumQq0qLHcudkjw+aIASIwEi13VpPLu9rVrSP0rRYtQEMIGXytBGyVCw1XL5Yc9iZRUuu+c0dj6+mC5AGylWuWEuVswrISVWRvsv9oD9nAjWFAor8ZVIARWKzPHa'
        'RwVBQxowZOA5V9odbkeH7TOwJVktsf4lwS7i/ghEI3meHNPxXQaUQRIul/NV5mbnkU6qoH3ZkyLxiwmzawpwcB6iqM1jd9y6K4V+HeNiTv7P1yvz9Q6Hj6oe2LvXl78c'
        'zfg9VEkTKMRWWYdL8YhQhsfjBxPxy+cY4dIaulK4XBkW3TmY/Ah+8PtPjPwr1PxV49+9aYu3hv0PvzY2c7K+ICRaKVMakSSglbX/7OsSfbWbvJJpaHkvHkX40rMUotAT'
        'w/ej+w69d3NO0WOj9DYafX9734tDRklOTEz2bdqpqlF/8i41bh6O/2DDwR+UdAB5oeaU33THnt53NN7Q/xTR5++N30z6ZvMNQ6jc7HkKAAA='
    ),
    'review_panel_pages_now_html': (
        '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'
    ),
    'review_panel_pages_inbox_html': (
        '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'
    ),
    'review_panel_pages_task_html': (
        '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'
        'V6/+F/dtVqxIRAAA'
    ),
    'review_panel_pages_projects_html': (
        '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'
    ),
    'host_scripts_rig_autodispatch': (
        'H4sIAAAAAAAC/+1XS4/bNhD+KwMXi8io7SYbYFE43VMToIcCObQ329DS4khiTJMGSa0iFP3vnaEeXvmxQYA9pMDaB9vkvOebb+TVagKnr2Q9CaXy4LMSZaXRvfGghQ8g'
        'QsD9IUAulEa5nsxgPcms1TbP15PpbG0umcJHdA3pG4RodS8aqDwCfQ1ih6Y1w/c+zSutr1sKJcKB5DTUttISjA2tcjxM0TnrWJtlIROG7mGL4FB0sYpKqpBWhk/EViMJ'
        'T9eG3xJz8KJJAn4N0+XakPhrXej9E/xdRklvDQgKzO/AOjg4+wWzwLGWSB63ItvNQHgSyaxESJwqMutwESNYlFZLyqpyxoMiLRMscNC2NrGI9MmFKCpR4HTJV+w5V45q'
        'axClRshtZSRpRj2PJqDJEB66QNLKc9zJ9AF+gYcvlSww5Vj5wCE7RrmAT7HigzJZargcnQSUFL81+IF9i6OYoTNqTqCme064dorabaBWoaTLNmFBwR3b4Etbc6YenKiB'
        'MbVYmz8+//kx/f3zx09/wT0kPZaoUF0BHB6sV8G6pm0KnaV81neOu7YXboeSvDihNeq5Fzl2re4Ksa18Q51sL84BQ3Zq63bKFByuo05ptVfh3EbvFWk0Yt0jimKeFEjJ'
        'BrheDr3Vjz3mewMD4i6472TmmSCwy7nDnD9PAiA4dbPTZy6gIOSc1sjYtODoL3pihVppDVHf+Bpdq0UX46GIXdxTHYCAuXXCZCXkzu4HJ+3tFT8MCpqOvorO2n1qTdrK'
        's4DGPER05EQPUBH6K2aQp7PH9NFcsW9Qca+ADc9tFSgYnEe1Nz4iYjzEO0PI6V0zC81jKb/BSW0V8FHJCPoY6UGEssMiTY4WhzPrJQ0twYOlPZWwI58xuRx127OLvoXm'
        'SxrHaNGPNAcoxvHd2q89DcQgmS5VtuvLSTJSZddaRWNduUdsZi0mqBfUc5sDz0SrH6xNt6rofXp2qkJDbtr7rZBpf3i9jgQew9NKROEGEMXD3vAQP22dlhQ9bLU9JjL8'
        'uOZDZBkeguBuZRQNRWTN4Ot42TskNvTEojTCIDFTfpCuhQk+PaDz1lyjjFLRRPDmCzxP9tBvJ4n0VfrxHmW2T5kVk7pseJmylfWE37xMIl+2gbDkQLQfogzUJXErpdfx'
        'PjXn4cicDxyE4llbtAZb4x2BGyLaJBnstxZmrUNSekLAKu/t0zlHOYvOrz0MbGZwfExiXQJPu3GW42p1bLYQB64LcwPczG9/9XAj4+5M/BT8TtGtXMIN1Q1uIOlYbwYa'
        'TeJoc1A0HNN0bJsXbbptFh4DBSgqTbkOqm0O/wwUup4sYbjkBjZ8Qh+r5bu7t5tIBiJgEZl0Cf33Sw8Y33gxq1QmOnwbB4iBxr9Wm3+nq+F2Az/fHxMcuwm0zJpVH8Nz'
        'khlNkDIVHk8ZQryM7iFuvi5nvygw9NWZ8hPLajN+qHvt4lkXJbKR8fTO/lf9Hc3pYJOeWZQk575vaEIbfnesOsVBeY5+noSF2p9i5HmczO9u/TkyyDIVTBGnb1bLu9vN'
        'RYDwq3C2OlDKLwqW7wfFCUAuIe15eFzJ7AQ1787FaDoZIb10Z3Qzhd/g/fJyIqeyfVeeFH16+X/dK0Bemk1egFl+QOhsNv8BSDnt6S0RAAA='
    ),
}

def payload(key):
    return gzip.decompress(base64.b64decode("".join(PAYLOADS[key]))).decode("utf-8")


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def patched(text, hunks):
    spans = []
    for old, new in hunks:
        if text.count(old) != 1:
            raise ValueError("anchor found %d times: %r" % (text.count(old), old[:70]))
        spans.append((text.index(old), len(old), new))
    spans.sort()
    for (s1, l1, _a), (s2, _b, _c) in zip(spans, spans[1:]):
        if s1 + l1 > s2:
            raise ValueError("two hunks overlap")
    for start, length, new in reversed(spans):
        text = text[:start] + new + text[start + length:]
    return text


def backup(path):
    bak = path + ".bak-" + SLUG
    if os.path.exists(path) and not os.path.exists(bak):
        shutil.copy2(path, bak)


def write(path, text):
    backup(path)
    mode = os.stat(path).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--root", default="")
    args = parser.parse_args()
    where = lambda live: (args.root.rstrip("/") + live) if args.root else live
    plan, drift = [], []
    for live, before, after, key, kind in ENTRIES:
        path = where(live)
        try:
            text = read(path)
        except OSError:
            drift.append("%s: cannot read" % path)
            continue
        have = md5(text)
        if have == after:
            print("  [ok] %s already installed" % path)
        elif have != before:
            drift.append("%s: md5 %s, expected %s (1feb133) or %s (installed)" % (path, have, before, after))
        else:
            try:
                plan.append((path, patched(text, json.loads(payload(key))) if kind == "hunks" else payload(key), after))
            except ValueError as error:
                drift.append("%s: %s" % (path, error))
    for path, new, want in plan:
        if md5(new) != want:
            sys.exit("%s: the payload is not the repo's file (md5 %s, expected %s)" % (path, md5(new), want))
    for line in drift:
        print("  [!!] DRIFT %s" % line)
    if drift:
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    if not plan:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for path, new, _want in plan:
        if not args.apply:
            print("  [ ? ] %s would be replaced" % path)
        else:
            write(path, new)
            print("  [->] %s, md5 %s" % (path, md5(read(path))))
    if args.apply:
        for live, _before, after, _key, _kind in ENTRIES:
            if md5(read(where(live))) != after:
                sys.exit("%s: not the repo's file after install" % where(live))
        print("installed: every file has the repo's md5; now restart review-server")
    return 0


if __name__ == "__main__":
    sys.exit(main())
