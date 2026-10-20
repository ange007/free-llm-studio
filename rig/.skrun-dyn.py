"""Replace the per-toolchain compose file with a dynamic container, chosen by the project.

Where this came from: a stack per component was a file to forget, and one shared compose file still pins one
image for everything. What a project actually needs is its own toolchain — node 20 here, node 22 there, a
plain php-cli for a package with no application stack — and that is a property of the project, not of the
rig.

So: the image comes from an allowlist keyed by a short name, the short name comes from the project (a
`.rig/toolchain` file, or by detection: package.json -> node22, composer.json -> php83), and the container is
created for the call and removed at its end (`docker run --rm`).

Warm, reusable containers were measured and deliberately not used: an idle one costs 392 KiB, so memory was
never the argument, but a suite takes 45-70 s while a container starts in one or two — a reaper, a lifetime
and mounts that must exist before the container does are complexity bought for 2-4%.

The security shape does not change. The caller still names a project and a script; the image comes from the
allowlist, the command from the whitelist, and nothing in the call reaches a shell.
"""
import io
import sys

PATH = sys.argv[1]
text = io.open(PATH, encoding="utf-8").read()

OLD = """is_component() {
  [ ! -d "$PROJECTS/$1" ] && [ -d "$PROJECTS/components/$1" ]
}"""

NEW = """is_component() {
  [ ! -d "$PROJECTS/$1" ] && [ -d "$PROJECTS/components/$1" ]
}

# The toolchains a project may ask for, by short name. Adding a version is one line here; asking for
# anything not on this list is refused, because the image is the one thing a caller could otherwise use to
# run arbitrary code as root on this host.
tool_image() {
  case "$1" in
    node20) echo "node:20-slim" ;;
    node22) echo "node:22-slim" ;;
    node24) echo "node:24-slim" ;;
    php82)  echo "php:8.2-cli" ;;
    php83)  echo "php:8.3-cli" ;;
    *) echo "" ;;
  esac
}

# What the project says it needs, or what its files imply. A one-line `.rig/toolchain` keeps the choice in
# the repository, where the code that needs it lives.
tool_of() {
  src="$1"
  if [ -r "$src/.rig/toolchain" ]; then
    read -r name < "$src/.rig/toolchain"
    case "$name" in *[!a-z0-9]*|"") deny "bad toolchain name in $src/.rig/toolchain" ;; esac
    echo "$name"
    return
  fi
  [ -f "$src/package.json" ] && { echo node22; return; }
  [ -f "$src/composer.json" ] && { echo php83; return; }
  echo ""
}

# One container for one call. The whole components directory is mounted because a package may depend on its
# neighbour by path (`file:../<neighbour>`) and then imports the neighbour's source; `node_modules` lives in
# a named volume per package, never in the source tree, which is synced to MEGA.
tool_run() {
  target="$1"; shift
  src="$(app_source "$target")"
  name="$(tool_of "$src")"
  [ -n "$name" ] || deny "'$target' declares no toolchain and has neither package.json nor composer.json"
  image="$(tool_image "$name")"
  [ -n "$image" ] || deny "toolchain '$name' is not on the allowlist"

  mounts="-v $PROJECTS/components:/components"
  for dir in "$PROJECTS"/components/*/; do
    pkg="$(basename "$dir")"
    [ -f "$dir/package.json" ] || continue
    case "$pkg" in *[!a-zA-Z0-9._-]*) continue ;; esac
    if [ "$pkg" = "$target" ]; then
      docker volume create "nodedeps_$pkg" >/dev/null 2>&1
      mounts="$mounts -v nodedeps_$pkg:/components/$pkg/node_modules"
    elif docker volume inspect "nodedeps_$pkg" >/dev/null 2>&1; then
      mounts="$mounts -v nodedeps_$pkg:/components/$pkg/node_modules:ro"
    fi
  done

  run docker run --rm $mounts -w "/components/$target" \\
    -e NODE_OPTIONS=--max-old-space-size=1024 -e CI=1 "$image" "$@"
}"""

assert OLD in text, "is_component is not the one this patch knows"
text = text.replace(OLD, NEW, 1)

# A component no longer needs any stack at all.
OLD_ALLOW = """  elif [ -d "$PROJECTS/components/$1" ]; then
    # The components share one toolchain; the package is chosen by working directory at call time.
    [ -d "$STACKS/node-kit" ] || return 1"""
NEW_ALLOW = """  elif [ -d "$PROJECTS/components/$1" ]; then
    # A component needs no stack: its container is created for the call from the toolchain it declares.
    :"""
assert OLD_ALLOW in text, "the allow rule is not the one this patch knows"
text = text.replace(OLD_ALLOW, NEW_ALLOW, 1)

OLD_DIR = """dir="$STACKS/$app"
NODE_FLAGS=""
if is_component "$app"; then
  # One toolchain for all of them; the package is chosen by working directory below.
  dir="$STACKS/node-kit"
  NODE_FLAGS="$(node_flags "$app")"
fi
[ -f "$dir/docker-compose.yml" ] || deny "no compose file for '$app'\""""
NEW_DIR = """dir="$STACKS/$app"
# A component has no stack of its own: `tool_run` builds its container from the declared toolchain.
if ! is_component "$app"; then
  [ -f "$dir/docker-compose.yml" ] || deny "no compose file for '$app'"
fi"""
assert OLD_DIR in text, "the stack lookup is not the one this patch knows"
text = text.replace(OLD_DIR, NEW_DIR, 1)

# The verbs: a component goes through tool_run, an application keeps its compose path unchanged.
OLD_INSTALL = """    src="$(app_source "$app")"
    [ -f "$src/package.json" ] || deny "'$app' has no package.json — nothing to install"
    heavy_guard -x
    if [ -f "$src/package-lock.json" ]; then
      run docker compose $COMPOSE_FILES run --rm $NODE_FLAGS app npm ci --no-audit --fund=false
    else
      run docker compose $COMPOSE_FILES run --rm $NODE_FLAGS app npm install --no-audit --fund=false
    fi"""
NEW_INSTALL = """    src="$(app_source "$app")"
    [ -f "$src/package.json" ] || deny "'$app' has no package.json — nothing to install"
    heavy_guard -x
    if [ -f "$src/package-lock.json" ]; then
      tool_run "$app" npm ci --no-audit --fund=false
    else
      tool_run "$app" npm install --no-audit --fund=false
    fi"""
assert OLD_INSTALL in text, "the install verb is not the one this patch knows"
text = text.replace(OLD_INSTALL, NEW_INSTALL, 1)

OLD_NPM = """    if [ "${arg:-test}" = "build" ]; then"""
NEW_NPM = """    if is_component "$app"; then
      # A component's build is as heavy as an application's: same queue, same ceiling.
      [ "${arg:-test}" = "build" ] && heavy_guard -x
      tool_run "$app" npm run "${arg:-test}"
    elif [ "${arg:-test}" = "build" ]; then"""
assert OLD_NPM in text, "the npm verb is not the one this patch knows"
text = text.replace(OLD_NPM, NEW_NPM, 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("patched: the container is built for the call from the toolchain the project declares")
