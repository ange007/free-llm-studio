"""Create only the volume a run needs, and attach the neighbours' only if they exist.

The first shape created a dependency volume for every package under components/ on every call — eight
volumes, six of them empty, for a run that touches one package. Empty volumes cost nothing on disk, but they
are litter in `docker volume ls`, and litter is what makes a real leak invisible later.
"""
import io
import sys

PATH = sys.argv[1]
text = io.open(PATH, encoding="utf-8").read()

OLD = """    docker volume create "nodedeps_$name" >/dev/null 2>&1
    if [ "$name" = "$target" ]; then
      flags="$flags -v nodedeps_$name:/components/$name/node_modules"
    else
      flags="$flags -v nodedeps_$name:/components/$name/node_modules:ro"
    fi"""

NEW = """    if [ "$name" = "$target" ]; then
      # The one being run: its volume is created on demand and is the only writable mount.
      docker volume create "nodedeps_$name" >/dev/null 2>&1
      flags="$flags -v nodedeps_$name:/components/$name/node_modules"
    elif docker volume inspect "nodedeps_$name" >/dev/null 2>&1; then
      # A neighbour that has been installed: read-only, so a sibling imported by source can resolve its
      # own dependencies. A neighbour nobody installed is simply absent - and the error will say so.
      flags="$flags -v nodedeps_$name:/components/$name/node_modules:ro"
    fi"""

assert OLD in text, "the volume block is not the one this patch knows"
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
print("patched: only the target's volume is created")
