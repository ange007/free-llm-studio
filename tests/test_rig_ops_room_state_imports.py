"""Config state aliases must resolve against the current places module (offline, no rig imports)."""
import ast
from pathlib import Path

root = Path(__file__).resolve().parents[1]
common = root / "devtools-stacks/rig-core/rigcore/common"
places = ast.parse((common / "places.py").read_text(encoding="utf-8"))
defined = {node.id for node in ast.walk(places) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}
defined.update(node.name for node in ast.walk(places) if isinstance(node, (ast.FunctionDef, ast.ClassDef)))
config = ast.parse((common / "config.py").read_text(encoding="utf-8"))
used = {node.attr for node in ast.walk(config) if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "_places"}
missing = used - defined
assert not missing, "Config imports removed room-state symbols: " + ", ".join(sorted(missing))
print("config room-state aliases resolve")
