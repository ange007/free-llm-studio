"""Authenticated upload API commits a validated batch and refuses invalid bytes without writes."""
import base64
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import urllib.error
import urllib.request

import pytest


NAME = "agent-api-upload-fixture"


def git(tree, *args):
    got = subprocess.run(["git", "-C", str(tree), *args], capture_output=True)
    assert got.returncode == 0, got.stderr
    return got.stdout


def setup_project(rs):
    tree = Path(rs.PROJECTS_ROOT) / NAME
    tree.mkdir(parents=True)
    git(tree, "init", "-q", "-b", "main")
    git(tree, "config", "user.name", "Fixture")
    git(tree, "config", "user.email", "fixture@example.invalid")
    (tree / "README.md").write_text("baseline\n")
    git(tree, "add", ".")
    git(tree, "commit", "-qm", "baseline")
    work = importlib.import_module("rigcore.common.agentwork")
    panelwork = importlib.import_module("rigcore.panel.agentwork")
    work.register(panelwork.store(), NAME, str(tree))
    return tree


def post(base, token, body):
    request = urllib.request.Request(base + "/api/dash/agent-work", method="POST", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "X-Panel-Token": token})
    try:
        response = urllib.request.urlopen(request, timeout=30)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


@pytest.mark.parametrize("valid", [True, False])
def test_upload_api_validates_before_committing_files(review_server_live, valid):
    base, token, rs, _tmp = review_server_live
    tree = setup_project(rs)
    before = git(tree, "rev-parse", "HEAD")
    payload = b"API input\x00\xff\n"
    digest = hashlib.sha256(payload).hexdigest()
    status, body = post(base, token, dict(action="upload", project=NAME, files=[
        dict(path="inputs/source.bin", data=base64.b64encode(payload).decode(), sha256=digest if valid else "0" * 64)]))
    if valid:
        assert status == 200 and body["ok"] is True, body
        assert body["files"] == [dict(path="inputs/source.bin", size=len(payload), sha256=digest)]
        assert git(tree, "show", "HEAD:inputs/source.bin") == payload
        assert git(tree, "rev-parse", "HEAD") != before
    else:
        assert status == 409 and body["ok"] is False and "checksum" in body["error"]
        assert not (tree / "inputs").exists() and git(tree, "rev-parse", "HEAD") == before
    assert git(tree, "status", "--porcelain") == b""
