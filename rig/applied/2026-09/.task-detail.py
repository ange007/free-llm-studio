# -*- coding: utf-8 -*-
"""A task identifier on the dashboard is a slug; clicking it should say what the task is.

`kontrl-tariff-34-benefits-not-editable` tells you the project and nothing about the work. The file already
carries everything worth showing - `severity`, `evidence` (the measurement that opened it), `acceptance` (the
run that closes it), the headings of the body, and any checkboxes - so the endpoint reads the file and the
page shows it in a panel over the table.

Read-only, one file, no cache: it is opened by a click, not by a poll.
"""
import ast
import io

SERVER = "/usr/local/bin/review-server"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(SERVER, encoding="utf-8").read())

BLOCK = lf('''
def task_detail(project, task):
    """What a task is about, read from its file: front matter, headings, boxes, and the opening paragraphs."""
    root = os.path.join(PROJECTS_ROOT, project, "docs", "TASKS")
    path = os.path.join(root, task + ".md")
    closed = False
    if not os.path.isfile(path):
        path = os.path.join(root, "done", task + ".md")
        closed = os.path.isfile(path)
        if not closed:
            return {"error": "no such task file"}, 404
    try:
        raw = io.open(path, encoding="utf-8", errors="replace").read(120000)
    except OSError as error:
        return {"error": str(error)[:120]}, 500

    out = {"id": task, "project": project, "closed": closed, "todo": [], "headings": [],
           "evidence": [], "severity": "", "acceptance": "", "title": "", "body": "",
           "age_days": round((time.time() - os.path.getmtime(path)) / 86400.0, 1)}

    body = raw
    if raw.startswith("---"):
        end = raw.find("\\n---", 3)
        if end > 0:
            head, body = raw[3:end], raw[end + 4:]
            try:
                meta = yaml.safe_load(head) or {}
            except Exception:                                      # noqa: BLE001 - a task file is hand-written
                meta = {}
            out["severity"] = str(meta.get("severity") or "")
            out["acceptance"] = str(meta.get("acceptance") or "")
            evidence = meta.get("evidence")
            out["evidence"] = [str(item) for item in evidence] if isinstance(evidence, list) else (
                [str(evidence)] if evidence else [])

    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            name = stripped.lstrip("#").strip()
            if not out["title"]:
                out["title"] = name
            else:
                out["headings"].append(name)
        elif stripped.startswith("- [ ]") or stripped.startswith("- [x]") or stripped.startswith("- [X]"):
            out["todo"].append({"done": not stripped.startswith("- [ ]"), "text": stripped[5:].strip()[:160]})
    # The first prose after the title: enough to know what this is, not the whole file.
    prose = [line for line in body.splitlines() if line.strip() and not line.strip().startswith("#")]
    out["body"] = "\\n".join(prose[:12])[:1400]
    return out, 200

''')
if "def task_detail(" not in text:
    anchor = lf("\ndef note_action(")
    assert anchor in text, "the anchor moved"
    text = text.replace(anchor, BLOCK + anchor, 1)
    print("  task_detail() added")

OLD = lf('''        if parts.path == "/api/dash/tasks":''')
NEW = lf('''        if parts.path == "/api/dash/task":
            query = urllib.parse.parse_qs(parts.query or "")
            body, status = task_detail(str((query.get("project") or [""])[0]),
                                       str((query.get("task") or [""])[0]))
            return self._json(body, status)

        if parts.path == "/api/dash/tasks":''')
if False:
    assert OLD in text, "the tasks GET route moved"
    text = text.replace(OLD, NEW, 1)
    print("  GET /api/dash/task added")

ast.parse(text)
io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)
print("  review-server parses")
