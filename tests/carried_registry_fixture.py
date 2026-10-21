"""The registry the way the gateway carries it to the panel (`provider_map.publish`): merged, and stating its `_hash`. The panel reads no other
shape (rigcore.panel.carried_registry), so a test that points `review-server.REGISTRY_FILE` at a registry writes it with `write`. The digest is written out here (the
recipe of `registry_hash`, held equal by test_carried_registry) so that this module imports no rigcore: a test module that imports it must still collect in a worker
whose rigcore is the host's older one."""
import hashlib
import json
import os


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHIPPED = os.path.join(REPO_ROOT, "core", "litellm", "providers-registry.json")


def write(path, data=None):
    """Write `data` (default: the repo's own registry) with its hash to `path`; the path as a string."""
    if data is None:
        with open(SHIPPED, encoding="utf-8") as handle:
            data = json.load(handle)
    with open(str(path), "w", encoding="utf-8") as handle:
        body = {k: v for k, v in data.items() if k not in ("_hash", "_written")}
        json.dump(dict(data, _hash=hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()), handle)
    return str(path)
