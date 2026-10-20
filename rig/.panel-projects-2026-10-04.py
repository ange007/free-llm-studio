#!/usr/bin/env python3
"""Install the Projects page (slice 5 of the panel redesign) on devtools (LXC 109), over what 57a2144 left there.

`/projects` (`GET /api/projects`), the shared card's reason words and links (`cards.js`), the task page's file card, its
depends-on line and its "clear the mark" button, the nav entry Проєкти, and the deletion of the old `/tasks` page and its
modal: `/tasks` now redirects to `/projects`. `/api/tasks` is untouched (the bridge's sweeps read it). Order matters: the
rigcore half goes first, by `devtools-stacks/rig-core/install --ref <sha>` (it carries rigcore.panel.projects, and the inbox's
and the task page's two added keys); without that release review-server answers `/api/projects` with "not installed" and the
rest of the panel is unaffected. This script writes files only; the restart (`systemctl restart review-server`) is the
operator's, after both halves are in.

The live files are those committed in 57a2144. A file is replaced only when its live md5 is exactly that; the md5 of the target
means "already installed"; anything else is drift and nothing at all is written. A change travels as a whole new file or as
anchored hunks applied to the live text (an anchor found other than once is drift too), and the result must have the repo's
md5. A `.bak-panel-projects-2026-10-04` copy is kept beside each file it replaces or deletes (`pages/tasks.html`).

    python3 .panel-projects-2026-10-04.py            check, change nothing (exit 1 on drift)
    python3 .panel-projects-2026-10-04.py --apply    write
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

SLUG = "panel-projects-2026-10-04"

# (live path, md5 live now = 57a2144 or None for a new file, md5 after = the repo's file or None for a deletion,
#  payload key, "file" | "hunks" | "delete")
ENTRIES = [
    ['/usr/local/share/review-panel/panel.js', '11ab342b24e0d8ea5f6effdb52b202ce', '5e121c0575de04ffe4a12f68f2b4f89d', 'review_panel_panel_js', 'hunks'],
    ['/usr/local/share/review-panel/cards.js', 'f791d1e5396d5d73b278d9c973fbabd8', '1c59810f8ce9712571cb291835587c93', 'review_panel_cards_js', 'hunks'],
    ['/usr/local/share/review-panel/pages/inbox.html', 'bd41a779d5f3b6402da6761b69139598', '45d28031bf2e78abfa0577e5116bac97', 'review_panel_pages_inbox_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/task.html', 'd10642891c86a86f92d4739ae44c1200', 'aa8f4226a5da9e06b43c34eb7de0dd3e', 'review_panel_pages_task_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/settings.html', '43e7893eb0941bdc1d910f544dc639df', '85b7de32717337aa265d1563c842de1b', 'review_panel_pages_settings_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/dash.html', '9fb23a76fe6a207de97b6ee43e666736', '926e37081eb3736a9f983b8ea6de8ca1', 'review_panel_pages_dash_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/projects.html', None, 'e46ec88c4063f21dd91b297bece09013', 'review_panel_pages_projects_html', 'file'],
    ['/usr/local/share/review-panel/pages/tasks.html', '40cce30cee6dda6b9123474b3deaf99b', None, None, 'delete'],
    ['/usr/local/bin/review-server', 'cb546c0c37f9b3796cdff822441635a0', '4943f675dbc01882f404249d33058501', 'host_scripts_review_server', 'hunks'],
]

PAYLOADS = {
    'review_panel_panel_js': (
        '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'
    ),
    'review_panel_cards_js': (
        'H4sIAAAAAAAC/9VVXW8TRxT9K7d5ILZwzbuRQahQUQmVlg/xEEdm2R17t7Zn3JmxTWQsBZBoK1XwUgWprzz0NUqJgkIT/sLuP+q5M7uO17EpfUEikHh899yv'
        'M/fc3draIPzotlZq0BZaK92g1kb6Z7aX/pOepPvZs3Sf0qN0Pz1ID7Pd7Nf0Xfoe5qfZ75R+SE+BYsNxepq9rFG2RzrpUvY6e03wPvSQAwQ5he/L7I96a6NW'
        'ZDN2FPbWZEP8Z/B4lf7N2dirJbnQoG3FY+ucAE/fZnvZU1fPs/Qdhw7aQb+vJg7wFqmPUPYpAO/OAFp0RkY4xAHyvkVmlLiIGAjd9YCjsusw0L0Fx+OcCf+8'
        'JYH5sti02vcaOb/XTCjAv2TPad75qcsB4DAAa0tADn/Cfz7g2/P0KNsr0J3kMcoayWhVRR+yXRxfcAfkrzG3gZVj/AUJhK+H6cGmo2HXRT8BbOpimlmRhjv/'
        '1AxH86oPs5clDrQYJ2LS1iMpE9l18V4AenhWRJEvEkOB/G0lHeovPEbBeRKaKjmv7FFfhT0RnUM2aDqJd2Y56ueRGOWkviFX2S6z2KD0eKEhsPEb3z5GALZ9'
        'f+/lG2wrf/dvimme3yD+vSK28FQ5Lk6yvRox2Xy9y7ADl/fY5cJvw00g1wTYezQKueGCvhRBbtdo9YK7FwtiC+E6RUSJpECSe4pDRJYfo/FICUNSWdLC6h1K'
        '7ErFzYMlhpxxFT0GmZYIcYdlDvxpqW93KLfMnx/dOp+rxdISYZwNTI9x3np+fyxivHXl1lhMOVG6B2mSkr5uJ9hNQ2EcyK4wqJe91q6Ha+sCcRn/sQruOAv7'
        '5sbVu+BBkFhDHZC7fgs4zLoF8GN+ksoXuyPsWpkzNe47hUpGiU2UNBRoNlp3ucHIqq89AoVz9uK6ndHgmvHfiH7n847qXI8znxPlG0tjatJ0dtmbbj/6SYS2'
        '3hM7phLWtQiMkvVxoA09eQJUtQ6ObwRhXOlR8wpNabzV24a/MGEZDnP1Ms2qedit1sYkDiwX1trAuKPE7TWhylkvXKDluHSVL1okXXk+JXHDrY2FzNDVSMuz'
        'IKGKBDWbTWbVgBdEYw842go4beN4sYyu0dgHA2v8cekSFeKABtRE8lhHUEHip7oPUYwCvntLE41e2Tqooeh+xCOGbztuXDDakZAhEvACYNcw0NEmS9cYBKif'
        'bZdZqRlf3APOOqdgucRrOcrFNUKPhaZuMBYUYFbJscCjKkeDR0KjeGfG6FmuqIEzizPvr/IQCnjop9jYwGKCi4FmRfOIV4kXW547b6PycO6FKEJvmmrdk81C'
        'zYuYJDZm1TkOqRIUvEKahpVFccB68YWwRBDD0S9C9tjMHcFnnjyfDYet0QDDj/VrVJ0fd0YydEEXGcz5m57XBG6eZ7BJOYancWHgql4TNd/IGSpXCltXqMp5'
        'fkRGn6YePmGRrZfRebGs1wgQFd/3EEsleUyqwzktq4ET8ed2QVBBEfOLPLaS+1ykklj4J+lUHOoryK2EqhaTzI9zeHnEXYXliX4QC4jGDyZPW/FSUXgRsK54'
        'SPLhGbL8JrGQrMHYjTY/qZHoGzF/9WwaNxS+nRj18fZhEqEpjs2b4RIDr4ZJ1HSLAeJA+ffvfPeNGgyVhFwqHuxZ9WiHlHhr3b9z664IdBj/EOhgYCrToVY8'
        'CA1kyI81Vwkb+NPdyGffMe61wFlz7qexHfQ5VUfddKdJohEAL+CaI/vbpI+vd298f71GN2/fus7vjlm1wrXzvvrfkbxsGvnnPafbBYHW3N1gQ3UV9lJXsHFd'
        '+u3tfwFdoz4iUw8AAA=='
    ),
    'review_panel_pages_inbox_html': (
        'H4sIAAAAAAAC/91SwU7jMBD9lVGERCJCsmdowqGXrsRKiIUTrpDlDI3ZxI5sU3aF+HdmnLQUFSFxgMPmkvHMe+P3xnNzk8Det0bXaBVOQCQNKt2gSHLgyGtr'
        '3mZXco0PA+fGSCTPp8Ioa3wgRpC6Wzi8gwoUVDWowlnbwxnByyD9nzNqU4kEjgCJ0+D15c+57Qdr0IR0BGdwIgxsCRFs8BGuL89/o3SqvZBO9j59Gpy9Rxat'
        'iinMgSmc4P9zthWmpGsWoe82suZ09kVLmVTlO7JTlb2StLmz+6RN9l2iMDShr5vvxzam0+dt7BHJxjIHXpSDVCROr45bkWRFwL9hbk2gt6JmgUr6loqs+olc'
        'UFh0aFahjZMfyavjiMjoQoNucfXrnKiM7OWQOtYjklmj16A66X1FD/lYxyf3QQact5pQRYxzQvJVfK8PtxE0lbKMYurjB2lGNnpFvGktxiqUMJPALqvDiNl5'
        'PTdCDnfJvEJT31LWszI2n5WktWY/91ablBW9esV+CP+41uqmQUNGO73GON00m0YDNfw43azJ/zzdnaX6/ukuly/U7/6m5wQAAA=='
    ),
    'review_panel_pages_task_html': (
        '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'
        'iQ3CZHm8bt78L3QyQkSJJwAA'
    ),
    'review_panel_pages_settings_html': (
        'H4sIAAAAAAAC/4uOVlJQsClOTS7JzM+zi8lTAAKbAoXknMTiYtvi0iQ7m0SFjKLUNFv9ksTi7GKFzBTbgqL8LKD6Yt3c/LLUFDsb/UQgLgDrtdFHmKSko0Cs'
        '0TATSTE9NhYAIRPtiLsAAAA='
    ),
    'review_panel_pages_dash_html': (
        'H4sIAAAAAAAC/91Ty24TMRT9lasIkUQNDexQmxQhWIBoAbVhlWQxmXEa0xk72B5KVFXqAwl2bFBY8AFso0Dog5RKfIH9C3wJ1+OZlD4oGypFZDW5j3PuOfe6'
        'Xs8B/pQn1+QcNHL6gx7oL3pg3ph+I1dyiZW4leSGpo+5Q7Ol982O6YN5jcUH+pveh4D7sly7u/JopQR6D8MnVT+33mOakTLiNdiE7UmXsJogxCKbXbOtR4Dg'
        'I2wb6aH+7lCSScBSvdOHYOP6CNn0MX4M8xi0RUeYvy48IeahnEBPiF7EJCZO16cE+rNtHmMzMuHcI31gRYY0osqVfUSJY9M3O3r/JJPpP8aWAaYsIQ48NrsO'
        '8ABwqoF5i2Ec0dZsJzXINNJfEyMbDNH+L6u7gj8nvppSt5slOHPatfQ0ThnN0Rpo05BIoOyUtX7IJQlc9FJHVYdAOw7DJAMKoyXwWAAdvg6Y64EgoafIX090'
        'iQckTP+f9mkx+TrnUNejAYQew9ktH48F8HUGPqEhZavy4qubFhcuuZ6rMSI9CNouiFmfBkUcSMWCYTv82IOKBx1B2tV8sp47WFDFxAwQ5uM0z5Yf3uNRFx1g'
        'Kmufwc78giuSfkEVGjnGFfWJdWWZ86iRK7qqStnDunkrM2G3DJfSyz/i2u1Z+Ru2bA4c1uZ5ngl48t8dwbQrzy7iX4tPF38NsdKnV5yljBHxoLa0CFV3fQgQ'
        '0Jd47p6UVRm3QKpeSKr5yBOrlN1ocaV4NHe7+yq/cPGuVAafPQqkmQxWKSN4Upe9nlZICnXb4/PwqROODSVIQxbk8e+B+7gBG0Axgq9LNIF5kXt42YNeIz18'
        'JPWbJbjV3CxO1n4Fus9sahqlN5u/AF5tg5XaCAAA'
    ),
    'review_panel_pages_projects_html': (
        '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'
    ),
    'host_scripts_review_server': (
        'H4sIAAAAAAAC/81W4WobRxB+lUH5kROVZMUtTXtgimuMk2Ji4xhC8ZnzSjeWLjrtKrt7VkQIlPQV8r/P0B+BUto8g/RGndld6ST7RNKQHz6BvXu7OzPfzPfN'
        '3sVFA+g5e3p0cHJ2mD47eZG+ePIr7IGxOkp1PugrjalU0xS1Vrp5Ee92u5eJfAD7oJUagx0KC7mBqdKjXA6Atsb0EmEiJBYPDSSNXmlmSQOiYK3jVjrGCoum'
        'yWd5u5LFDCaF6KM3acSMjA7z/hB4Z2mQ9ymDIMhEIhst+NLIz8ndqVYvsW8NhTlAilJIM0UN0dXR4TnsiEm+Mwk7rpot2Ix8udKBp2RATSUMSqGzGARQgBS6'
        'zYuCAJFRUEVGZsN5GCFODOAN6hkoQq2de0Jj9SxOJOPJxxOl7RaPIAysoC1fJhJf93Fi4dD9y9lxzTafhhjqnwdUuFcihp+PD7vdRz6UOyYouc+URL+6TPzp'
        '2ckvhwfnz+uyv+n7HpHnsgWe+EljJ5c99TohPtGYC397LsxofeaIsqPRlIXl95y7+R/zj4t3i9/mH+Z/Ln5fvIf5PzT8d/6hRRzIXIiBYFYRSxg7gXtVouFy'
        'JbLZrAh9PyIKkaw4Vrlbf7X94QjI+8fF+/nfi3fzv3xZLUVOirkOEgimWtCbuTphyISrTiIzvPZEYBVHzdjnaP39Mha36EPmX42I402XMM3tEHKW7wRliGsZ'
        'xW2yLY00O3CmSlqf5prZyqxzuLxvz8lVevuqlKxYjW7qavjQt4voys1SXwFuMOQfMzLYRx8ZnzBiTH9Uqftk9coDdueuQKPITMeDDW3jukaupA7Wa8gNPxpt'
        'qSW8SRpOkUkjppRt6TV0WiqSpyRgReHCo7joLTc5Pgff1DaBt95dcHUnqpWDAD+qosuEGaauFhHlpKfzbIDpchq5VSYqTUFpePO22RmgjQiAmhIdac/KmctT'
        'R5RWjVEPKudRGKQTVeT9WcqJjJpMOv7VEM5RkZojYlaBpzLm0qKWooCDfRpzvXKSki5d++dWT7K6VkWhpqwuzHLNrHPNqVfOXNcac3qHRCRqSKf7R5TE/fMn'
        'z6mFEqKdILh15dtK9hpvcpyGCeclDAndTU4XzlKvBq0lB5wcxsfyuR9YbvWVrwBt1dGDGiZCM9cEiWlvb+mDdq+JwfcpokzbFb292939vt39sb37GPqFoEsD'
        'ut+F68iH62xQZpBvHN89SM18hbecVAzt4ev3B2pxt908esxnHKLO5lpPZTPKFJtJeRzxiPIWAmZyrm83WFx3DMqMyGsmShqM6FZdu0D+bwLOawESPVZV4nt5'
        'a1Pkz56eUqOx0COWpYAil6PwqRMu9s4nIXzb3d2Kc0gi5T7ROFZ94a6n2ySiTkTLP7mBx003GXX7VRr8FAuqKffM5qd9HShShbTtY5QDG0jYdWS7c7A6R51p'
        'c903wepdXV0qGPHnEaM68Pnc2JDHWnt2J9KXRslo7YaJ1g3XxVzz3RFvMvDr+Niam22mqy+CL0NwefkfsH139BINAAA='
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
    mode = (os.stat(path).st_mode & 0o777) if os.path.exists(path) else 0o644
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
            text = None
        if kind == "delete":
            if text is None:
                print("  [ok] %s already deleted" % path)
            elif md5(text) != before:
                drift.append("%s: md5 %s, expected %s (57a2144) to delete it" % (path, md5(text), before))
            else:
                plan.append((path, None))
            continue
        if text is None and before is None:
            plan.append((path, payload(key)))
            continue
        if text is None:
            drift.append("%s: cannot read" % path)
            continue
        have = md5(text)
        if have == after:
            print("  [ok] %s already installed" % path)
        elif before is None or have != before:
            drift.append("%s: md5 %s, expected %s (57a2144) or %s (installed)" % (path, have, before, after))
        else:
            try:
                plan.append((path, patched(text, json.loads(payload(key))) if kind == "hunks" else payload(key)))
            except ValueError as error:
                drift.append("%s: %s" % (path, error))
    for path, new in plan:
        want = next(e[2] for e in ENTRIES if where(e[0]) == path)
        if new is not None and md5(new) != want:
            sys.exit("%s: the payload is not the repo's file (md5 %s, expected %s)" % (path, md5(new), want))
    for line in drift:
        print("  [!!] DRIFT %s" % line)
    if drift:
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    if not plan:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for path, new in plan:
        if not args.apply:
            print("  [ ? ] %s would be %s" % (path, "deleted" if new is None else "replaced" if os.path.exists(path) else "created"))
        elif new is None:
            backup(path)
            os.remove(path)
            print("  [->] %s deleted" % path)
        else:
            write(path, new)
            print("  [->] %s, md5 %s" % (path, md5(read(path))))
    if args.apply:
        for live, _before, after, _key, kind in ENTRIES:
            path = where(live)
            if kind == "delete":
                if os.path.exists(path):
                    sys.exit("%s: still there after install" % path)
            elif md5(read(path)) != after:
                sys.exit("%s: not the repo's file after install" % path)
        print("installed: every file has the repo's md5; now restart review-server")
    return 0


if __name__ == "__main__":
    sys.exit(main())
