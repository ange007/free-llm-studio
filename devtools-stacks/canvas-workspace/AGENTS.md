# The projects root

Everything the agents work on lives here, one directory per project. A conversation bound to this root
instead of a single project gets **no project's rules** — each project's `CLAUDE.md`, `AGENTS.md` and
skills live one level down and load only when the working directory is that project. So the moment you
know which project a change belongs to, read its rules before editing anything.

| path | what it is | read before touching it |
|---|---|---|
| `kontrl/` | Laravel 12 + Vue 2.7 SaaS (field-workforce verification) | `kontrl/CLAUDE.md`, skills `kontrl-decisions`, `kontrl-practices` |
| `vicus/` | Laravel 12 + Vue 2.7 SaaS (collaborative task briefs) | `vicus/CLAUDE.md`, skills `vicus-decisions`, `vicus-practices` |
| `libs/php-foundation` | shared PHP package used by both apps | the consumer's rules, not just this package |
| `libs/@foundation` | shared front-end tree (theme-scss, app-kernel, app-widgets, …) | as above |
| `components/*` | shared Vue packages (EFI, block-builder, image-crop) and older standalone bits | as above |
| `free-llm/` | notes on the LLM/agent stack itself (`setup.md`, `log.md`, `shared-map.md`) | — |

Anything else at this level that is not a project (`README-mega-sync.md`, an old stray file) is not worth
reading, and nothing new goes here: the root holds project directories only.

**Never guess who uses shared code.** `free-llm/shared-map.md` is generated from the projects and lists
every consumer of every shared package, including transitive chains. Read it first; grepping for imports
finds less and costs more. The `cross-project-work` skill has the rest: when one conversation is right,
when to split, and what to verify in each consumer afterwards. A change to shared code is done when
**every** consumer the map names still builds and passes — not when the package's own tests are green.

## A new project

Create the directory here and it is immediately visible to every agent (this whole tree is mounted, not
a list of named directories). To serve it on a real domain, use the ServerKit MCP:

```
create_app(name="my-thing", kind="php")     # or kind="static" for nginx
→ http://my-thing.now                        # DNS and routing are handled for you
run_php(app="my-thing", script="check.php")  # CLI checks inside that container
remove_app(name="my-thing")                  # stops and deletes the stack, keeps the directory
```

`kind="php"` runs PHP 8.3's built-in server over the directory, so `index.php` answers at `/` and a
built front-end in `dist/` answers at `/dist/`. These are dev servers: no restart policy, being stopped
is normal.

This tree is two-way synced between machines, so anything created here propagates. **Never write a file
in the projects root, or in a project's root, unless the task names it.** Plans and notes go in the
project's `docs/plans/`; scratch goes in `mktemp -d` and is removed when you finish (also when it fails).
A hook refuses new files directly in the projects root. Nothing enters git without the user asking — a hook refuses git writes, and
that refusal is the rule working, not a bug to route around.
