"""A component's stack is the shared one, so stop demanding a stack of its own.

Removing the per-component stacks made both components unknown again: the allow rule still asked for
`$STACKS/<name>`. It now asks for the right thing — an application needs its own stack, a component needs
`node-kit`. The rule stays "a stack with source is a development project"; only the stack differs.
"""
import io
import sys

PATH = sys.argv[1]
text = io.open(PATH, encoding="utf-8").read()

OLD = """  [ -d "$PROJECTS/$1" ] || [ -d "$PROJECTS/components/$1" ] || return 1
  [ -d "$STACKS/$1" ] || return 1
  return 0
}"""

NEW = """  if [ -d "$PROJECTS/$1" ]; then
    [ -d "$STACKS/$1" ] || return 1
  elif [ -d "$PROJECTS/components/$1" ]; then
    # The components share one toolchain; the package is chosen by working directory at call time.
    [ -d "$STACKS/node-kit" ] || return 1
  else
    return 1
  fi
  return 0
}"""

assert OLD in text, "the allow rule is not the one this patch knows"
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
print("patched: an application needs its own stack, a component needs node-kit")
