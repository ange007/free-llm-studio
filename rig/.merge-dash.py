# -*- coding: utf-8 -*-
"""Fold the dashboard into the review server: one service, two tabs.

The dashboard was deployed on its own port on purpose - it reads four systems at once, and the review panel
is the thing used under pressure. That reason has expired: every dashboard reading is cached and answers in
milliseconds (`rooms` 0.02 s, `tasks` 0.12 s, `queues` 0.004 s, `policy` 0.016 s, `usage` 0.004 s), and the
server threads per request, so one slow source cannot hold up another page.

What is left of the original worry is kept rather than argued away: every section fetches on its own and
renders its own error, so a dead upstream blanks one block instead of the page; every outbound call has a
timeout; and nothing on either page writes anything.

The merge is mechanical on purpose - the dashboard's functions are moved across with a `dash_` prefix
(the review side already has a `tasks()` that means something else), its page becomes `PAGE_DASH` served at
`/dash`, and its endpoints move under `/api/dash/`.
"""
import io
import re
import sys

REVIEW = sys.argv[1] if len(sys.argv) > 1 else "review-server"
DASH = sys.argv[2] if len(sys.argv) > 2 else "dash-server"

review = io.open(REVIEW, encoding="utf-8").read()
dash = io.open(DASH, encoding="utf-8").read()

if "PAGE_DASH" in review:
    raise SystemExit("  already merged")

# ---- the dashboard's data layer, from its first function to just before its page ----
start = dash.index("def litellm_key():")
end = dash.index('PAGE = r"""')
block = dash[start:end].rstrip() + "\n"

RENAMES = [
    ("def rooms(", "def dash_rooms("), ("def tasks(", "def dash_tasks("),
    ("def queues(", "def dash_queues("), ("def groups(", "def dash_groups("),
    ("def usage(", "def dash_usage_live("), ("def usage_snapshot(", "def dash_usage("),
    ("def policy(", "def dash_policy("),
    ('cached("rooms"', 'cached("dash_rooms"'), ('cached("tasks"', 'cached("dash_tasks"'),
    ('cached("queues"', 'cached("dash_queues"'), ('cached("policy"', 'cached("dash_policy"'),
    ('cached("groups"', 'cached("dash_groups"'), ('cached("usage"', 'cached("dash_usage_live"'),
    ('cached("usage_snapshot"', 'cached("dash_usage"'),
]
for old, new in RENAMES:
    block = block.replace(old, new)

# The review side already has `cached()`, and its signature is the same; drop the duplicate definition.
block = re.sub(r"def cached\(key, ttl, produce\):\n(?:    .*\n|\n)+?    return value\n", "", block, count=1)
block = block.replace("_CACHE = {}\n_LOCK = threading.Lock()\n", "")

HEADER = '''

# ────────────────────────── the dashboard ──────────────────────────
#
# Rooms, tasks, model queues, policy and usage. It lives here rather than in a service of its own: the
# readings are cached and answer in milliseconds, and one port with two tabs is one thing to keep alive
# instead of two. Each block on the page fetches separately and shows its own error, so a dead upstream
# costs one block rather than the page.
CANVAS = os.environ.get("CANVAS_URL", "http://localhost:8000")
LITELLM = os.environ.get("LITELLM_URL", "http://192.168.1.162:4000")
# The gateway key lives with the bridge's other secrets; there is no second copy to keep in step.
KEY_FILE = os.environ.get("LITELLM_KEY_FILE", "/opt/stacks/oh-telegram/.env")
MIRROR = os.environ.get("LITELLM_MIRROR", "/mnt/mega/free-llm/devtools-stacks/litellm")
DASH_TTL = 60


'''

block = block.replace("TTL = 60\n", "")
block = block.replace(", TTL,", ", DASH_TTL,")
block = block.replace("cached(\"dash_groups\", TTL", "cached(\"dash_groups\", DASH_TTL")

# ---- the dashboard's page ----
page_start = dash.index('PAGE = r"""') + len('PAGE = r"""')
page_end = dash.index('"""', page_start)
page = dash[page_start:page_end]
page = page.replace('get("/api/', 'get("/api/dash/')
page = page.replace('<a href="REVIEWURL">рев\'ю змін &rarr;</a>',
                    '<a href="/">&larr; рев\'ю змін</a>')
page_block = 'PAGE_DASH = r"""' + page + '"""\n\n\n'

marker = "class Handler(BaseHTTPRequestHandler):"
review = review.replace(marker, HEADER.lstrip("\n") + block + "\n\n" + page_block + marker, 1)

# ---- routes ----
OLD_ROUTE = '''        if parts.path == "/":
            body = PAGE.replace("DASHURL", DASH_URL).encode()'''
NEW_ROUTE = '''        if parts.path == "/dash":
            body = PAGE_DASH.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parts.path.startswith("/api/dash/"):
            what = parts.path[len("/api/dash/"):]
            producers = {"rooms": dash_rooms, "tasks": dash_tasks, "queues": dash_queues,
                         "policy": dash_policy, "usage": dash_usage, "groups": dash_groups}
            if what in producers:
                return self._json(producers[what]())
            return self._json({"error": "no such path"}, 404)
        if parts.path == "/":
            body = PAGE.replace("DASHURL", DASH_URL).encode()'''
if OLD_ROUTE not in review:
    raise SystemExit("  [!!] the review route is not what this patch expects")
review = review.replace(OLD_ROUTE, NEW_ROUTE, 1)

# The tab now points inside the same service.
review = review.replace('DASH_URL = os.environ.get("DASH_URL", "http://192.168.1.232:8098/")',
                        'DASH_URL = os.environ.get("DASH_URL", "/dash")', 1)

# One more import: the dashboard uses PyYAML for the policy file.
if "\nimport yaml" not in review:
    review = review.replace("from concurrent.futures import ThreadPoolExecutor",
                            "import yaml\nfrom concurrent.futures import ThreadPoolExecutor", 1)

io.open(REVIEW, "w", encoding="utf-8", newline="\n").write(review)
print("  merged: %d lines" % len(review.splitlines()))
