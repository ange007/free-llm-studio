---
id: rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context
project: free-llm-studio
source: measurement
severity: important
evidence:
  - "Owner, 2026-09-29: 'could it be that our canvas agents fail because they work with large files?'"
  - "Three pie-js stage rooms released to the canvas on 2026-09-29 finished with 0 commits and tripped
    the breaker. 3c1bfa24 (s03, split the element) ran 39 calls, 1.84M prompt tokens, 4 min. 3d17b7a5
    (s05) ran 26 calls, 1.07M, 7 min. 1f995067 (15-s3) ran 88 calls, 4.55M, 16 min. That is 41-52k
    prompt tokens per call on gemini-3.5-flash-lite and nemotron-3-super."
  - "packages/element/src/pie-editor.ts is 3,058 lines, about 35-40k tokens for one whole read;
    overlays.ts 1,059, styles.ts 779. s03's whole job is to split pie-editor.ts."
  - "Generated files a room can grep into: vicus/_ide_helper.php 28,134 lines, kontrl/_ide_helper.php
    21,375, both .phpstorm.meta.php (3.5k, 2.4k), pie-js examples/pie-core.js 8,488 (a built bundle),
    poster-gen documentation jquery.js 9,252."
  - "Real source over 800 lines outside pie-js: libs/@foundation app-widgets/universal-table/Index.vue
    (1,017)."
acceptance: "(1) a room-side outline tool (canvas skill or MCP) returns a file's classes/functions/methods with
  line ranges for ts/tsx/js/vue/php, and the room skill says to use it and ranged reads instead of whole-file
  reads over ~400 lines; (2) a read of a generated or vendored file (_ide_helper*.php, .phpstorm.meta.php,
  *.min.js, examples/*.js bundles, dist/, build/, vendor/, node_modules/, and paths in a per-project
  .freellm/readignore) is refused by a pre_tool_use hook with the reason, and such files are excluded from
  the room's grep defaults; (3) the gate's lint step warns when a branch grows a source file past 600 lines
  or adds a new one past it (warning only); (4) proven by the next pie-js stage room's per-call prompt p50
  dropping against the numbers above, and by tests for the hook and outline tool."
generated_by: measurement
proposed_on: 2026-09-29
priority: P1
estimate_h: 2
triage: "2026-10-19: clauses 1 and 2 done with tests (outline tool, big-read-guard, deny-generated-reads hook: test_outline_and_big_read_guard, test_deny_generated_reads_hook); clause 3 on installed (1a7cbcfe (archive: «feat: the hygiene gate warns when a branch adds or grows a source…»), 2026-10-18: gate/hygiene.big_file_findings, advisory kind big_file, setting hygiene.big_file_lines default 600, tests/test_hygiene_big_file_warning.py, OPERATOR.md:638; live parity on CT 109). Open: clause 4, the measured per-call prompt p50 drop on the next pie-js stage room - awaiting live proof"
---

# A room reads whole large files into a small model's context

The weak free models do worse on large files. Two things make it cheaper for them: splitting the
monoliths (pie-js s03/s04 are doing this with the operator's agents), and never reading a whole large
or generated file.

## Status 2026-09-30 - item (2) VERIFIED; items (1) outline tool, (3) gate lint warning, (4) p50 measurement remain open

New pre_tool_use guard `devtools-stacks/canvas-workspace/deny-generated-reads.py`, registered in
`hooks-dispatch.py` ORDER (after deny-npm-install, before dedupe-reads/big-read-guard) and in
`oh-provision`'s install list. It refuses an unranged file_editor `view`, and shell `cat/less/more/bat/
nl/grep/rg/ag/awk/strings/xxd/wc` (not `head`/`tail`/`sed -n`, which are bounded), of `_ide_helper*.php`,
`.phpstorm.meta.php`, `*.min.js/css`, anything under `dist/ build/ vendor/ node_modules/`, `*/examples/*.js`,
and paths matched by the nearest `.freellm/readignore` (fnmatch lines, `#` comments, trailing `/` = a
directory). `grep -r/-R` without `--exclude-dir` (vendor, node_modules) and `--exclude` (_ide_helper) is
refused with the exact flags to add. Fail-open on unreadable events.
Tests: `tests/test_deny_generated_reads_hook.py` (28 cases incl. the dispatcher path) and the existing
`test_hooks_dispatch_order_is_provisioned.py`; tier 1 green on 109 slot hostfix.
Live (109) by `rig/.deny-generated-reads-hook.py`: hooks dir md5 hook 64aefd1e..., hooks-dispatch
a21fb8da... == repo. Harness run against the INSTALLED dispatcher: view of `_ide_helper.php` -> exit 2;
`cat vendor/laravel/framework/src/Foo.php` -> 2; `grep -rn Foo .` -> 2; `head -40 _ide_helper.php` -> 0;
view of an ordinary file -> 0. Note: live `/usr/local/bin/oh-provision` on 109 is older than the repo copy
(missing earlier edits too), so the install-list change reaches a fresh rig from the repo, not from 109.
Not proven: a real room (no room was started; the harness is the proof asked for).

## Status 2026-09-30 - item (1) DONE in code; (3) gate lint warning and (4) p50 measurement remain open

`devtools-stacks/canvas-workspace/outline.py` prints classes/functions/methods (and TS/JS exports) with
`start-end` line ranges for py (ast), ts/tsx/js/jsx/mjs/cjs, php and vue SFC (template/script/style blocks plus
Options-API members): `python3 /home/openhands/.openhands/hooks/outline.py FILE [--depth N]`. It rides
`oh-provision`'s hooks-directory install list. `big-read-guard.py` now answers an unranged `file_editor view`
or a plain `cat FILE` of a file over 400 lines (1200 for types with no outline) with that outline and a
`view_range` hint instead of a bare refusal; ranged views, small files, `head`/`tail`/`sed -n`/`grep` and piped
or redirected `cat` pass; generated files stay with `deny-generated-reads.py`, which runs first. The workspace
skill's "Read by outline, not whole" bullet states the workflow. Tests: `tests/test_outline_and_big_read_guard.py`.
Not proven: a real room's per-call prompt p50 (item 4), and the gate lint warning (item 3) is not started.

## Status 2026-10-18 - item (3) DONE in code; (4) p50 measurement remains open

`rigcore.gate.hygiene.hygiene_scan_project` now reads the line count of every added or edited source file at the branch head
(one more section of its single shell round-trip) and `big_file_findings` turns each one over `hygiene.big_file_lines`
(panel setting, default 600, 0 = off) that the branch added or made longer into an advisory `big_file` finding with the file and
its size (`ADVISORY_KINDS`: never a merge condition, never handed back to the room). It reaches the review bundle ("Hygiene"
section), the room card record, `hygiene_summary_line` and the Telegram card footer (`big_file_note`). Skipped: generated and
vendored paths (`path_is_generated`, with the project's `.freellm/readignore` read from the base), prose/style/data extensions,
and a big file the branch only shortened or left the same size. Tests: `tests/test_hygiene_big_file_warning.py` (real git
fixture, as `test_hygiene.py`). Not proven live: a real room whose branch grows a big file.

## Audit 2026-10-26 (PARTLY)

Clauses 1-3 done with tests (outline, big-read-guard, deny-generated-reads hook, hygiene big_file warning). Remains clause 4: the per-call prompt p50 drop on the next pie-js stage room (rig/prompt-prefix-ab.py not read).
