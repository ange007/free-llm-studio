#!/usr/bin/env python3
"""snippet-lane-bench.py - the local-model bench's code tasks, sent the way `write_code` sends them.

Reuses, does not reinvent: the five CODE_TASKS, JS_CASES and `code_block` come from
local-model-bench.py (the harness that measured granite4:tiny-h at 4/5), and the prompt comes from
devtools-stacks/snippet-mcp/write_code.py - the exact system prompt and layout the tool sends. So a
pass here is a pass for the tool's own request, and granite's figure is comparable across both files.

Two steps, because the key and the graders live on different machines:

  gen    on a host that holds a gateway key (devtools: /opt/stacks/snippet-mcp/.env):
           LITELLM_URL=... LITELLM_KEY=... snippet-lane-bench.py gen --models snippet,snippet-fb1 \\
               --reps 2 --out gen.jsonl
         each (model, task, rep) is one bare completion with `disable_fallbacks`, so the row says which
         route answered. `--size N` adds read-only context padding until the prompt is ~N tokens - the
         question "does this route accept a request at the lane's cap", on the py-fix task.
  grade  anywhere with python3 and node; PHP through --php-cmd (a command reading the script on stdin):
           snippet-lane-bench.py grade gen.jsonl --php-cmd "ssh root@app-host docker run --rm -i php:8.3-cli php"
"""
import argparse
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def bench_module():
    return load("local_model_bench", os.path.join(HERE, "local-model-bench.py"))


def tool_module(path=None):
    path = path or os.path.join(HERE, "..", "devtools-stacks", "snippet-mcp", "write_code.py")
    return load("write_code", path)


PAD_LINE = ("def helper_%d(values):\n    \"\"\"Unrelated context the task does not need.\"\"\"\n"
            "    return [v * %d for v in values if v %% 2 == 0]\n")


def padding(n_tokens):
    """Read-only context of roughly `n_tokens` tokens: ~37 a helper by the gateway's own counter.

    The first probe on 2026-09-23 assumed 22 and asked for 5,800 - the prompt came out at 9,570. The
    size results in the measurement file are reported at the counted size, not the asked-for one.
    """
    return "\n".join(PAD_LINE % (i, i) for i in range(max(0, n_tokens) // 37))


def gen(args):
    bench = bench_module()
    tool = tool_module(args.tool)
    url = os.environ["LITELLM_URL"].rstrip("/")
    key = os.environ["LITELLM_KEY"]
    tasks = [t for t in bench.CODE_TASKS if not args.tasks or t[0] in args.tasks.split(",")]
    out = open(args.out, "a", encoding="utf-8")
    for rep in range(args.reps):
        for model in [m for m in args.models.split(",") if m]:
            for name, lang, prompt, _tests in tasks:
                if args.size and name != "py-fix":
                    continue
                context = [padding(args.size - 250)] if args.size else None
                messages = tool.build_messages(prompt, lang, context)
                tokens, how = tool.count_tokens(url, key, messages)
                body = {"model": model, "messages": messages, "max_tokens": tool.MAX_OUTPUT,
                        "temperature": 0.1, "disable_fallbacks": True}
                started = time.time()
                row = {"model": model, "task": name, "lang": lang, "rep": rep, "size": args.size or 0,
                       "prompt_tokens_counted": tokens, "counted_by": how, "when": int(started)}
                try:
                    import requests
                    r = requests.post(url + "/chat/completions", timeout=args.timeout, json=body,
                                      headers={"Authorization": "Bearer " + key,
                                               "x-litellm-spend-logs-metadata": json.dumps(
                                                   {"caller": "snippet-lane-bench", "via": "header"})})
                    row["status"] = r.status_code
                    if r.ok:
                        data = r.json()
                        choice = (data.get("choices") or [{}])[0] or {}
                        row["answer"] = (choice.get("message") or {}).get("content") or ""
                        row["finish_reason"] = choice.get("finish_reason")
                        row["served"] = r.headers.get("x-litellm-model-name") or data.get("model")
                        row["usage"] = data.get("usage")
                    else:
                        row["error"] = r.text[:400]
                except Exception as exc:                     # noqa: BLE001 - recorded, the bench goes on
                    row["status"] = 0
                    row["error"] = "%s %s" % (type(exc).__name__, str(exc)[:200])
                row["seconds"] = round(time.time() - started, 2)
                out.write(json.dumps(row) + "\n")
                out.flush()
                print("%-14s %-9s rep%d %s %5.1fs %s" % (model, name, rep, row.get("status"), row["seconds"],
                                                       row.get("served") or row.get("error", "")[:80]))
                time.sleep(args.pause)
    return 0


def grade_php(code, tests, php_cmd):
    import re
    body = re.sub(r"^\s*<\?php", "", code).replace("?>", "")
    script = "<?php\n" + body + "\n" + tests
    try:
        r = subprocess.run(shlex.split(php_cmd), input=script, capture_output=True, text=True, timeout=60)
        out = (r.stdout + r.stderr)[-300:]
        return r.returncode == 0 and "OK" in out, out.strip()[-160:]
    except subprocess.TimeoutExpired:
        return False, "timeout"


def grade(args):
    bench = bench_module()

    class _Args:
        php = "php"
    bench.ARGS = _Args()
    tasks = {t[0]: t for t in bench.CODE_TASKS}
    rows = [json.loads(line) for line in open(args.jsonl, encoding="utf-8") if line.strip()]
    graded = []
    for row in rows:
        task = tasks[row["task"]]
        if row.get("status") != 200 or not row.get("answer"):
            row["pass"], row["why"] = False, "no answer: %s" % str(row.get("error") or row.get("status"))[:120]
        elif task[1] == "php":
            code = bench.code_block(row["answer"], "php")
            row["pass"], row["why"] = grade_php(code, task[3], args.php_cmd)
        else:
            row["pass"], row["why"] = bench.grade(task, row["answer"])
        graded.append(row)
    with open(args.jsonl.replace(".jsonl", "") + ".graded.jsonl", "w", encoding="utf-8") as fh:
        for row in graded:
            fh.write(json.dumps(row) + "\n")
    by = {}
    for row in graded:
        key = (row["model"], row.get("size") or 0)
        by.setdefault(key, []).append(row)
    print("%-15s %5s %6s %6s %8s %8s  %s" % ("model", "size", "pass", "of", "p50 s", "max s", "served / failures"))
    for (model, size), items in sorted(by.items()):
        secs = sorted(r["seconds"] for r in items if r.get("status") == 200)
        served = sorted({str(r.get("served")) for r in items if r.get("served")})
        fails = sorted({"%s:%s" % (r["task"], r["why"][:50]) for r in items if not r["pass"]})
        print("%-15s %5s %6d %6d %8s %8s  %s%s" % (
            model, size or "-", sum(1 for r in items if r["pass"]), len(items),
            secs[len(secs) // 2] if secs else "-", secs[-1] if secs else "-",
            ",".join(served), (" | " + "; ".join(fails)) if fails else ""))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen")
    g.add_argument("--models", required=True)
    g.add_argument("--reps", type=int, default=2)
    g.add_argument("--tasks", default="")
    g.add_argument("--size", type=int, default=0)
    g.add_argument("--timeout", type=int, default=320)
    g.add_argument("--pause", type=float, default=2.0)
    g.add_argument("--out", required=True)
    g.add_argument("--tool", default="")
    r = sub.add_parser("grade")
    r.add_argument("jsonl")
    r.add_argument("--php-cmd", default="php")
    args = ap.parse_args()
    return gen(args) if args.cmd == "gen" else grade(args)


if __name__ == "__main__":
    sys.exit(main())
