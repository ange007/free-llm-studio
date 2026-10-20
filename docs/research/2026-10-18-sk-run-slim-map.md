# sk-run: map and first slimming slice (2026-10-18)

Goal (owner): small, maintainable files. `devtools-stacks/app-host-scripts/sk-run` was 137,158 bytes (2,409 lines).

## What it is

Bash, run on VM 105 as `/usr/local/bin/sk-run`. It is the forced command of the ServerKit ssh key: the call arrives in
`SSH_ORIGINAL_COMMAND="<verb> <app> [arg] [arg2] [--in=<tree id>] [--for=<N>m]"`; two systemd services
(`sk-serve-expire`, `sk-follow-demos`) run it the same way. Output contract that rigcore and serverkit-mcp parse: refusals are
`DENIED: <why>` on stderr with exit 2; a run ends with `---EXIT:N---`; `new-app`/`preview` print `URL:`, `PREVIEW:`,
`EXPIRES:`; `apps` prints `app=... kind=... source=... managed=... expires=... demo=...`.

Everything in it shares one set of globals (`$verb $app $arg $WT_DIR $dir $COMPOSE_FILES ...`), so it can only be cut along
function and verb boundaries, never into independently runnable programs.

## Layout before (old line numbers, bytes)

| part | lines | bytes |
|---|---|---|
| header, config, predicates (`is_application`, `is_project_app`, `name_ok`, `room_leaves`) | 1-122 | 6.3K |
| toolchain, mounts, lock/vendor helpers (`tool_mounts`, `tree_lacks_deps`, `lib_*`, `vendor_*`) | 123-590 | 25.7K |
| preview trees, `remove_stack`, demo following | 597-840 | 13.8K |
| forced-command parse, metacharacter refusal, `--in`, `preview` gate, `--for` | 842-970 | 7.2K |
| `new-app` | 971-1224 | 13.8K |
| host verbs: expire, rebuild-demo, room-projects, follow-demos, apps, mem, mem-free | 1228-1398 | 8.3K |
| gate: name check, allowed, component verb whitelist, worktree key resolution | 1401-1521 | 7.8K |
| dependency guards, `run()` | 1522-1573 | 3.0K |
| e2e lease + `component_e2e` (+ python `pw_select`) | 1575-1821 | 14.1K |
| `install_php`, `refresh_canonical_deps` | 1823-1954 | 9.5K |
| verbs: tree-rm 1.6K, validate/lint/fix 2.3K, npm 3.6K, install 6.0K, unit 0.9K, e2e 4.0K | 1957-2278 | 18.4K |
| 15 small verbs: tests, phpunit, migrate*, seed, up, restart, status, init-demo, php-version, remove-app, php-cli, refresh-deps, logs | rest | 8.1K |

## Who calls which verb

- serverkit-mcp `server.py` (`_remote(...)`): tests phpunit new-app preview init-demo remove-app php-cli logs migrate-status
  npm unit e2e tree-rm install php-version status seed migrate migrate-test rollback-test up follow-demos restart validate
  lint fix mem mem-free room-projects, and `refresh-deps` through the bridge's `/refresh-deps` POST.
- systemd timers: `expire` (every minute), `follow-demos`.
- operator by hand only (documented in docs/demo-compose.md and task files): `apps`, `rebuild-demo`.
- no caller anywhere, no document, not in the "unknown verb" list: `routes` (`artisan route:list --json`). Removed.

## Dead code

Measured, not guessed: every function is called (usage count >= 2), every assigned variable is read, no unreachable arm. The
file was long, not dead. The only dead item was the `routes` verb (3 lines). Stale comment "heavy_guard is defined above the
early verbs" went with the move.

## Slice 1 (this change): code moves, the gate stays

`sk-run` keeps the header and config, the name/app predicates, `deny`/`log`, the forced-command parse and metacharacter
refusal, `--in`/`--for`/`preview` argument and worktree-id checks, the gate (allowed app, component verb whitelist, worktree key
resolution, retired-room refusals), `run()`, `heavy_guard`, the 15 small verbs, and the dispatch. It sources seven files
from `/usr/local/lib` (functions and constants only; a missing file refuses the call):

| file | holds | bytes |
|---|---|---|
| `sk-run` | gate + parse + dispatch | 33.6K (was 137.2K) |
| `sk-run-tools.sh` | toolchain, mounts, vendor/lock helpers, `tool_run` | 26.0K |
| `sk-run-e2e.sh` | e2e lease, `component_e2e`, `pw_select`, `verb_e2e` | 18.5K |
| `sk-run-verbs.sh` | `verb_tree_rm`, `verb_validate`, `verb_npm`, `verb_install`, `verb_unit` | 14.7K |
| `sk-run-newapp.sh` | `verb_new_app` | 14.1K |
| `sk-run-stacks.sh` | preview trees, `remove_stack`, demo following | 12.6K |
| `sk-run-deps.sh` | `app_deps_guard`, `ensure_test_db`, `install_php`, `refresh_canonical_deps` | 11.9K |
| `sk-run-host.sh` | expire, rebuild-demo, room-projects, follow-demos, apps, mem, mem-free | 8.6K |

Moved text is verbatim (same bytes, case arms became `verb_<name>()` functions with the same body). No refusal changed;
`tests/test_sk_run_gate.py` runs the real script under bash with its paths and `docker`/`python3` stubbed and pins 54 table refusals (plus the 40-path and migrate-test ones) and
the output of tests, npm, install, validate, e2e, new-app, remove-app, expire, apps, room-projects. It was written and passed
against the old single file first, then against the split. Tests that cut functions out of the text now read
`tests/skrun_src.py` (`lib("tools")` etc.).

## Next slices (not done)

1. The python heredocs inside bash (`tree_lacks_deps`, `pw_select`, `lib_unlocked`, `lib_resolved_versions`, ~9K) become
   `.py` helpers with unit tests, called like `sk-validate.py`.
2. `tool_mounts` (8K, one function) is the largest unit left: split into mount planning (pure, testable) and the docker call.
3. The 15 small verbs in `sk-run` and the gate (7.8K) could become a table of `verb -> function` plus per-verb argument
   shapes, so the dispatch and the "unknown verb" message come from one list.
4. `sk-demo.py` (33K), `sk-validate.py` (50K), `slotenv.py` (65K), `sk-worktree` (52K) are the other big files on the host.
