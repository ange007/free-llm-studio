"""`do_POST` of the review-server is a preamble and one lookup (2026-11-21, the closing stage of the route-table refactor): at most 90 lines, no route
branch left in it (only the login path and the `/api/auth/` prefix are compared to a literal), and every path of the frozen inventory
(tests/tier2/test_panel_post_routes_2026_11_21.py) is a key of `rigcore.panel.routes.ROUTES`."""
import ast
import os
import sys

import conftest

REVIEW_SERVER = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "review-server")
INVENTORY_TEST = os.path.join(conftest.REPO_ROOT, "tests", "tier2", "test_panel_post_routes_2026_11_21.py")


def _do_post():
    with open(REVIEW_SERVER, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    return next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "do_POST")


def _frozen_inventory():
    with open(INVENTORY_TEST, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "FROZEN" for t in node.targets):
            return {literal.value for literal in ast.walk(node.value) if isinstance(literal, ast.Constant) and isinstance(literal.value, str)}
    raise AssertionError("no FROZEN inventory in " + INVENTORY_TEST)


def test_do_post_is_at_most_ninety_lines():
    function = _do_post()
    assert function.end_lineno - function.lineno + 1 <= 90


def test_do_post_compares_the_path_to_no_route_literal():
    literals = set()
    for node in ast.walk(_do_post()):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Attribute) and node.left.attr == "path":
            literals |= {c.value for sub in node.comparators for c in ast.walk(sub) if isinstance(c, ast.Constant) and isinstance(c.value, str)}
    assert literals <= {"/api/auth/login"}, sorted(literals)


def test_every_path_of_the_inventory_is_a_route(tmp_path):
    conftest.load_review_server(tmp_path)                 # imports the route modules, which register their paths
    routes = sys.modules["rigcore.panel.routes"]
    missing = sorted(_frozen_inventory() - {"/api/auth/login"} - set(routes.ROUTES))
    assert not missing, missing
