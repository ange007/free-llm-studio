"""The registry the way the gateway carries it to the panel (`provider_map.publish`): merged, and stating its `_hash`. The panel reads no other
shape (rigcore.panel.carried_registry), so a test that points `review-server.REGISTRY_FILE` at a registry writes it with `write`."""
import json
import os

import rigcore.panel.carried_registry as carried

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHIPPED = os.path.join(REPO_ROOT, "core", "litellm", "providers-registry.json")


def write(path, data=None):
    """Write `data` (default: the repo's own registry) with its hash to `path`; the path as a string."""
    if data is None:
        with open(SHIPPED, encoding="utf-8") as handle:
            data = json.load(handle)
    with open(str(path), "w", encoding="utf-8") as handle:
        json.dump(dict(data, _hash=carried.registry_digest(data)), handle)
    return str(path)
