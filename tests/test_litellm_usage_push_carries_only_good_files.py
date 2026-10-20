"""rig-host-2026-10-07-the-usage-push-carries-a-file-that-is-not-there.

The reverse leg (109 -> 104) of litellm-usage-push carried a missing room-window.json as a 0-byte file.
Drives the real script through a fake `pct`; the target (104) must keep its last good copy when the
source is missing, empty or not JSON, and receive it when it is good.
"""
import os
import subprocess

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "litellm-usage-push")

PCT_STUB = r'''#!/bin/bash
R="$FAKE_PCT_ROOT"
case "$1" in
  pull) [ -f "$R/$2$3" ] || exit 1; cp "$R/$2$3" "$4" ;;
  push) mkdir -p "$(dirname "$R/$2$4")"; cp "$3" "$R/$2$4" ;;
  exec) ct="$2"; shift 3
        if [ "$1" = mv ]; then mv -f "$R/$ct$3" "$R/$ct$4"; exit $?; fi
        case "$*" in *model-usage-json*) mkdir -p "$R/$ct/etc/litellm"
          python3 -c "import json,time;print(json.dumps({'version':2,'written':int(time.time())}))" > "$R/$ct/etc/litellm/usage.json";; esac
        exit 0 ;;
esac
'''

GOOD = '{"written": 1}'
OLD = '{"old": true}'


def run(tmp_path, source):
    root = tmp_path / "ct"
    (root / "109/var/lib/review-server").mkdir(parents=True)
    (root / "104/etc/litellm").mkdir(parents=True)
    (root / "104/etc/litellm/room-window.json").write_text(OLD)
    if source is not None:
        (root / "109/var/lib/review-server/room-window.json").write_bytes(source)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    pct = bindir / "pct"
    pct.write_text(PCT_STUB, newline="\n")
    pct.chmod(0o755)
    env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}", FAKE_PCT_ROOT=str(root))
    out = subprocess.run(["bash", SCRIPT], env=env, capture_output=True, text=True, timeout=60).stdout
    return (root / "104/etc/litellm/room-window.json").read_text(), out


def test_missing_source_is_not_carried(tmp_path):
    kept, out = run(tmp_path, None)
    assert kept == OLD and "room-window.json not on 109" in out


def test_empty_source_is_not_carried(tmp_path):
    kept, out = run(tmp_path, b"")
    assert kept == OLD and "room-window.json on 109 is empty" in out


def test_non_json_source_is_not_carried(tmp_path):
    kept, out = run(tmp_path, b"not json{")
    assert kept == OLD and "not valid JSON" in out


def test_good_source_is_carried(tmp_path):
    kept, out = run(tmp_path, GOOD.encode())
    assert kept == GOOD and "room-window.json carried 109 -> 104" in out
