#!/usr/bin/env python3
"""Install the live-review-2 fixes of the panel pages (Зараз, Потребує мене, the task page) on devtools (LXC 109).

What it carries: the panel's own files (panel.js, panel.css, pages now / inbox / task, cards.js, review.js, review.css) and one
small hook in `/usr/local/bin/review-server` (`continue` refuses only a running room; `ROOM_BUSY` is rigcore.panel.states'
`BUSY_STATUSES`). The rigcore half (panel.ending, inbox, now, taskpage, scrub, states) and bridge.py (the prose question keeps
its text) are NOT here: they go first, by `devtools-stacks/rig-core/install --ref <sha>`, which carries both. Then this script,
then `systemctl restart review-server` (the operator's).

The live files are those committed in 7fb8e48 (what the task-page install left). A file is replaced only when its live md5 is
exactly that; the md5 of the target means "already installed"; anything else is drift and nothing at all is written. A change
travels as a whole new file or as anchored hunks applied to the live text (an anchor found other than once is drift too), and
the result must have the repo's md5. A `.bak-panel-live-review-2-2026-10-04` copy is kept beside each file it replaces.

    python3 .panel-live-review-2-2026-10-04.py            check, change nothing (exit 1 on drift)
    python3 .panel-live-review-2-2026-10-04.py --apply    write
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

SLUG = "panel-live-review-2-2026-10-04"

# (live path, md5 live now = 7fb8e48, md5 after = the repo's file, payload key, "file" | "hunks")
ENTRIES = [
    ['/usr/local/share/review-panel/panel.js', '89e64f863c4f057624f7d105570bb566', '11ab342b24e0d8ea5f6effdb52b202ce', 'review_panel_panel_js', 'hunks'],
    ['/usr/local/share/review-panel/panel.css', '1e1c9e916450db94a44923ec6d625607', '427ec54f2d8e8382cfc75fdadc0999f5', 'review_panel_panel_css', 'hunks'],
    ['/usr/local/share/review-panel/pages/now.html', 'e186e0be8e6319f282301b2701a0ffa9', '0f5b13c7f9fe8d696e832a17e473ac03', 'review_panel_pages_now_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/inbox.html', '3f0e4ce4268f413174611fd120fd73e8', 'bd41a779d5f3b6402da6761b69139598', 'review_panel_pages_inbox_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/task.html', '76c231d23f155aff829d4afcdc5907a1', 'd10642891c86a86f92d4739ae44c1200', 'review_panel_pages_task_html', 'hunks'],
    ['/usr/local/share/review-panel/cards.js', 'fe50d7b0eb05b736ae980ae0087ae2ce', 'f791d1e5396d5d73b278d9c973fbabd8', 'review_panel_cards_js', 'hunks'],
    ['/usr/local/share/review-panel/review.js', '934cff4ba2053fe4547623bd4573b2e7', '5a8cc2f354955021f1470f1012c40c4e', 'review_panel_review_js', 'hunks'],
    ['/usr/local/share/review-panel/review.css', '5340fee3063496f6c49ac6e57edba81a', 'eee95c07ccf3cf1ed71dd2ba2bf3b39e', 'review_panel_review_css', 'hunks'],
    ['/usr/local/bin/review-server', 'e0016cd51e7e4963b321df176166600c', 'cb546c0c37f9b3796cdff822441635a0', 'host_scripts_review_server', 'hunks'],
]

PAYLOADS = {
    'review_panel_panel_js': (
        'H4sIAAAAAAAC/9VSzU7CQBB+lQkXL40PwHN4A0JWu/wI7ep2sXrjJ/4cDF4MBy9ePdYGQgHFV5h9I2e2QsSk8aTGJk3T2e9vZqdSKQE9Uuv6ofDrWp72ZGTK'
        'UC3ho+3jGlNMcIFTnNk+YGonOLWXmOGK3hRwTqdvmNkh2DtcAr7iDJe4JiZ97ZD+M1zsV0ueczjR6qztS133VRwWebDElCQGdmhHJL6VqIabpMq0pHb8Bwr0'
        'QpCEvJI8Tsoy9sZlTEjlFkhkTSgucLbxNo8WMasQl9OS4S40c6aE/YcjCpQvu47/hCs7xrljcRoe1j1Qk2uWo8OJ55LZEXXPXnaQzw6o9mm6ZbBXucIzlReg'
        '201vK5qQVmKv7eQvL6rmQeE2H7QkbGYLWh7LIyN9oHjwAQIRQSC6DaUD6Rdfx45OOwKuF/TMUK1UADL0yasdgggZofTXvjiGOwAjz813W/d7rWyXiKFNYWQs'
        'LggmIwiVgU6oYmfrYHkAbldEHcpD7mUQvCXQEL2u8RyHQYYAe9GPDK1WewcE77CA0AQAAA=='
    ),
    'review_panel_panel_css': (
        'H4sIAAAAAAAC/9VRPY/TQBD9K6M0cCevL4FAsZYo6a6BMkkxeMfO6vZLO+s4voj/ztgXQZBoU9CsZufrzXtvt1sBgI8hcsKWKsBgwBbwAxfIhAaQIWEuEDso'
        'RwJGTxLY0ENGSWT5YJi7ELhgGbiGx6d9qJN1rs5xKHTpYiiqQ2/dpAer/qB9//ossfpG/eAwV88UXKx+l5tlju0r6c26/pTOzT4AtNHFrE+Y3ytlw8tD8wPb'
        'l16AgrlmeZjTJ8rFtugUOtsHvZHx8WgLqWW3DnHMmH7uw6qC/0OCzb0EOFSwW9WpxWygHo/T5Qb0w6L7LaSx/qHxmHsb9DadYQ3rJgpW5+Ko5pUawzSKKiS7'
        'a2wLX4zl5HDSnaNzMz9vffPT9BJ8Foi3jarEJGbLP0W2xcagMzks9kTNq7A1dNabq2n3ufjpcfE4x+jfMcQxwBiz4Qq66AwZEJUXwwlmdGnxxIw9XR1fTjJU'
        '0DquGSf+woMX7OlvERZLlJjhWbcUCuXGC/sj2f5Y9HY7MxgyC4UU7VK+YfjxH/zuqfXh8As+mUfJJgQAAA=='
    ),
    'review_panel_pages_now_html': (
        'H4sIAAAAAAAC/8VSTW/bMAz9K4QxwDaSyB3Qw+DE6WGXDdguw4YdkmBQLMbSKkuGpNQt2v33UVZStNtO+8AAHSTyke89iptNxpy1vZ8JDFxpzw5Wi/kpxvxx'
        '/yxx33PXKbMIdqhfXgy337aG0f1eKD9oflcfNN4uO56SS65VZxYqYO/rFk1AR/hsDn9MOSIPEh1wJvUjtzJaGVxMEn5mXvbUQ6LqZKgvL0ncwIVQpqsv4NXv'
        '+djNYZMBtNb4AHsuoIFCMIlcBwkPD7DZleygNKELCc0aJNN4gxqapoFtJuxotlnEPY+P3FG8XG4NwIuC3skqhZgyBt2bj+/fERP6tiAqATOqiWcGexU8+2qV'
        'oao5hcopx86XCRS7QhTLej4kWdts5QduoNXc+yaXOnU7q4ql+XoKnTjJ3mfrRCHL1HhVxfp1VHhih2Qg/vQ/nU9VAQcfju01xOUB5cEahMAH4CO/m8MocdoT'
        'FWKOU8Zf5z6BLa0POLxROKKjYEFIEns0hDWtPgokoOoWpAPFVOLLSJr8JFZy1LLp+mUCnG3F4brTcPmTyUZTOUiHhyavopirVokmDde0VuCnD29f234gFyYU'
        'jlG2/PEHHIuFkelJflXxX3zAX92gIlm+ekSnd02P/7hiu913Rwnit8IEAAA='
    ),
    'review_panel_pages_inbox_html': (
        'H4sIAAAAAAAC/+1W3U4bRxR+lSOrUmxpu2lvQa4UoI16Aa5IKlXCiIx3h/WW9cx2Z4xBBCmYiyRSJKQqcq+iVu0LgGsL4gQi9Qlm3qjnzNrgH9K/qLQXgIRn'
        'z56/7zvfHLO2VgBobs3BXlUA/sQbOtYJn4NqwfxoLmzbPjF9c2IP7Uswb/F4bvrVgod+qlkjrz2xD2Zgju0T2zYXZuCD+Rm922DemDP7zPQB7X0PTA+PGH1s'
        'DzDpoXmH5zPzGmOxAsaRW9d2zGtM8D1+9tDjwll69gXYQ8DnY6pu3tgOmFN8oMgz08WUL4Fygj1A61vyHTU0oIcuPOQJjzLW8LH1EU7eSPWuw/nKduxTLPar'
        'uaAOseOnWGbg8lLHDoE5MX0/R86ShOIQ5YHtjGWMNpjaGjJ3hjHU7rk9Iogd5I6wt/MM0UaDZ1HO8g+OqDb+Ho1ehjyIw/ztT9jbM0c7ZkIWu6aPqHuIe2Db'
        'HjjuTrG3qQwR2+bNlDKsxhGx1cNuutjv0Vi/DZm5IvY5YsY55sFZHLnKv+TJT5wIOoBm+O2U3DxHNk34fIa4oVzM8ViZWGzKnBU3r3cY+3yECFQgm/ofJN53'
        'f7m4TrgrnIcKGnxGpwHLQuVDRSS70KozDbGCXdnMFGgJoQTBd7QP9wQwoVo8g1iArnNImeAJBIlUXDmDYg3ukpHHH2prRep6LCIq1GKxpuOmzKjopJbw4zoh'
        'rUrZgO+aXOlYCjWjnWU6qFnVLOFJUYQH2zwL40DjSaVJrNWsQB4iIBouWaCZXqMPoo7OE/oYhREymW0RMikuBymGuHNe69wFTwviAc3+jgKmVBMJo4b/PAEN'
        'Hvv4wK11da/sizmqSIWzqauCL6L92312u8/+9j6bmKgrh9Mep/AGFt7lEpjQ9/CWD6V9uwn/v5uQiTBnOrzC/RfX47oHa4UA/TWoumyJRfregzIUS1D+DJJ4'
        'mztLseRvxonmWTEg+5crC5VvhhYol8ujYcDjx3B/tfL1VxuVL9YCHwGG6+79eEBpviryijLlYlE2hb4suMx03W+wneIn3kTxhItI1+HjYaI6T8KrNCmLhV5g'
        'YcQv8yieG1SxUvuWB9pHuuJIFPeQkIV7S/c/f+DBXixqcmfuqotiab9EWek74+YpuXsXSB41hyOgflR+3+jyYBuYNhermncmjXLPb9aYEElOLBvGoxxYyjIN'
        'RfQIUIu+u5S+ww2P8hqPSv6Ix1zekwN5H9xrIVULeYpqYTSxDxn1WDsYcUOjd/cB4KNitVD/lHBoXG+LEsl0rWu0D7cpvpyna0SuuEff5+teYUUxVc3F4sxZ'
        'vhNrnO5ovkJ56AHuu1aMNFBK0Lspd2sz1h5scZ4qPCkSBSxVlucwB8ZkrAWNJnKCFx446mZKPLhzQolFRv8T/dsQPcCVNzHD/xb0+vrvRJyneMEOAAA='
    ),
    'review_panel_pages_task_html': (
        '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'
        'AA=='
    ),
    'review_panel_cards_js': (
        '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'
    ),
    'review_panel_review_js': (
        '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'
        '9f8D7jAUyTdLAAA='
    ),
    'review_panel_review_css': (
        'H4sIAAAAAAAC/9VUTW/bMAz9K0SAAUlhpU7adYMMDMMOA3bYqdip6UG1aEerLBmSnMQz+t9H2V7qZp9At8MAw5Ej8r3HR0o3N7Ol2zGs6tB2udXW8Z1wc8ak'
        'qhZZYU1gXn1BvrpYvqwPWSVcqQy/qg+QPmzMxswSeA7A+RkIKJSRypSgPORNAEEP7K2TGajgoWi0hoCHEPcbI9FB2NKysFrC2fnGRPoI0Y3Y64gN6cBdiErp'
        'ljNR1xqZb33AKnmnlbn/KPLr/vM9xSWb2TWWFuHTh80sGcJYoxIvjGcenSoeHone+KYirraTytdatLzQeMiEVqVhihI9z9EEdFmlDNuiKreBX5Cq7Jf2xP3G'
        'eQqorYrpg7+3CQwtkpgrib0TwqHo9kqGLV+l6Yspz9Ul4Uxg4+cdeYmOr8gXb7WSMCggTPIBF+M+c0KqxsfWZLWQsSP8NaWs0ggh8vvSWbKfH5N9Y+4XT2oi'
        'VxejT6Pa5V0w/qlP8cX2TtQ8vrKSFkRzkrbftt2pOSfmPTwO3/9pzR/WeBwAsnJpd+i6UdQ02AdWih029VPWx79HbsIAXwmtB+b94Mxlmk6NWR/bUaFputp6'
        'FZQ13KEWQe1w4vzf0PRzkr50gGVuo1+mG71nbuhnL5O2T8YNRmFdnDS+ghWIJtjsc+ODKlqSSIfLhPGMEgI9byuUSsB8PHk8t8J5XCQwrwQNaz9Or9bU7UX3'
        'jZEIkvgbrNX9orIOjzfDZOwupzr7OfEgkuEu0UjrHwRHe39b9z/QnXx3xT23kNvbr9vMWJBiBgAA'
    ),
    'host_scripts_review_server': (
        'H4sIAAAAAAAC/8VTy27bMBD8lYVyqAykrtujCh+Swn0AbQ3YDoLANBhWWkmsZVLlUlGN/nyXopwAhS99AN2L+NgdzuysttsEOFYf3r1Zrhby8/JW3r6/gzmQ'
        'd6l0usqtQ2lsL9E56ybb7NVsthPmAjY1gle0h1ZVCOn9i7C5n4AyBXi+s71B94wAC+0JvAUV00vd4GveOGxQEUKvfW07H2oOwEcPSEO9Q/KgCLSHXtFUmOQS'
        '/pTrFThrDwyrPGiC3rq9NhVwaja81SqDDXMVyZeOjiKBdESbDjdT8sojTULtIM00R2gblWOEJHVk0FrnNYTMjgYJlsUphhDGu2MmTOBeOqZxDhv0obXOw/XN'
        '+k6uN1ebm/ViHeSvlstPMpwKg99zbD0sho+2JoPfjgvW/E1lcP1xMZu9hOdnfOB+7xHbUWlThG4VFOk/kuGmpyJxnTHcR8HOiKRX2vNGltbJ3JpSu4MKLEUy'
        '+T/jsruEONyn0CWoPFCC+ZwJM0km3KFIRnN+yY1WcsO4JybIHaYqiiXf5fu41EWDcdUqdr6Ia1Z9BjWEQ985A4RNOZVfyZr0h0gsg2XwVjWEoXp8KXsa+r/T'
        'wPwfrcueZkFxd42mGov4f/B4nwDZFGuz0M3TzI/+iKSyEFwFNvpkUqUf0EDX/hPFu91P45EVMJUEAAA='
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
            drift.append("%s: md5 %s, expected %s (7fb8e48) or %s (installed)" % (path, have, before, after))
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
