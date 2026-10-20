"""A package under `libs/` is as runnable as one under `components/` — and the dead helper goes.

`pie-js` moved into `libs/` today and the runner could not see it: the container mounted only the components
directory. Both roots are mounted now, the working directory is whichever holds the package, and the
dependency volumes are scanned in both — a package in one root may depend on a neighbour in the other by
path, and then it imports that neighbour's source.

`node_flags()` is removed while I am here: it was the compose-era version of the same loop and nothing has
called it since the runner started building its own container.
"""
import io
import re
import sys

PATH = sys.argv[1]
text = io.open(PATH, encoding="utf-8").read()

OLD_SOURCE = """app_source() {
  if [ -d "$PROJECTS/$1" ]; then echo "$PROJECTS/$1"; else echo "$PROJECTS/components/$1"; fi
}"""
NEW_SOURCE = """app_source() {
  if [ -d "$PROJECTS/$1" ]; then
    echo "$PROJECTS/$1"
  elif [ -d "$PROJECTS/components/$1" ]; then
    echo "$PROJECTS/components/$1"
  else
    echo "$PROJECTS/libs/$1"
  fi
}

# Where a package lives, as the container sees it.
tool_workdir() {
  if [ -d "$PROJECTS/components/$1" ]; then echo "/components/$1"; else echo "/libs/$1"; fi
}"""
assert OLD_SOURCE in text, "app_source is not the one this patch knows"
text = text.replace(OLD_SOURCE, NEW_SOURCE, 1)

OLD_IS = """is_component() {
  [ ! -d "$PROJECTS/$1" ] && [ -d "$PROJECTS/components/$1" ]
}"""
NEW_IS = """is_component() {
  [ -d "$PROJECTS/$1" ] && return 1
  [ -d "$PROJECTS/components/$1" ] || [ -d "$PROJECTS/libs/$1" ]
}"""
assert OLD_IS in text, "is_component is not the one this patch knows"
text = text.replace(OLD_IS, NEW_IS, 1)

OLD_ALLOW = """  elif [ -d "$PROJECTS/components/$1" ]; then"""
NEW_ALLOW = """  elif [ -d "$PROJECTS/components/$1" ] || [ -d "$PROJECTS/libs/$1" ]; then"""
assert OLD_ALLOW in text, "the allow rule is not the one this patch knows"
text = text.replace(OLD_ALLOW, NEW_ALLOW, 1)

OLD_MOUNTS = """  mounts="-v $PROJECTS/components:/components"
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
    -e NODE_OPTIONS=--max-old-space-size=1024 -e CI=1 "$image" "$@\""""

NEW_MOUNTS = """  mounts="-v $PROJECTS/components:/components -v $PROJECTS/libs:/libs"
  for root in components libs; do
    for dir in "$PROJECTS"/$root/*/; do
      pkg="$(basename "$dir")"
      [ -f "$dir/package.json" ] || continue
      case "$pkg" in *[!a-zA-Z0-9._-]*) continue ;; esac
      if [ "$pkg" = "$target" ]; then
        docker volume create "nodedeps_$pkg" >/dev/null 2>&1
        mounts="$mounts -v nodedeps_$pkg:/$root/$pkg/node_modules"
      elif docker volume inspect "nodedeps_$pkg" >/dev/null 2>&1; then
        mounts="$mounts -v nodedeps_$pkg:/$root/$pkg/node_modules:ro"
      fi
    done
  done

  run docker run --rm $mounts -w "$(tool_workdir "$target")" \\
    -e NODE_OPTIONS=--max-old-space-size=1024 -e CI=1 "$image" "$@\""""

assert OLD_MOUNTS in text, "the mounts block is not the one this patch knows"
text = text.replace(OLD_MOUNTS, NEW_MOUNTS, 1)

# The compose-era helper nothing calls any more, with the comment block above it.
dead = re.search(r"\n# Every package under components/ gets its dependency volume attached.*?\nnode_flags\(\) \{.*?\n\}\n",
                 text, re.S)
if dead:
    text = text[:dead.start()] + "\n" + text[dead.end():]
    print("removed the dead node_flags helper")
else:
    print("node_flags: nothing to remove")

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("sk-run: libs/ packages are runnable too")
