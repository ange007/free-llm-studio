"""Every host bind mount in an app stack's compose file must fail loudly when its source is missing.

Incident 2026-10-05: a project directory was renamed under the running stack. Docker's short bind
syntax (`/host/path:/app`) silently CREATES a missing source as an empty directory, so the restarting
containers came up on an empty `/app` ("Could not open input file: artisan") and the cloud sync root
changed under its client - ~37 h before anyone noticed. The long syntax with
`bind: {create_host_path: false}` makes `docker compose up` refuse instead (Compose 5.5.0 on VM 105
supports it). This reads the real files.
"""
import glob
import os

import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = sorted(glob.glob(os.path.join(ROOT, "devtools-stacks", "app-stacks", "*", "docker-compose.yml")))


def test_there_are_app_stacks_to_check():
    assert len(FILES) >= 2


@pytest.mark.parametrize("path", FILES, ids=lambda p: os.path.basename(os.path.dirname(p)))
def test_every_host_mount_is_a_long_bind_with_create_host_path_false(path):
    with open(path, encoding="utf-8") as handle:
        doc = yaml.safe_load(handle)
    named = set((doc.get("volumes") or {}).keys())
    checked = 0
    for service, spec in (doc.get("services") or {}).items():
        for mount in spec.get("volumes") or []:
            if isinstance(mount, str):
                source = mount.split(":")[0]
                assert source in named, (
                    "%s: service %s mounts `%s` in the short form - Docker would create a missing source "
                    "as an empty directory; use `type: bind` with `bind: {create_host_path: false}`"
                    % (os.path.basename(os.path.dirname(path)), service, mount))
                continue
            if mount.get("type") != "bind":
                continue
            checked += 1
            assert (mount.get("bind") or {}).get("create_host_path") is False, (
                "%s: service %s bind %r lacks create_host_path: false" % (path, service, mount.get("source")))
    assert checked, "no bind mounts found - the check would pass on a file it did not read"


def test_the_project_source_mounts_are_among_them():
    for path in FILES:
        with open(path, encoding="utf-8") as handle:
            doc = yaml.safe_load(handle)
        targets = [m for s in doc["services"].values() for m in (s.get("volumes") or [])
                   if isinstance(m, dict) and m.get("target") == "/app"]
        assert targets, "%s: no service mounts a project source at /app" % path
        assert all(m["bind"]["create_host_path"] is False for m in targets)
