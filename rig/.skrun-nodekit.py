"""Replace the stack-per-component with one node stack chosen by directory.

The previous shape needed a compose file per package, which is a file to forget: a new component would have
no way to be tested until somebody noticed. This keeps one stack (`node-kit`) and passes the working
directory and the dependency volumes at call time.

What the volumes are for: `node_modules` cannot be shared between packages and must not sit in the source
tree (it is synced to MEGA), so each package gets `nodedeps_<package>`. Siblings are attached read-only,
because a package that depends on its neighbour by path imports the neighbour's source, which in turn
imports the neighbour's own dependencies — that was the last failing test file in the builder.
"""
import io
import sys

PATH = sys.argv[1]
text = io.open(PATH, encoding="utf-8").read()

# 1. A component is a project, and its stack is the shared one.
OLD_SOURCE = """app_source() {
  if [ -d "$PROJECTS/$1" ]; then echo "$PROJECTS/$1"; else echo "$PROJECTS/components/$1"; fi
}"""

NEW_SOURCE = """app_source() {
  if [ -d "$PROJECTS/$1" ]; then echo "$PROJECTS/$1"; else echo "$PROJECTS/components/$1"; fi
}

is_component() {
  [ ! -d "$PROJECTS/$1" ] && [ -d "$PROJECTS/components/$1" ]
}

# Every package under components/ gets its dependency volume attached: the target writable, the rest
# read-only. A package that depends on a neighbour by path (`file:../<neighbour>`) imports the neighbour's
# source, and that source needs the neighbour's own dependencies to resolve.
node_flags() {
  target="$1"
  flags="-w /components/$target"
  for dir in "$PROJECTS"/components/*/; do
    name="$(basename "$dir")"
    [ -f "$dir/package.json" ] || continue
    case "$name" in *[!a-zA-Z0-9._-]*) continue ;; esac
    docker volume create "nodedeps_$name" >/dev/null 2>&1
    if [ "$name" = "$target" ]; then
      flags="$flags -v nodedeps_$name:/components/$name/node_modules"
    else
      flags="$flags -v nodedeps_$name:/components/$name/node_modules:ro"
    fi
  done
  echo "$flags"
}"""

assert OLD_SOURCE in text, "app_source is not the one this patch knows"
text = text.replace(OLD_SOURCE, NEW_SOURCE, 1)

# 2. A component's stack is node-kit, not one of its own.
OLD_STACK = """dir="$STACKS/$app"
[ -f "$dir/docker-compose.yml" ] || deny "no compose file for '$app'\""""

NEW_STACK = """dir="$STACKS/$app"
NODE_FLAGS=""
if is_component "$app"; then
  # One toolchain for all of them; the package is chosen by working directory below.
  dir="$STACKS/node-kit"
  NODE_FLAGS="$(node_flags "$app")"
fi
[ -f "$dir/docker-compose.yml" ] || deny "no compose file for '$app'\""""

assert OLD_STACK in text, "the stack lookup is not the one this patch knows"
text = text.replace(OLD_STACK, NEW_STACK, 1)

# 3. COMPOSE_FILES must follow the same choice.
OLD_FILES = """COMPOSE_FILES="-f $STACKS/$app/docker-compose.yml\""""
NEW_FILES = """COMPOSE_FILES="-f $dir/docker-compose.yml\""""
assert OLD_FILES in text, "the compose file line is not the one this patch knows"
text = text.replace(OLD_FILES, NEW_FILES, 1)

# 4. The npm and install verbs pass the flags.
OLD_INSTALL = """    if [ -f "$src/package-lock.json" ]; then
      run docker compose $COMPOSE_FILES run --rm app npm ci --no-audit --fund=false
    else
      run docker compose $COMPOSE_FILES run --rm app npm install --no-audit --fund=false
    fi"""
NEW_INSTALL = """    if [ -f "$src/package-lock.json" ]; then
      run docker compose $COMPOSE_FILES run --rm $NODE_FLAGS app npm ci --no-audit --fund=false
    else
      run docker compose $COMPOSE_FILES run --rm $NODE_FLAGS app npm install --no-audit --fund=false
    fi"""
assert OLD_INSTALL in text, "the install verb is not the one this patch knows"
text = text.replace(OLD_INSTALL, NEW_INSTALL, 1)

OLD_NPM_BUILD = """      run nice -n 19 ionice -c3 docker compose $COMPOSE_FILES run --rm \\
        -e NODE_OPTIONS=--max-old-space-size=1024 app npm run build"""
NEW_NPM_BUILD = """      run nice -n 19 ionice -c3 docker compose $COMPOSE_FILES run --rm $NODE_FLAGS \\
        -e NODE_OPTIONS=--max-old-space-size=1024 app npm run build"""
assert OLD_NPM_BUILD in text, "the npm build call is not the one this patch knows"
text = text.replace(OLD_NPM_BUILD, NEW_NPM_BUILD, 1)

OLD_NPM_RUN = """      run docker compose $COMPOSE_FILES run --rm app npm run "${arg:-test}\""""
NEW_NPM_RUN = """      run docker compose $COMPOSE_FILES run --rm $NODE_FLAGS app npm run "${arg:-test}\""""
assert OLD_NPM_RUN in text, "the npm run call is not the one this patch knows"
text = text.replace(OLD_NPM_RUN, NEW_NPM_RUN, 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("patched: one node stack, the package chosen by working directory")
