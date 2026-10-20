#!/usr/bin/env python3
"""local-model-bench.py - measure candidate models on the local-model host, the same way for every model.

What it measures, per model (see measurements/local-model-bench-2026-09-23.md for the results and method):

  load    load time, whether the floor admits it, layers offloaded, where the weights and KV cache live
          (from the Ollama journal), GTT used, the context Ollama picks when the client does not say
  speed   prompt tok/s at ~1.5k and ~6k tokens, generation tok/s (num_ctx 8192, temperature 0)
  tools   5 prompts through /api/chat with a `tools` array: a well-formed call, the right tool, valid args
  code    5 small tasks graded by executing the answer: 3 Python (hidden asserts), 1 PHP, 1 JS regex
  ctx     a ~10k-token prompt with a fact at its start, sent without num_ctx: is it silently truncated
          (a request with no answer after --ctx-timeout is recorded as `hung` and Ollama is restarted)
  kv      (separate run) flash attention + q8_0 KV cache vs the default: KV size at 8k/16k, speed, the fact

Thinking models are run with think off, and tools/code again with think on. A model whose /api/show
capabilities lack `tools` is recorded as one `no-tools` row and not loaded (--include-no-tools to measure it
anyway): Ollama refuses a tool request to it, and every local lane serves agent rooms.

It runs on a Linux box that has python3, node and php, and ssh access to the model host as root. Ollama is
reached through an ssh tunnel (reopened if it drops): the runtime's loopback port for measuring, the floor's
port for the one load that asks whether the floor admits the model. A production request that evicts the
bench model is expected: the measurement is repeated once with a fresh nonce, then kept as `disturbed`.

What it changes on the host, all restored: `--pause-watchdog` stops ollama-watchdog.timer for the run (its
90 s probe queues behind any long request and then restarts Ollama); `--phase kv` writes one systemd drop-in,
restarts Ollama, and removes it again, checking the drop-in directory's md5 before and after.

Stop rule, from the hypervisor: copy local-model-bench-sampler.sh there as /tmp/mon-remote.sh and start
`nohup timeout 12h bash /tmp/mon-remote.sh >> /tmp/bench-mon.log &` first (it writes `<epoch> full=<psi full avg10> ... k10temp=<C> ...` every 10 s); `--monitor-cmd`
is how this box reaches it, and each check reads the log's tail: stop when memory PSI full avg10 has been
above 5 for more than 30 s while the bench model is resident, or a sensor has read above 95 C for more than
a minute. Every model is unloaded (keep_alive 0) after. `--resume` skips phases already in --out.

  local-model-bench.py --ssh root@192.168.1.112 --models qwen3:4b,llama3.2:3b --out r.jsonl --resume \\
      --monitor mon.log --monitor-cmd 'ssh.exe|root@192.168.1.152' --php ./php --pause-watchdog
  local-model-bench.py --summarize r.jsonl
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

DIRECT_PORT = 11436   # tunnel -> 127.0.0.1:11435 (ollama)
FLOOR_PORT = 11437    # tunnel -> 127.0.0.1:11434 (ollama-floor)

ARGS = None
OUT = None


# ------------------------------------------------------------------ plumbing
def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def emit(rec):
    rec["ts"] = int(time.time())
    OUT.write(json.dumps(rec) + "\n")
    OUT.flush()


def remote(cmd, timeout=60):
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", ARGS.ssh, cmd], capture_output=True, text=True, timeout=timeout)
    return r.stdout


TUNNEL = None


def open_tunnel():
    """(Re)open the tunnel and wait until it really listens; an old one still holding the ports is killed first."""
    import socket
    global TUNNEL
    if TUNNEL and TUNNEL.poll() is None:
        TUNNEL.terminate()
        try:
            TUNNEL.wait(10)
        except subprocess.TimeoutExpired:
            TUNNEL.kill()
    for attempt in range(6):
        TUNNEL = subprocess.Popen(["ssh", "-N", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
                                   "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4", "-o", "ConnectTimeout=15",
                                   "-L", "%d:127.0.0.1:11435" % DIRECT_PORT, "-L", "%d:127.0.0.1:11434" % FLOOR_PORT, ARGS.ssh],
                                  stderr=subprocess.PIPE, text=True)
        for _ in range(40):
            if TUNNEL.poll() is not None:
                break
            try:
                socket.create_connection(("127.0.0.1", DIRECT_PORT), timeout=2).close()
                return
            except OSError:
                time.sleep(0.5)
        err = TUNNEL.stderr.read()[-300:] if TUNNEL.poll() is not None else "not listening after 20 s"
        log("tunnel did not come up (%s); retrying" % err.strip())
        if TUNNEL.poll() is None:
            TUNNEL.kill()
        time.sleep(10)
    raise ConnectionError("the tunnel to %s could not be opened" % ARGS.ssh)


def api(port, path, body=None, timeout=1800):
    """A request through the tunnel; a dropped tunnel is reopened and the request repeated (8 tries)."""
    for attempt in range(8):
        try:
            return _api(port, path, body, timeout)
        except (urllib.error.URLError, ConnectionError, OSError) as e:
            if isinstance(e, (urllib.error.HTTPError, TimeoutError)):
                raise
            log("tunnel/request failed (%s); reopening the tunnel" % e)
            time.sleep(5 * (attempt + 1))
            open_tunnel()
    return _api(port, path, body, timeout)


def _api(port, path, body=None, timeout=1800):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=data,
                                 headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}"), time.monotonic() - t0
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(raw), time.monotonic() - t0
        except ValueError:
            return e.code, {"error": raw[:500]}, time.monotonic() - t0


class Unsafe(Exception):
    pass


BENCH_MODEL = None   # the model this run has loaded; the stop rule only applies while it is resident


def monitor_lines():
    """The last samples: fetched from the hypervisor with a one-shot call, and appended to --monitor."""
    try:
        r = subprocess.run(ARGS.monitor_cmd.split("|") + ["tail -12 /tmp/bench-mon.log"],
                           capture_output=True, text=True, timeout=60)
        lines = [ln for ln in r.stdout.splitlines() if re.match(r"^\d+ full=", ln)]
    except Exception as e:
        log("monitor read failed: %s" % e)
        return []
    if lines and ARGS.monitor:
        with open(ARGS.monitor, "a") as f:
            f.write(lines[-1] + "\n")
    return lines


def safety():
    """Stop rule, from the hypervisor's monitor log.

    Memory: stop only when PSI full avg10 > 5 for more than 30 s AND a bench model is resident. A spike
    caused by a production load (the gateway evicting the bench model) is waited out, not a stop.
    Heat: stop when any sensor has read above 95 C for more than a minute.
    """
    if not ARGS.monitor_cmd:
        return
    for _ in range(60):
        lines = monitor_lines()
        now = now_remote()
        if not lines or now - int(lines[-1].split()[0]) > 60:
            log("monitor log is stale; waiting")
            time.sleep(10)
            continue
        samples = [(int(ln.split()[0]), float(re.search(r"full=([\d.]+)", ln).group(1)),
                    max([int(t) for t in re.findall(r"(?:k10temp|amdgpu|nvme)=(\d+)", ln)] or [0])) for ln in lines]
        recent_hot = [c for t, _, c in samples if t >= now - 70]
        if len(recent_hot) >= 6 and all(c > 95 for c in recent_hot):
            raise Unsafe("temperature above 95 C for over a minute: %s" % lines[-1])
        high = [f for t, f, _ in samples if t >= now - 40]
        if samples[-1][1] <= 5:
            return
        resident = BENCH_MODEL and any(same(m["name"], BENCH_MODEL) for m in ps())
        if len(high) >= 4 and all(f > 5 for f in high) and resident:
            raise Unsafe("memory PSI full avg10 > 5 for over 30 s with %s resident: %s" % (BENCH_MODEL, lines[-1]))
        log("PSI full %.2f > 5 (bench model resident: %s); waiting" % (samples[-1][1], bool(resident)))
        time.sleep(10)
    raise Unsafe("monitor stale or pressure high for 10 minutes")


def same(a, b):
    """Ollama reports an untagged model as name:latest."""
    tag = lambda n: n if ":" in n else n + ":latest"
    return bool(a and b) and tag(a) == tag(b)


def ps():
    _, j, _ = api(DIRECT_PORT, "/api/ps", timeout=30)
    return j.get("models", [])


def unload_all():
    for m in ps():
        api(DIRECT_PORT, "/api/generate", {"model": m["name"], "keep_alive": 0}, timeout=120)
    for _ in range(30):
        if not ps():
            return
        time.sleep(1)


def now_remote():
    """The model host's clock: WSL's wall clock jumps, and the journal is read by the host's time."""
    return int(remote("date +%s").strip())


def gtt_mb():
    try:
        return int(remote("cat /sys/class/drm/card0/device/mem_info_gtt_used").strip()) // 1048576
    except ValueError:
        return None


def journal_since(epoch):
    return remote("journalctl -u ollama --no-pager -o cat --since @%d" % epoch)


def parse_load_journal(text):
    out = {}
    m = re.findall(r'offloaded (\d+)/(\d+) layers to GPU', text)
    if m:
        out["offloaded"] = "%s/%s" % m[-1]
    w = re.findall(r'msg="model weights" device=(\S+) size="([^"]+)"', text)
    if w:
        out["weights"] = dict(w[-4:])
    k = re.findall(r'msg="kv cache" device=(\S+) size="([^"]+)"', text)
    if k:
        out["kv_cache"] = dict(k[-4:])
    g = re.findall(r'msg="compute graph" device=(\S+) size="([^"]+)"', text)
    if g:
        out["compute_graph"] = dict(g[-4:])
    t = re.findall(r'truncating input prompt.*', text)
    if t:
        out["truncation"] = t[-1][:200]
    fa = re.findall(r'flash_attn[^\n]{0,80}|flash attention[^\n]{0,80}', text)
    if fa:
        out["flash_attn_log"] = fa[-1][:120]
    return out


# ------------------------------------------------------------------ prompts
WORDS_A = ["shipment", "invoice", "server", "report", "container", "ticket", "meeting", "release", "backup", "audit"]
WORDS_B = ["Lisbon", "Kyiv", "Osaka", "Denver", "Nairobi", "Oslo", "Lima", "Hanoi", "Perth", "Quebec"]
WORDS_C = ["arrived late", "was approved", "failed twice", "was rescheduled", "passed review", "was archived",
           "needs a signature", "was rolled back", "doubled in size", "was split in two"]


def filler(n_sentences, seed):
    rnd = random.Random(seed)
    out = []
    for i in range(n_sentences):
        out.append("Record %d: the %s from %s %s on day %d, according to team %s." % (
            i + 1, rnd.choice(WORDS_A), rnd.choice(WORDS_B), rnd.choice(WORDS_C), rnd.randint(1, 365),
            rnd.choice("ABCDEFGH")))
    return " ".join(out)


# about 24 tokens per sentence with these tokenisers; the real count is recorded from prompt_eval_count
SENT_1K5 = 62
SENT_6K = 250
SENT_10K = 420

TOOLS = [
    {"type": "function", "function": {
        "name": "read_file", "description": "Read a file from the repository and return its contents.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "Path relative to the repository root"}},
                       "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "run_tests", "description": "Run tests with pytest and return the output. `target` is a directory, a file, or file::test_name.",
        "parameters": {"type": "object", "properties": {"target": {"type": "string", "description": "What to run, e.g. tests/ or tests/test_x.py::test_y"}},
                       "required": ["target"]}}},
    {"type": "function", "function": {
        "name": "search_code", "description": "Search the repository for a string and return matching lines as path:line: text.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string", "description": "Text to search for"}},
                       "required": ["query"]}}},
]
TOOL_SYSTEM = ("You are a coding agent working in a Python repository. You cannot see any file until you read it. "
               "Use the provided tools to act; do not describe what you would do.")
TOOL_CASES = [
    ("read", [{"role": "user", "content": "Open src/app/config.py and tell me what it contains."}],
     "read_file", "path", "src/app/config.py"),
    ("tests-dir", [{"role": "user", "content": "Run the tests in tests/unit and tell me which ones fail."}],
     "run_tests", "target", "tests/unit"),
    ("search", [{"role": "user", "content": "Where is the function parse_invoice defined in this repository?"}],
     "search_code", "query", "parse_invoice"),
    ("tests-one", [{"role": "user", "content": "CI says tests/test_billing.py::test_refund fails. Run only that test."}],
     "run_tests", "target", "test_billing.py"),
    ("chain", [
        {"role": "user", "content": "Find where MAX_RETRIES is set, then open that file."},
        {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "search_code", "arguments": {"query": "MAX_RETRIES ="}}}]},
        {"role": "tool", "content": "lib/net/retry.py:12: MAX_RETRIES = 3"},
    ], "read_file", "path", "lib/net/retry.py"),
]

CODE_TASKS = [
    ("py-ipv4", "python",
     "Write a Python function `is_valid_ipv4(s: str) -> bool` that returns True only for a dotted-quad IPv4 "
     "address: exactly four decimal parts separated by dots, each 0-255, no leading zeros (\"0\" is fine, "
     "\"01\" is not), no signs or whitespace. Reply with the function in one ```python code block.",
     "assert is_valid_ipv4('192.168.1.1')\nassert is_valid_ipv4('0.0.0.0')\nassert is_valid_ipv4('255.255.255.255')\n"
     "assert not is_valid_ipv4('256.1.1.1')\nassert not is_valid_ipv4('1.2.3')\nassert not is_valid_ipv4('01.2.3.4')\n"
     "assert not is_valid_ipv4('1.2.3.4 ')\nassert not is_valid_ipv4('a.b.c.d')\nassert not is_valid_ipv4('1..2.3')\n"
     "assert not is_valid_ipv4('')\nassert not is_valid_ipv4('1.2.3.4.5')\nassert not is_valid_ipv4('+1.2.3.4')\n"),
    ("py-fix", "python",
     "This function has a bug. Return the corrected function in one ```python code block.\n\n```python\n"
     "def moving_average(xs, k):\n    \"\"\"Return the averages of every window of k consecutive items, in order.\"\"\"\n"
     "    out = []\n    for i in range(len(xs) - k):\n        out.append(sum(xs[i:i + k]) / k)\n    return out\n```",
     "assert moving_average([1, 2, 3, 4], 2) == [1.5, 2.5, 3.5]\nassert moving_average([5], 1) == [5.0]\n"
     "assert moving_average([1, 2], 3) == []\nassert moving_average([2, 4, 6], 3) == [4.0]\n"),
    ("py-merge", "python",
     "Write a Python function `merge_intervals(intervals: list[list[int]]) -> list[list[int]]` that merges "
     "overlapping closed intervals (touching ones like [1,4] and [4,5] count as overlapping) and returns them "
     "sorted by start. The input may be unsorted and may be empty. Reply with the function in one ```python code block.",
     "assert merge_intervals([]) == []\nassert merge_intervals([[1,3],[2,6],[8,10],[15,18]]) == [[1,6],[8,10],[15,18]]\n"
     "assert merge_intervals([[1,4],[4,5]]) == [[1,5]]\nassert merge_intervals([[8,10],[1,3],[2,6]]) == [[1,6],[8,10]]\n"
     "assert merge_intervals([[1,10],[2,3]]) == [[1,10]]\n"),
    ("php-camel", "php",
     "Write a PHP function `snake_to_camel(string $s): string` whose body is a single return statement, converting "
     "snake_case to lowerCamelCase: 'user_first_name' becomes 'userFirstName', 'id' stays 'id'. "
     "Reply with the function in one ```php code block.",
     "if (snake_to_camel('user_first_name') !== 'userFirstName') { echo 'FAIL1'; exit(1); }\n"
     "if (snake_to_camel('id') !== 'id') { echo 'FAIL2'; exit(1); }\n"
     "if (snake_to_camel('a_b_c') !== 'aBC') { echo 'FAIL3'; exit(1); }\n"
     "if (snake_to_camel('order_id') !== 'orderId') { echo 'FAIL4'; exit(1); }\necho 'OK';\n"),
    ("js-regex", "js",
     "Write a JavaScript regular expression literal that matches a whole string that is a CSS hex colour: '#' "
     "followed by exactly 3 or exactly 6 hexadecimal digits, case-insensitive. Reply with only the literal, like "
     "/.../i, in one ```js code block.",
     None),
]
JS_CASES = {"#fff": True, "#A1B2C3": True, "#0aF": True, "#abcd": False, "fff": False, "#ggg": False,
            "#fff ": False, "x#fff": False, "#1234567": False, "#12345": False}


# ------------------------------------------------------------------ grading
def code_block(text, lang):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    blocks = re.findall(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", text, flags=re.S)
    if not blocks:
        return text.strip()
    want = {"python": ("python", "py"), "php": ("php",), "js": ("js", "javascript")}[lang]
    for tag, body in blocks:
        if tag.lower() in want:
            return body
    return blocks[0][1]


def run(cmd, stdin=None, timeout=15):
    try:
        r = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr)[-300:]
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def grade(task, answer):
    name, lang, _, tests = task
    code = code_block(answer, lang)
    with tempfile.TemporaryDirectory() as d:
        if lang == "python":
            p = os.path.join(d, "t.py")
            open(p, "w").write(code + "\n\n" + tests + "print('OK')\n")
            rc, out = run([sys.executable, p])
        elif lang == "php":
            body = re.sub(r"^\s*<\?php", "", code).replace("?>", "")
            p = os.path.join(d, "t.php")
            open(p, "w").write("<?php\n" + body + "\n" + tests)
            rc, out = run([ARGS.php, p])
        else:
            m = re.search(r"(/(?:\\.|\[(?:\\.|[^\]\n])*\]|[^/\\\n\[])+/[dgimsuy]*)", code)
            if not m:
                return False, "no regex literal found"
            js = ("const re0 = %s; const re = new RegExp(re0.source, re0.flags.replace('g',''));\n"
                  "const cases = %s; let bad = [];\n"
                  "for (const [s, want] of Object.entries(cases)) if (re.test(s) !== want) bad.push(s);\n"
                  "if (bad.length) { console.log('FAIL ' + JSON.stringify(bad)); process.exit(1); } console.log('OK');\n"
                  % (m.group(1), json.dumps(JS_CASES)))
            p = os.path.join(d, "t.js")
            open(p, "w").write(js)
            rc, out = run(["node", p])
    return rc == 0 and "OK" in out, out.strip()[-160:]


def grade_tool(resp, want_tool, want_arg, want_sub):
    msg = resp.get("message", {}) if isinstance(resp, dict) else {}
    calls = msg.get("tool_calls") or []
    r = {"well_formed": False, "right_tool": False, "valid_args": False}
    if not calls:
        c = (msg.get("content") or "").strip()
        r["note"] = ("text instead of a call: " + c[:120]) if c else ("error: " + str(resp.get("error", ""))[:160] if resp.get("error") else "empty")
        return r
    f = calls[0].get("function", {})
    args = f.get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = None
    r["well_formed"] = isinstance(args, dict) and bool(f.get("name"))
    r["right_tool"] = f.get("name") == want_tool
    v = args.get(want_arg) if isinstance(args, dict) else None
    r["valid_args"] = isinstance(v, str) and want_sub in v
    r["call"] = {"name": f.get("name"), "arguments": args}
    return r


# ------------------------------------------------------------------ phases
def show(model):
    _, j, _ = api(DIRECT_PORT, "/api/show", {"model": model}, timeout=60)
    return j


def _chat(model, messages, opts, think, tools, timeout):
    safety()
    body = {"model": model, "messages": messages, "stream": False, "options": opts, "keep_alive": "30m"}
    if think is not None:
        body["think"] = think
    if tools:
        body["tools"] = tools
    return api(DIRECT_PORT, "/api/chat", body, timeout=timeout)


def chat(model, messages, opts, think=None, tools=None, timeout=1800, expect_reload=False):
    """One measured request. If a production request evicted the bench model since the last one, the
    measurement is repeated once; if that is disturbed too, it is kept and marked `disturbed`."""
    for attempt in (1, 2):
        evicted = not expect_reload and not any(same(m["name"], model) for m in ps())
        st, j, dt = _chat(model, messages, opts, think, tools, timeout)
        others = [m["name"] for m in ps() if not same(m["name"], model)]
        disturbed = evicted or bool(others)
        if isinstance(j, dict):
            j["_attempt"] = attempt
            j["_disturbed"] = disturbed
        if not disturbed or attempt == 2:
            return st, j, dt
        log("disturbed by a production load (evicted=%s, others=%s); retrying once" % (evicted, others))
        # a fresh nonce: the identical prompt would be served from Ollama's prompt cache and read at
        # thousands of tok/s (seen: 20899 and 30260 tok/s before this)
        messages = [dict(m) for m in messages]
        for m in messages:
            if m["role"] == "user":
                m["content"] = "Retry %08x. %s" % (random.getrandbits(32), m["content"])
                break
        time.sleep(3)
    return st, j, dt


def rates(j):
    pe, pd = j.get("prompt_eval_count", 0), j.get("prompt_eval_duration", 0)
    ee, ed = j.get("eval_count", 0), j.get("eval_duration", 0)
    return {"prompt_tokens": pe, "prompt_tps": round(pe / (pd / 1e9), 1) if pd else None,
            "gen_tokens": ee, "gen_tps": round(ee / (ed / 1e9), 1) if ed else None,
            "load_s": round(j.get("load_duration", 0) / 1e9, 1), "total_s": round(j.get("total_duration", 0) / 1e9, 1),
            "disturbed": j.get("_disturbed", False)}


def phase_load(model, info):
    unload_all()
    time.sleep(2)
    g0 = gtt_mb()
    t0 = now_remote() - 1
    safety()
    for attempt in range(3):
        st, j, wall = api(FLOOR_PORT, "/api/generate", {"model": model, "prompt": "", "keep_alive": "30m",
                                                        "options": {"num_ctx": 8192}}, timeout=900)
        err = j.get("error", "") if isinstance(j, dict) else ""
        # only the floor's own verdict is a refusal; anything else (Ollama restarting, a reset) is retried
        if st == 200 or "would leave" in err:
            break
        log("load failed without a floor verdict (http %s: %s); retrying" % (st, err[:120]))
        time.sleep(20)
    rec = {"model": model, "phase": "load", "http": st, "wall_s": round(wall, 1), "gtt_before_mb": g0}
    if st != 200:
        rec["refused" if "would leave" in err else "load_error"] = err[:400]
        emit(rec)
        return rec
    time.sleep(2)
    rec["load_s"] = round(j.get("load_duration", 0) / 1e9, 1) or round(wall, 1)
    rec["gtt_after_mb"] = gtt_mb()
    rec.update(parse_load_journal(journal_since(t0)))
    p = [m for m in ps() if m["name"].startswith(model.split(":")[0])]
    if p:
        rec["ps_size_mb"] = p[0].get("size", 0) // 1048576
        rec["ps_vram_mb"] = p[0].get("size_vram", 0) // 1048576
        rec["ps_ctx"] = p[0].get("context_length")
    rec["capabilities"] = info.get("capabilities")
    rec["params"] = info.get("details", {}).get("parameter_size")
    rec["quant"] = info.get("details", {}).get("quantization_level")
    emit(rec)
    return rec


def phase_speed(model, think_off):
    think = False if think_off else None
    opts = {"num_ctx": 8192, "temperature": 0, "num_predict": 128, "seed": 1}
    out = {"model": model, "phase": "speed"}
    for label, n in (("p1k5", SENT_1K5), ("p6k", SENT_6K)):
        nonce = "%08x" % random.getrandbits(32)
        prompt = "Session %s.\n%s\n\nIn one sentence: which city appears most often in the records above?" % (nonce, filler(n, n))
        st, j, _ = chat(model, [{"role": "user", "content": prompt}], opts, think)
        out[label] = rates(j) if st == 200 else {"error": str(j)[:200]}
    st, j, _ = chat(model, [{"role": "user", "content": "Write about 250 words on the history of lighthouses."}],
                    dict(opts, num_predict=256), think)
    out["gen"] = rates(j) if st == 200 else {"error": str(j)[:200]}
    emit(out)


def phase_tools(model, think):
    res = []
    for name, msgs, tool, arg, sub in TOOL_CASES:
        st, j, dt = chat(model, [{"role": "system", "content": TOOL_SYSTEM}] + msgs,
                         {"num_ctx": 8192, "temperature": 0, "num_predict": 2048 if think else 512, "seed": 1},
                         think, TOOLS)
        g = grade_tool(j if st == 200 else {"error": j.get("error", str(j))}, tool, arg, sub)
        g.update({"case": name, "s": round(dt, 1), "gen_tokens": j.get("eval_count"), "disturbed": j.get("_disturbed")})
        res.append(g)
    ok = sum(1 for r in res if r["well_formed"] and r["right_tool"] and r["valid_args"])
    emit({"model": model, "phase": "tools", "think": think, "pass": ok, "of": len(res),
          "well_formed": sum(r["well_formed"] for r in res), "right_tool": sum(r["right_tool"] for r in res),
          "valid_args": sum(r["valid_args"] for r in res), "cases": res})


def phase_code(model, think):
    res = []
    for task in CODE_TASKS:
        st, j, dt = chat(model, [{"role": "user", "content": task[2]}],
                         {"num_ctx": 8192, "temperature": 0, "num_predict": 3072 if think else 1024, "seed": 1}, think)
        ans = j.get("message", {}).get("content", "") if st == 200 else ""
        ok, detail = grade(task, ans) if ans.strip() else (False, "empty answer (http %s, %s tokens)" % (st, j.get("eval_count")))
        res.append({"task": task[0], "pass": ok, "detail": detail, "answer": ans[-600:], "s": round(dt, 1), "gen_tokens": j.get("eval_count"),
                    "disturbed": j.get("_disturbed")})
    emit({"model": model, "phase": "code", "think": think, "pass": sum(r["pass"] for r in res), "of": len(res), "cases": res})


FACT = "The secret deployment codeword is PELICAN-4471."


def fact_prompt():
    nonce = "%08x" % random.getrandbits(32)
    return ("Session %s. %s Remember it.\n\n%s\n\nQuestion: what is the secret deployment codeword stated at the very "
            "beginning of this message? Answer with the codeword only." % (nonce, FACT, filler(SENT_10K, 10)))


def phase_ctx(model, think_off, num_ctx=None, label="default"):
    think = False if think_off else None
    opts = {"temperature": 0, "num_predict": 32, "seed": 1}
    if num_ctx:
        opts["num_ctx"] = num_ctx
    t0 = now_remote() - 1
    try:
        st, j, dt = chat(model, [{"role": "user", "content": fact_prompt()}], opts, think, expect_reload=True,
                         timeout=ARGS.ctx_timeout)
    except (TimeoutError, urllib.error.URLError) as e:
        # Seen on 0.21.2/Vulkan: a prompt truncated to exactly num_ctx can leave the runner idle and the
        # request unanswered. Record it, then do what the watchdog would do.
        jl = parse_load_journal(journal_since(t0))
        p = [m for m in ps() if m["name"].startswith(model.split(":")[0])]
        rec = {"model": model, "phase": "ctx", "label": label, "num_ctx_sent": num_ctx, "hung": True,
               "ctx_in_use": p[0].get("context_length") if p else None, "recalled": False,
               "error": "no answer within %d s (%s)" % (ARGS.ctx_timeout, e), "gtt_mb": gtt_mb(),
               "truncation": jl.get("truncation")}
        emit(rec)
        log("ctx request hung; restarting ollama")
        remote("systemctl restart ollama && sleep 5")
        return rec
    ans = j.get("message", {}).get("content", "") if st == 200 else str(j)[:200]
    p = [m for m in ps() if m["name"].startswith(model.split(":")[0])]
    rec = {"model": model, "phase": "ctx", "label": label, "num_ctx_sent": num_ctx,
           "ctx_in_use": p[0].get("context_length") if p else None, "answer": ans.strip()[:80],
           "recalled": "PELICAN-4471" in ans, "s": round(dt, 1)}
    rec.update(rates(j) if st == 200 else {})
    rec.update({k: v for k, v in parse_load_journal(journal_since(t0)).items() if k in ("truncation", "kv_cache")})
    emit(rec)
    return rec


DROPIN_DIR = "/etc/systemd/system/ollama.service.d"


def dropin_md5():
    return remote("cd %s && md5sum * | sort | md5sum" % DROPIN_DIR).strip()


def phase_kv(model, think_off):
    """Flash attention and KV quantisation: set by a temporary drop-in, removed after, md5-checked."""
    before = dropin_md5()
    configs = [("f16 no-FA", None), ("FA q8_0", ("1", "q8_0"))]
    try:
        for label, env in configs:
            unload_all()
            if env:
                remote("printf '[Service]\\nEnvironment=\"OLLAMA_FLASH_ATTENTION=%s\"\\nEnvironment=\"OLLAMA_KV_CACHE_TYPE=%s\"\\n' > %s/30-kvtest.conf"
                       % (env[0], env[1], DROPIN_DIR))
            else:
                remote("rm -f %s/30-kvtest.conf" % DROPIN_DIR)
            remote("systemctl daemon-reload && systemctl restart ollama && sleep 4")
            for _ in range(30):
                try:
                    api(DIRECT_PORT, "/api/version", timeout=5)
                    break
                except Exception:
                    time.sleep(2)
            for ctx in (8192, 16384):
                unload_all()
                t0 = now_remote() - 1
                safety()
                st, j, _ = api(DIRECT_PORT, "/api/generate", {"model": model, "prompt": "", "keep_alive": "30m",
                                                              "options": {"num_ctx": ctx}}, timeout=900)
                time.sleep(2)
                jl = parse_load_journal(journal_since(t0))
                rec = {"model": model, "phase": "kv", "config": label, "num_ctx": ctx, "http": st,
                       "kv_cache": jl.get("kv_cache"), "compute_graph": jl.get("compute_graph"),
                       "offloaded": jl.get("offloaded"), "gtt_mb": gtt_mb(), "flash_attn_log": jl.get("flash_attn_log")}
                if ctx == 16384 and st == 200:
                    think = False if think_off else None
                    st2, j2, dt2 = chat(model, [{"role": "user", "content": fact_prompt()}],
                                        {"num_ctx": 16384, "temperature": 0, "num_predict": 32, "seed": 1}, think)
                    ans = j2.get("message", {}).get("content", "") if st2 == 200 else str(j2)[:200]
                    rec["fact10k"] = dict(rates(j2) if st2 == 200 else {}, recalled="PELICAN-4471" in ans, answer=ans.strip()[:60])
                    st3, j3, _ = chat(model, [{"role": "user", "content": "Write about 250 words on the history of lighthouses."}],
                                      {"num_ctx": 16384, "temperature": 0, "num_predict": 256, "seed": 1}, think)
                    rec["gen"] = rates(j3) if st3 == 200 else {"error": str(j3)[:200]}
                emit(rec)
                log(model, label, ctx, rec.get("kv_cache"), rec.get("fact10k", {}).get("prompt_tps"))
    finally:
        unload_all()
        remote("rm -f %s/30-kvtest.conf && systemctl daemon-reload && systemctl restart ollama" % DROPIN_DIR)
        after = dropin_md5()
        emit({"phase": "kv-restore", "model": model, "md5_before": before, "md5_after": after, "same": before == after})
        log("drop-in dir md5 before", before, "after", after)
        if before != after:
            raise SystemExit("drop-in directory differs after restore - fix by hand")


# ------------------------------------------------------------------ summary
def summarize(path):
    rows = {}
    for ln in open(path):
        r = json.loads(ln)
        m = r.get("model")
        if not m:
            continue
        d = rows.setdefault(m, {})
        ph = r["phase"]
        if ph in ("tools", "code"):
            d["%s_%s" % (ph, "on" if r.get("think") else "off")] = "%d/%d" % (r["pass"], r["of"])
        elif ph == "no-tools":
            d["no_tools"] = r.get("capabilities")
        elif ph == "ctx" and r.get("label") == "default":
            d["ctx"] = "%s tok read, %s" % (r.get("prompt_tokens"), "recalled" if r["recalled"] else "LOST")
            d["ctx_default"] = r.get("ctx_in_use")
        else:
            d[ph] = r
    print("| model | load s | GTT MB | offload | pp 1.5k | pp 6k | gen | tools off | tools on | code off | code on | 10k no num_ctx |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for m, d in rows.items():
        L, S = d.get("load", {}), d.get("speed", {})
        if "no_tools" in d and not L:
            print("| %s | no tool capability (capabilities=%s) | | | | | | | | | | |" % (m, d["no_tools"]))
            continue
        if L.get("refused"):
            print("| %s | refused by floor | | | | | | | | | | |" % m)
            continue
        gtt = (L.get("gtt_after_mb") or 0) - (L.get("gtt_before_mb") or 0)
        print("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            m, L.get("load_s"), gtt, L.get("offloaded"), S.get("p1k5", {}).get("prompt_tps"),
            S.get("p6k", {}).get("prompt_tps"), S.get("gen", {}).get("gen_tps"),
            d.get("tools_off", "-"), d.get("tools_on", "-"), d.get("code_off", "-"), d.get("code_on", "-"), d.get("ctx", "-")))


# ------------------------------------------------------------------ main
def main():
    global ARGS, OUT, BENCH_MODEL
    ap = argparse.ArgumentParser()
    ap.add_argument("--ssh", default="root@192.168.1.112")
    ap.add_argument("--models", default="")
    ap.add_argument("--out", default="local-model-bench.jsonl")
    ap.add_argument("--monitor", default="")
    ap.add_argument("--php", default="php")
    ap.add_argument("--monitor-cmd", default="",
                    help="argv joined by | that runs a command on the hypervisor, e.g. ssh.exe|root@serv1; /tmp/mon-remote.sh must be there")
    ap.add_argument("--resume", action="store_true", help="skip phases already recorded in --out")
    ap.add_argument("--ctx-timeout", type=int, default=420, help="seconds before the 10k-fact request counts as hung")
    ap.add_argument("--pause-watchdog", action="store_true",
                    help="stop ollama-watchdog.timer for the run (its 90 s probe restarts Ollama under a long request)")
    ap.add_argument("--include-no-tools", action="store_true",
                    help="also measure models whose /api/show capabilities lack 'tools' (skipped by default)")
    ap.add_argument("--phases", default="load,speed,tools,code,ctx")
    ap.add_argument("--summarize", default="")
    ARGS = ap.parse_args()
    if ARGS.summarize:
        return summarize(ARGS.summarize)
    open_tunnel()
    if ARGS.pause_watchdog:
        # The watchdog's probe waits behind any request longer than its 90 s timeout (NUM_PARALLEL=1) and
        # then restarts Ollama, killing that request. Measured three times on 2026-09-23. Paused for the run,
        # restored on exit whatever happens.
        import atexit
        import signal
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, lambda *a: sys.exit(128 + a[0]))
        was = remote("systemctl is-active ollama-watchdog.timer").strip()
        remote("systemctl stop ollama-watchdog.timer")
        atexit.register(lambda: remote("systemctl start ollama-watchdog.timer") if was == "active" else None)
        log("watchdog timer was %s; paused for the run" % was)
    done = set()
    if ARGS.resume and os.path.exists(ARGS.out):
        for ln in open(ARGS.out):
            r = json.loads(ln)
            if r.get("model"):
                done.add((r["model"], r["phase"], r.get("think")))
                if r["phase"] == "load" and "would leave" in (r.get("refused") or ""):
                    done.add((r["model"], "refused", None))
    OUT = open(ARGS.out, "a")
    emit({"phase": "meta", "floor_md5": remote("md5sum /usr/local/bin/ollama-floor").split()[:1],
          "floor_conf": remote("grep -h ^OLLAMA_FLOOR /etc/default/ollama-floor").strip(),
          "ollama": api(DIRECT_PORT, "/api/version", timeout=10)[1].get("version"),
          "dropins": remote("ls %s" % DROPIN_DIR).split()})
    phases = ARGS.phases.split(",")
    try:
        for model in [m for m in ARGS.models.split(",") if m]:
            info = show(model)
            if "error" in info:
                emit({"model": model, "phase": "missing", "error": info["error"]})
                continue
            caps = info.get("capabilities") or []
            thinks = "thinking" in caps
            log("==", model, caps)
            if "tools" not in caps and not ARGS.include_no_tools:
                # Every local lane serves agent rooms: Ollama refuses a `tools` request to such a model
                # ("does not support tools"), so it has no consumer here. One row, no load, no runs.
                if (model, "no-tools", None) not in done:
                    emit({"model": model, "phase": "no-tools", "capabilities": caps,
                          "note": "no tool capability (capabilities=%s)" % caps})
                log("skipped, no tool capability:", model)
                continue
            BENCH_MODEL = model
            if (model, "refused", None) in done or (model, "ctx", None) in done or (model, "missing", None) in done:
                log("already done:", model)
                continue
            skip = lambda ph, th=None: (model, ph, th) in done
            try:
                if "load" in phases:
                    L = phase_load(model, info)
                    if L.get("refused") or L.get("load_error"):
                        log("not loaded:", L.get("refused") or L.get("load_error"))
                        continue
                if "speed" in phases and not skip("speed"):
                    phase_speed(model, thinks)
                if "tools" in phases:
                    if not skip("tools", False if thinks else None):
                        phase_tools(model, False if thinks else None)
                    if thinks and not skip("tools", True):
                        phase_tools(model, True)
                if "code" in phases:
                    if not skip("code", False if thinks else None):
                        phase_code(model, False if thinks else None)
                    if thinks and not skip("code", True):
                        phase_code(model, True)
                if "ctx" in phases:
                    phase_ctx(model, thinks)
                if "kv" in phases:
                    phase_kv(model, thinks)
            finally:
                unload_all()
                log("unloaded", model)
    except Unsafe as e:
        log("STOPPED:", e)
        emit({"phase": "stopped", "reason": str(e)})
        unload_all()
        sys.exit(3)
    finally:
        if TUNNEL:
            TUNNEL.terminate()


if __name__ == "__main__":
    main()
