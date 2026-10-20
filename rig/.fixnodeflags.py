"""Remove the variable my own patch orphaned.

Moving components onto a dynamic container deleted `NODE_FLAGS`, but the application build path still
referenced it — and `set -u` turns a stale reference into a refusal: `npm kontrl build` answered
"NODE_FLAGS: unbound variable" instead of building. Applications never needed those flags; the components
build their container in `tool_run`.
"""
import io
import sys

PATH = sys.argv[1]
text = io.open(PATH, encoding="utf-8").read()

pairs = [
    ("docker compose $COMPOSE_FILES run --rm $NODE_FLAGS \\",
     "docker compose $COMPOSE_FILES run --rm \\"),
    ('run docker compose $COMPOSE_FILES run --rm $NODE_FLAGS app npm run "${arg:-test}"',
     'run docker compose $COMPOSE_FILES run --rm app npm run "${arg:-test}"'),
]

for old, new in pairs:
    if old not in text:
        print("MISS:", old[:60])
        continue
    text = text.replace(old, new, 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("NODE_FLAGS references left:", text.count("NODE_FLAGS"))
