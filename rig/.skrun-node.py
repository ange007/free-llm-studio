"""Teach `sk-run` about the shared components and about installing their dependencies.

Three changes, each small on purpose — this script is a forced command, and every line of it is reachable by
a key that must never do more than it says:

1. a project is source under $PROJECTS **or under $PROJECTS/components**. The rule was already "a stack with
   source is a development project"; the components simply live one directory deeper;
2. `install` — a new verb, only for a stack whose source has a package.json: `npm ci` when there is a lock
   file, `npm install` when there is not. It is heavy, so it queues behind the same guard as builds;
3. the npm whitelist gains the scripts the components actually declare (`build:lib`, `build:types`,
   `test:vue2`), because a suite that cannot be named cannot be run.
"""
import io
import sys

PATH = sys.argv[1]
text = io.open(PATH, encoding="utf-8").read()

OLD_PROJECT = """  [ -d "$PROJECTS/$1" ] || return 1
  [ -d "$STACKS/$1" ] || return 1
  return 0
}"""

NEW_PROJECT = """  # Applications sit directly under $PROJECTS; the shared components sit in components/. Both are source
  # in this workspace, and both are things whose tests have to be runnable here.
  [ -d "$PROJECTS/$1" ] || [ -d "$PROJECTS/components/$1" ] || return 1
  [ -d "$STACKS/$1" ] || return 1
  return 0
}

app_source() {
  if [ -d "$PROJECTS/$1" ]; then echo "$PROJECTS/$1"; else echo "$PROJECTS/components/$1"; fi
}"""

assert OLD_PROJECT in text, "the project rule is not the one this patch knows"
text = text.replace(OLD_PROJECT, NEW_PROJECT, 1)

OLD_SCRIPTS = """      test|build|lint|type-check|type-check:checkjs|vue3:readiness) : ;;"""
NEW_SCRIPTS = """      test|build|lint|type-check|type-check:checkjs|vue3:readiness) : ;;
      # The components declare these; a suite that cannot be named cannot be run.
      build:lib|build:types|test:vue2|test:coverage) : ;;"""
assert OLD_SCRIPTS in text, "the npm whitelist is not the one this patch knows"
text = text.replace(OLD_SCRIPTS, NEW_SCRIPTS, 1)

OLD_VERB = """  e2e)"""
NEW_VERB = """  install)
    # Dependencies for a node stack. `npm ci` when a lock file exists, because a run has to measure the
    # versions the repository names rather than whatever resolved today; `npm install` only when there is
    # no lock. It writes into the container's own volume, never into the synced tree.
    src="$(app_source "$app")"
    [ -f "$src/package.json" ] || deny "'$app' has no package.json — nothing to install"
    heavy_guard -x
    if [ -f "$src/package-lock.json" ]; then
      run docker compose $COMPOSE_FILES run --rm app npm ci --no-audit --fund=false
    else
      run docker compose $COMPOSE_FILES run --rm app npm install --no-audit --fund=false
    fi
    ;;
  e2e)"""
assert OLD_VERB in text, "the e2e verb is not where expected"
text = text.replace(OLD_VERB, NEW_VERB, 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("patched: components are projects, `install` exists, the npm whitelist covers their scripts")
