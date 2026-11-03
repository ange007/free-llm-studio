"""`rigcore.common.sharedmap` - the machine-readable shared-code map (`shared-map.json`, written by `shared-map-gen` beside the Markdown) and what
the gate asks of it. Pure: the text is read by the caller (the canvas shell), this module only parses and answers.

`{"nodes": {<project key>: {"kind": ..., "consumers": {<name>: {"kind", "direct", "chain", "evidence": [...]}}}}}`. A project key is its path under
the projects root (`libs/@foundation`, `components/pie-js`, `kontrl`). A project is a LIBRARY when its node has consumers; a consumer is CHECKABLE when
its kind is `application` (the map derives the kind from what is on disk: an `artisan`; a laravel skeleton with no `artisan` is a `template`) - a template or a node with no stack is listed on the
card, never run. Nothing here names a project.
"""
import json

APPLICATION = "application"
PHP_EVIDENCE = "composer.json"          # an edge that rests on composer is a PHP one (its suite is the app's `tests`), any other is a node one


def parse_map(text):
    """The map in `text` as a dict with a `nodes` dict, or None when it is not one (an empty, cut or foreign file is unknown, never "no consumers")."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("nodes"), dict) else None


def consumers_of(data, project):
    """`{name: edge}` of every project that consumes `project`, directly or through a chain; {} when the map names no consumer or does not know it."""
    node = ((data or {}).get("nodes") or {}).get(project)
    consumers = node.get("consumers") if isinstance(node, dict) else None
    return {str(name): dict(edge) for name, edge in (consumers or {}).items() if isinstance(edge, dict)}


def known(data, project):
    """True when the map has a node for `project`: a project the map does not know has no answer, which is not the answer "no consumers"."""
    return isinstance((((data or {}).get("nodes") or {}).get(project)), dict)


def has_consumers(data, project):
    return bool(consumers_of(data, project))


def checkable(data, project):
    """`{name: edge}` of the consumers of `project` the rig can run (applications)."""
    return {name: edge for name, edge in consumers_of(data, project).items() if edge.get("kind") == APPLICATION}


def listed_only(data, project):
    """Names of the consumers of `project` that are not applications: said on the card, never run."""
    return sorted(name for name, edge in consumers_of(data, project).items() if edge.get("kind") != APPLICATION)


def edge_is_php(edge):
    """True when the edge rests on composer (a path repository, a require): the library is PHP for this consumer."""
    return any(PHP_EVIDENCE in str(item) for item in (edge or {}).get("evidence") or [])


__all__ = ["APPLICATION", "checkable", "consumers_of", "edge_is_php", "has_consumers", "known", "listed_only", "parse_map"]
