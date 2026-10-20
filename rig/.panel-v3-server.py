# -*- coding: utf-8 -*-
"""Seven corrections from the owner, the server half.

* **the queue and the model a room runs on** were empty because `current_model_id` is null on this build.
  The conversation carries `agent.llm.model` - `litellm_proxy/reasoning` - which is the queue, and the
  usage snapshot says which deployment answers that queue. Both are now on the row, and a room started
  before the lane switch still says `reasoning`, which is exactly the fact one wants to see.
* **start time and how long it has been going**: `created_at` and, for a running room, the time since;
  for a finished one, the span from the start to its last event.
* **the policy's reasons were blank** for a whole family of entries. The file writes them as
  `reason: # auto: daily limit (2026-09-07), spent 20/20` - the value is a **comment**, so a YAML parser
  hands back `None` and the page showed nothing. The reason is now read from the comment on that line and
  from the comment block above the entry, and the date in it becomes "checked N days ago", so a decision
  taken a month ago is visibly a month old (`kimi-k2.6` is 14 days old, and that is the point).
* **a chart library** instead of a bare sparkline: uPlot is vendored on this host and served from
  `/static/`, so the page has no runtime dependency on the internet.
"""
import io
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "devtools-stacks/host-scripts/review-server"
text = io.open(PATH, encoding="utf-8").read()

if "STATIC_DIR" in text:
    raise SystemExit("  already patched")

# ---------------------------------------------------------------- static files
text = text.replace('APP_HOST = os.environ.get("APP_HOST", "192.168.1.247")',
                    'APP_HOST = os.environ.get("APP_HOST", "192.168.1.247")\n'
                    '# uPlot lives here rather than on a CDN: the panel has to work when this network has no\n'
                    '# way out, and a dashboard that draws nothing because jsdelivr is unreachable is worse\n'
                    '# than one with no chart at all.\n'
                    'STATIC_DIR = os.environ.get("PANEL_STATIC", "/usr/local/share/review-panel")', 1)

STATIC_ROUTE = '''        if parts.path.startswith("/static/"):
            name = os.path.basename(parts.path[len("/static/"):])
            if not name or not name.endswith((".js", ".css")):
                return self._json({"error": "no such file"}, 404)
            path = os.path.join(STATIC_DIR, name)
            try:
                body = io.open(path, "rb").read()
            except OSError:
                return self._json({"error": "no such file"}, 404)
            self.send_response(200)
            self.send_header("Content-Type",
                             "text/css; charset=utf-8" if name.endswith(".css")
                             else "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(body)
            return
        if parts.path == "/dash":'''
if '        if parts.path == "/dash":' not in text:
    raise SystemExit("  [!!] the dash route is not where this patch expects it")
text = text.replace('        if parts.path == "/dash":', STATIC_ROUTE, 1)

# ---------------------------------------------------------------- rooms: queue, model, start, duration
OLD_ROOM = '''        def one(conv):
            usage = (((conv.get("stats") or {}).get("usage_to_metrics") or {}).get("default") or {}) \\
                .get("accumulated_token_usage") or {}'''
NEW_ROOM = '''        # Which deployment answers a queue: from the snapshot, the served model with the most calls in the
        # last hour. `current_model_id` is null on this build, so the honest answer comes from what the
        # gateway actually did.
        served = {}
        try:
            for row in ((dash_usage().get("hour") or {}).get("rows") or []):
                alias = str(row.get("alias") or "")
                if alias and row.get("calls", 0) > served.get(alias, (0, ""))[0]:
                    served[alias] = (row.get("calls", 0), str(row.get("served") or ""))
        except Exception:                                         # noqa: BLE001
            served = {}

        def one(conv):
            usage = (((conv.get("stats") or {}).get("usage_to_metrics") or {}).get("default") or {}) \\
                .get("accumulated_token_usage") or {}'''
if OLD_ROOM not in text:
    raise SystemExit("  [!!] the room builder is not what this patch expects")
text = text.replace(OLD_ROOM, NEW_ROOM, 1)

OLD_FIELDS = '''                "model": conv.get("current_model_id") or "",
                "created": conv.get("created_at") or "",'''
NEW_FIELDS = '''                "queue": queue,
                "model": conv.get("current_model_id") or served.get(queue, (0, ""))[1],
                "created": conv.get("created_at") or "",
                "duration_s": duration,'''
if OLD_FIELDS not in text:
    raise SystemExit("  [!!] the room fields are not what this patch expects")
text = text.replace(OLD_FIELDS, NEW_FIELDS, 1)

OLD_STEPS = '''            steps = 0
            try:
                answer = canvas("/api/conversations/%s/events/count" % conv["id"], timeout=30)'''
NEW_STEPS = '''            # The queue is the alias the agent was pointed at: `litellm_proxy/reasoning` -> `reasoning`.
            queue = str((((conv.get("agent") or {}).get("llm") or {}).get("model")) or "").split("/")[-1]
            # How long it has been going: to now while it runs, to its last event once it has stopped.
            duration = None
            try:
                started = time.mktime(time.strptime(
                    str(conv.get("created_at") or "").replace("Z", "").split(".")[0], "%Y-%m-%dT%H:%M:%S"))
                ended = time.time()
                if conv.get("execution_status") not in ("running", "idle"):
                    stamp = str(conv.get("updated_at") or "").replace("Z", "").split(".")[0]
                    if stamp:
                        ended = time.mktime(time.strptime(stamp, "%Y-%m-%dT%H:%M:%S"))
                duration = max(0, int(ended - started))
            except Exception:                                     # noqa: BLE001
                duration = None
            steps = 0
            try:
                answer = canvas("/api/conversations/%s/events/count" % conv["id"], timeout=30)'''
if OLD_STEPS not in text:
    raise SystemExit("  [!!] the step counter is not what this patch expects")
text = text.replace(OLD_STEPS, NEW_STEPS, 1)

# ---------------------------------------------------------------- policy: reasons out of the comments
OLD_POLICY = '''    def produce():
        path = os.path.join(MIRROR, "providers.yaml")
        out = {"deny": [], "pins": [], "paid": {}, "age_hours": None, "error": ""}
        try:
            data = yaml.safe_load(io.open(path, encoding="utf-8", errors="replace").read()) or {}
            out["age_hours"] = round((time.time() - os.path.getmtime(path)) / 3600.0, 1)
        except Exception as error:                                # noqa: BLE001
            out["error"] = str(error)[:120]
            return out'''
NEW_POLICY = '''    def comments_by_key(path):
        """The reason a model is denied, taken from the comments around its entry.

        The file writes many of them as `reason: # auto: daily limit (2026-09-07), spent 20/20` - the value
        is a comment, so a parser returns None and the page showed an empty cell for a whole family of
        entries. The comment on the line and the block above it are the reason; the date in them is when the
        decision was taken.
        """
        found, block = {}, []
        inside = False
        for line in io.open(path, encoding="utf-8", errors="replace"):
            stripped = line.rstrip("\\n")
            if re.match(r"^[a-z_]+:", stripped):
                inside = stripped.startswith("deny:")
                block = []
                continue
            if not inside:
                continue
            if re.match(r"^\\s*#", stripped):
                block.append(stripped.strip("# ").strip())
                continue
            key = re.match(r"^  (\\S+):", stripped)
            if key:
                current = key.group(1)
                found[current] = {"block": " ".join(block)[:200], "inline": ""}
                block = []
                continue
            inline = re.match(r"^    reason:\\s*#\\s*(.+)$", stripped)
            if inline and found:
                found[list(found)[-1]]["inline"] = inline.group(1).strip()[:160]
            note = re.match(r"^\\s*#\\s*(.+)$", stripped)
            if note and found:
                extra = found[list(found)[-1]]
                extra["block"] = (extra["block"] + " " + note.group(1).strip())[:240]
        return found

    def produce():
        path = os.path.join(MIRROR, "providers.yaml")
        out = {"deny": [], "pins": [], "paid": {}, "age_hours": None, "error": ""}
        try:
            data = yaml.safe_load(io.open(path, encoding="utf-8", errors="replace").read()) or {}
            out["age_hours"] = round((time.time() - os.path.getmtime(path)) / 3600.0, 1)
            notes = comments_by_key(path)
        except Exception as error:                                # noqa: BLE001
            out["error"] = str(error)[:120]
            return out'''
if OLD_POLICY not in text:
    raise SystemExit("  [!!] the policy producer is not what this patch expects")
text = text.replace(OLD_POLICY, NEW_POLICY, 1)

OLD_DENY = '''            shown = ("*" + model) if model.startswith("-") else model
            if isinstance(rule, dict):
                out["deny"].append({"model": shown, "reason": str(rule.get("reason") or "")[:110],
                                    "tiers": list(rule.get("tiers") or [])})
            else:
                out["deny"].append({"model": shown, "reason": str(rule)[:110], "tiers": []})'''
NEW_DENY = '''            shown = ("*" + model) if model.startswith("-") else model
            note = notes.get(model) or {}
            if isinstance(rule, dict):
                reason = str(rule.get("reason") or "") or note.get("inline") or note.get("block") or ""
                tiers = list(rule.get("tiers") or [])
            else:
                reason = str(rule) or note.get("block") or ""
                tiers = []
            # The date in the reason is when somebody last looked. A decision from a month ago about a
            # model that may have come back is worth seeing as a month old.
            when = re.search(r"(20\\d\\d-\\d\\d-\\d\\d)", reason + " " + note.get("block", ""))
            days = None
            if when:
                try:
                    days = int((time.time() - time.mktime(
                        time.strptime(when.group(1), "%Y-%m-%d"))) / 86400)
                except Exception:                                 # noqa: BLE001
                    days = None
            out["deny"].append({"model": shown, "reason": reason[:160], "tiers": tiers,
                                "decided": when.group(1) if when else "", "age_days": days})'''
if OLD_DENY not in text:
    raise SystemExit("  [!!] the deny builder is not what this patch expects")
text = text.replace(OLD_DENY, NEW_DENY, 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  server: static files, room queue/model/duration, policy reasons with their age (%d lines)"
      % len(text.splitlines()))
