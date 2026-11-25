"""What the compiler-shaped parsers share: a diagnostic line `path:line[:col]: message` read into `{id, file, line, message}`, and the
excerpt of the lines that matter. Pure, stdlib only."""
import re

# (py: ruff and mypy; gd: Godot's script check; c/cpp/ino: the compilers PlatformIO runs)
# `lib/x.dart:12:3: Error: Undefined name 'y'.`, `./cmd/main.go:4:2: undefined: z`, `/work/lib/a.dart:1:8: Error: ...`
DIAG = re.compile(r"^\s*(?:vet: )?(?P<file>[^\s:]+\.(?:dart|go|ts|tsx|js|mjs|vue|py|gd|c|cc|cpp|h|hpp|ino)):(?P<line>\d+)(?::(?P<col>\d+))?:\s*(?P<msg>.+)$")
PROJECT_DIRS = ("lib", "test", "bin", "cmd", "internal", "pkg", "web", "src", "frontend")


def relative(path):
    """A container path cut back to the project's own (`/src/kontrl-mobile/lib/x.dart` -> `lib/x.dart`, `./cmd/a.go` -> `cmd/a.go`)."""
    parts = [p for p in str(path or "").replace("\\", "/").split("/") if p and p != "."]
    for i, part in enumerate(parts):
        if part in PROJECT_DIRS and i < len(parts) - 1:
            return "/".join(parts[i:])
    return "/".join(parts)


def in_tree(path):
    """A path a suite printed from inside its container (`/src/<project>/tests/x.py`, the executor's mount) as the project's own
    (`tests/x.py`); any other path as `relative` reads it."""
    return relative(re.sub(r"^/src/[^/]+/", "", str(path or "")))


def diagnostics(text, pattern=DIAG):
    """[{id, file, line, message}] of every diagnostic line of `text`, once each, in order."""
    out, seen = [], set()
    for raw in str(text or "").splitlines():
        found = pattern.match(raw)
        if not found:
            continue
        file, line = relative(found.group("file")), int(found.group("line"))
        message = " ".join(found.group("msg").split())[:200]
        key = "%s:%d %s" % (file, line, message)
        if key not in seen:
            seen.add(key)
            out.append({"id": key, "file": file, "line": line, "message": message})
    return out


def pick(text, keep, limit=12):
    """The lines of `text` that `keep` matches, at most `limit`, each cut at 200 characters and listed once; the last 800 characters
    when none matches."""
    picked = []
    for raw in str(text or "").splitlines():
        line = raw.strip()[:200]
        if line and keep.search(raw) and line not in picked:
            picked.append(line)
            if len(picked) >= limit:
                break
    return "\n".join(picked) or str(text or "")[-800:]
