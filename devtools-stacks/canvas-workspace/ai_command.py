#!/usr/bin/env python3
"""ai_command: ONE call to a small model, with no room and no sub-agent. The shared module behind three doors:

  * the CLI `ai <task> [input | -]`  (devtools-stacks/host-scripts/ai), for rig scripts and the owner;
  * the room tool `ai_command(task, input)` in conversation-mcp;
  * `gen-image`, now a thin alias of `ai image`.

Tasks are DATA (`ai-tasks.json` next to this file, or $AI_TASKS_FILE): each names its gateway lane, a short system prompt,
an input cap and an output kind. A user adds a task with one entry and no code; Ukrainian aliases are data too. No provider
or model name is in this file.

What every call goes through, in this order, each refusing with a `code` and an explicit reason:
  1. the task exists                                      unknown_task
  2. the input fits the task's cap                        input_too_large   (says the cap)
  3. paid use is on when the task's lane is paid          paid_off          (setting `ai.allow_paid`)
  4. the room is under its daily cap                      room_cap          (setting `ai.room_daily_cap`)
  5. the gateway answers on THAT lane                     lane_unavailable  (spent or held: says when it comes back)
A call never falls back to another lane by itself. It carries the room's id in `x-litellm-spend-logs-metadata`, so the
gateway's spend log counts it against the room that made it.

Standard library only: it runs in the canvas container, in conversation-mcp and on the host.
"""
import argparse
import base64
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
TASKS_FILE = os.environ.get("AI_TASKS_FILE", os.path.join(HERE, "ai-tasks.json"))
# The settings registry's store (rigcore.common.settings): the host path, or the read-only mount of its directory.
SETTINGS_FILES = ("/var/lib/rig/settings.json", "/rig/settings.json")
USAGE_DIR = os.environ.get("AI_USAGE_DIR", "/var/lib/rig/ai-usage")
DEFAULT_ROOM_CAP = 30


# ------------------------------------------------------------------------------------------------ data and settings

def load_tasks(path=None):
    """(defaults, {name: task}) from the tasks file. A name and every alias map to the task's own entry."""
    with open(path or TASKS_FILE, encoding="utf-8") as fh:
        data = json.load(fh)
    tasks = {}
    for name, entry in (data.get("tasks") or {}).items():
        entry = dict(entry, name=name)
        tasks[name] = entry
        for alias in entry.get("aliases") or []:
            tasks.setdefault(str(alias).strip().lower(), entry)
    return {k: v for k, v in data.items() if k != "tasks"}, tasks


def setting(key, default, files=None):
    """A value from the settings store, read fresh; `default` when the store or the key is missing or the wrong type."""
    for path in (files or SETTINGS_FILES):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh) or {}
        except (OSError, ValueError):
            continue
        value = data.get(key)
        if isinstance(default, bool):
            if isinstance(value, bool):
                return value
        elif isinstance(value, int) and not isinstance(value, bool):
            return value
    return default


# ------------------------------------------------------------------------------------------------ per-room daily cap

def _today(now=None):
    return (now or datetime.datetime.now(datetime.timezone.utc)).strftime("%Y-%m-%d")


def used_today(room, usage_dir=None, now=None):
    try:
        with open(os.path.join(usage_dir or USAGE_DIR, _today(now) + ".json"), encoding="utf-8") as fh:
            return int((json.load(fh) or {}).get(room or "-", 0))
    except (OSError, ValueError, TypeError):
        return 0


def count_use(room, usage_dir=None, now=None):
    """One more call for `room` today. Best effort: a store that cannot be written never blocks the call."""
    directory = usage_dir or USAGE_DIR
    path = os.path.join(directory, _today(now) + ".json")
    try:
        os.makedirs(directory, exist_ok=True)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh) or {}
        except (OSError, ValueError):
            data = {}
        data[room or "-"] = int(data.get(room or "-", 0)) + 1
        tmp = path + ".%d.tmp" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)
    except OSError:
        pass


# ------------------------------------------------------------------------------------------------------------ the call

def spend_header(room, task_name):
    """The header the gateway reads into its spend log: who asked, for which room, for which ai task. Not a secret."""
    said = {"caller": "ai_command", "via": "header", "ai_task": str(task_name)}
    if room:
        said["room"] = str(room)
    return {"x-litellm-spend-logs-metadata": json.dumps(said, sort_keys=True)}


def _http(url, headers, body, timeout):
    """(status, response headers, parsed json or {}). The one place that touches the network, so tests replace it."""
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as error:
        try:
            payload = json.loads(error.read().decode() or "{}")
        except ValueError:
            payload = {}
        return error.code, dict(error.headers or {}), payload


def _get(url, headers, timeout=20):
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode() or "{}")


def lane_is_priced(lane, defaults, base_url, key, fetch=None):
    """True when `lane` is paid: the data lists it, or EVERY deployment behind its alias reports a price.

    A lane the gateway cannot describe is not called paid by this check; the data list is what states it.
    """
    if lane in (defaults.get("paid_lanes") or []):
        return True
    if not base_url or not key:
        return False
    try:
        rows = ((fetch or _get)(base_url + "/model/info", {"Authorization": "Bearer " + key}) or {}).get("data") or []
    except Exception:                                        # noqa: BLE001 - cannot tell is not "paid"
        return False
    mine = [row for row in rows if row.get("model_name") == lane]
    if not mine:
        return False

    def priced(row):
        info = row.get("model_info") or {}
        return float(info.get("input_cost_per_token") or 0) > 0 or float(info.get("output_cost_per_token") or 0) > 0
    return all(priced(row) for row in mine)


def _refuse(code, error, **more):
    return dict({"ok": False, "code": code, "error": error}, **more)


def _retry_after(headers, payload):
    for name in ("retry-after", "Retry-After"):
        if str(headers.get(name) or "").isdigit():
            return int(headers[name])
    return None


def run_chat(task, text, room, lane, defaults, base_url, key, http=None, model=None):
    body = {"model": model or lane,
            "messages": [{"role": "system", "content": task.get("system") or ""}, {"role": "user", "content": text}],
            "max_tokens": int(task.get("max_tokens") or defaults.get("max_tokens") or 800),
            "temperature": float(task.get("temperature", 0))}
    headers = dict({"Authorization": "Bearer " + key, "Content-Type": "application/json"}, **spend_header(room, task["name"]))
    started = time.time()
    status, response_headers, payload = (http or _http)(base_url + "/v1/chat/completions", headers, body,
                                                         float(defaults.get("timeout") or 120))
    elapsed = round(time.time() - started, 2)
    if status == 429 or status == 503:
        wait = _retry_after(response_headers, payload)
        return _refuse("lane_unavailable",
                       "lane %s is spent or held right now (HTTP %s)%s; nothing was sent to another lane"
                       % (body["model"], status, ("; it answers again in about %d s" % wait) if wait else ""),
                       lane=body["model"], retry_after=wait)
    if status >= 300:
        detail = str((payload.get("error") or {}).get("message") if isinstance(payload.get("error"), dict)
                     else payload.get("error") or payload)[:200]
        return _refuse("lane_unavailable", "lane %s answered HTTP %s: %s" % (body["model"], status, detail), lane=body["model"])
    choices = payload.get("choices") or []
    content = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
    if not content:
        return _refuse("lane_unavailable", "lane %s answered with no text" % body["model"], lane=body["model"])
    return {"ok": True, "text": content, "lane": body["model"], "served_by": payload.get("model"),
            "usage": payload.get("usage") or {}, "seconds": elapsed}


def run_image(task, prompt, output, model_name=None, http=None):
    """A picture straight from the provider the task names (the gateway cannot parse these responses). Writes `output`."""
    key = os.environ.get(task.get("key_env") or "", "").strip()
    if not key:
        return _refuse("no_key", "%s is not set in the environment" % task.get("key_env"))
    models = task.get("models") or {}
    wanted = model_name or task.get("default_model") or "default"
    if wanted not in models:
        return _refuse("unknown_model", "unknown model %r; available: %s" % (wanted, ", ".join(sorted(models))))
    body = {"model": models[wanted], "messages": [{"role": "user", "content": prompt}], "modalities": ["image", "text"]}
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + key}
    status, _h, data = (http or _http)(task["endpoint"], headers, body, 300)
    if status >= 300:
        return _refuse("provider_error", "HTTP %s: %s" % (status, json.dumps(data)[:300]))
    if data.get("error"):
        return _refuse("provider_error", "provider error: %s" % str(data["error"])[:300])
    message = (data.get("choices") or [{}])[0].get("message") or {}
    blob = None
    for image in message.get("images") or []:
        url = (image.get("image_url") or {}).get("url") or ""
        if url.startswith("data:"):
            blob = base64.b64decode(url.split(",", 1)[1])
            break
    if not blob:
        return _refuse("provider_error", "the model returned no image: %s" % json.dumps(message)[:200])
    with open(output, "wb") as fh:
        fh.write(blob)
    cost = round((data.get("usage") or {}).get("cost") or 0, 4)
    return {"ok": True, "output": output, "bytes": len(blob), "model": data.get("model"), "cost": cost,
            "line": "%s — %d B, model %s, cost $%s" % (output, len(blob), data.get("model"), cost)}


def ai_command(task_name, text, room="", lane=None, model=None, output=None, tasks_file=None, base_url=None, key=None,
               http=None, usage_dir=None, settings_files=None, now=None, fetch=None, paid_ok=False):
    """Run one task. A dict: {"ok": True, ...} or {"ok": False, "code", "error", ...}. Never raises on a refusal.

    `paid_ok` is the CALLER saying the money is accepted (the `gen-image` alias, whose users always paid for the picture);
    without it a paid task needs the owner's `ai.allow_paid`."""
    base_url = (base_url if base_url is not None else os.environ.get("LITELLM_URL", "")).rstrip("/")
    key = key if key is not None else os.environ.get("LITELLM_KEY", "")
    try:
        defaults, tasks = load_tasks(tasks_file)
    except (OSError, ValueError) as error:
        return _refuse("no_tasks", "the tasks file cannot be read: %s" % str(error)[:120])
    task = tasks.get(str(task_name or "").strip().lower())
    if task is None:
        return _refuse("unknown_task", "unknown task %r; available: %s"
                       % (task_name, ", ".join(sorted({t["name"] for t in tasks.values()}))))

    cap = int(task.get("max_input_chars") or defaults.get("max_input_chars") or 20000)
    if len(text or "") > cap:
        return _refuse("input_too_large", "the input is %d characters and task %s accepts at most %d" % (len(text), task["name"], cap),
                       cap=cap)
    if not (text or "").strip():
        return _refuse("empty_input", "task %s needs an input" % task["name"])

    kind = task.get("kind") or "chat"
    chosen = (lane or task.get("lane") or defaults.get("lane") or "") if kind == "chat" else ""
    if (lane or model) and kind == "chat" and not task.get("lane_arg"):
        return _refuse("lane_fixed", "task %s runs on its own lane and takes no other lane or model" % task["name"])
    target = (model or chosen) if kind == "chat" else ""
    paid = bool(task.get("paid")) or (kind == "chat" and lane_is_priced(target, defaults, base_url, key, fetch))
    if paid and not paid_ok and not setting("ai.allow_paid", False, settings_files):
        return _refuse("paid_off", "task %s would spend money (lane %s is paid) and paid use is off: the owner's setting "
                       "`ai.allow_paid` is not switched on" % (task["name"], chosen or task.get("endpoint", "provider")), paid=True)

    # The cap is per ROOM: a call with no room (the owner's CLI, a rig script) is counted but never refused for it.
    room_cap = setting("ai.room_daily_cap", DEFAULT_ROOM_CAP, settings_files)
    if room and used_today(room, usage_dir, now) >= room_cap:
        return _refuse("room_cap", "this room has made its %d ai_command calls for today (setting `ai.room_daily_cap`); "
                       "it can ask again after 00:00 UTC" % room_cap, cap=room_cap)

    if kind == "image":
        if not output:
            return _refuse("no_output", "an image task needs an output file")
        count_use(room, usage_dir, now)
        return run_image(task, text, output, model, http)
    if not base_url or not key:
        return _refuse("no_gateway", "LITELLM_URL / LITELLM_KEY are not set here")
    count_use(room, usage_dir, now)
    return run_chat(task, text, room, chosen, defaults, base_url, key, http, model)


# ------------------------------------------------------------------------------------------------------------- the CLI

def cli(argv=None, prog="ai"):
    parser = argparse.ArgumentParser(prog=prog, description="One call to a small model: ai <task> [input | -]")
    parser.add_argument("task", nargs="?", help="a task name or alias from ai-tasks.json (see --list)")
    parser.add_argument("input", nargs="*", help="the text; '-' or nothing reads stdin; for `image` the prompt, then the output file")
    parser.add_argument("--room", default=os.environ.get("RIG_ROOM_ID", ""), help="the room this call counts against")
    parser.add_argument("--lane", help="a gateway alias, only for tasks that take one (measure)")
    parser.add_argument("--model", help="image: a model key from the task; measure: the gateway alias to ask")
    parser.add_argument("--file", action="append", default=[], help="append this file's text to the input (repeatable)")
    parser.add_argument("--paid-ok", action="store_true", help="accept that a paid task spends money (what gen-image passes)")
    parser.add_argument("--json", action="store_true", help="print the whole result as JSON")
    parser.add_argument("--list", action="store_true", help="list the tasks")
    args = parser.parse_args(argv)

    if args.list or not args.task:
        try:
            defaults, tasks = load_tasks()
        except (OSError, ValueError) as error:
            print("the tasks file cannot be read: %s" % error, file=sys.stderr)
            return 2
        for name in sorted({t["name"] for t in tasks.values()}):
            entry = tasks[name]
            print("%-10s %-6s %s  [%s]" % (name, entry.get("kind") or "chat", (entry.get("about") or "")[:70],
                                           ", ".join(entry.get("aliases") or [])))
        return 0

    words = list(args.input)
    output = None
    try:
        _d, tasks = load_tasks()
    except (OSError, ValueError):
        tasks = {}
    task = tasks.get(args.task.strip().lower()) or {}
    if (task.get("kind") or "chat") == "image":
        if len(words) < 2:
            print("usage: %s image \"<prompt>\" <output file> [--model KEY]" % prog, file=sys.stderr)
            return 2
        output, words = words[-1], words[:-1]
    text = " ".join(words) if words and words != ["-"] else ("" if sys.stdin.isatty() else sys.stdin.read())
    for path in args.file:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text += "\n\n--- %s ---\n%s" % (path, fh.read())

    result = ai_command(args.task, text, room=args.room, lane=args.lane, model=args.model, output=output,
                        paid_ok=args.paid_ok)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif result.get("ok"):
        print(result.get("line") or result.get("text"))
    else:
        print("%s: %s" % (result.get("code"), result.get("error")), file=sys.stderr)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(cli())
