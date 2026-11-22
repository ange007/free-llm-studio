---
id: rig-panel-2026-11-22-a-compose-demo-is-raised-from-its-compose-file-not-as-static
project: free-llm-studio
source: measurement
severity: moderate
generated_by: agent
proposed_on: 2026-11-22
estimate_h: 3
files: devtools-stacks/review-panel/pages/dash.html, devtools-stacks/host-scripts/dash-page.html, devtools-stacks/rig-core/rigcore/panel/routes_projects.py, devtools-stacks/rig-core/rigcore/panel/mcp_demos.py, tests/test_a_compose_demo_is_raised_from_its_compose_file.py
evidence:
  - "devtools-stacks/review-panel/pages/dash.html:1529-1530: the raise button posts {action:'up', name, subdir, kind:'static'} for every candidate, including the `via: compose.demo.yaml` ones."
  - "devtools-stacks/rig-core/rigcore/panel/routes_projects.py:29: `kind = str(data.get('kind') or 'static')`, and only static|php are accepted."
  - "rigcore/panel/mcp_demos.py:138-142: the suggested name is <slug[:14]>-demo; `<project>/.freellm/deploy` `name:` is never read."
  - "Seen 2026-11-22 on components/vue-edit-form-inputs: the button made a static `vue-edit-form-demo` stack over the project root, which answered 403; it was removed and the demo raised by hand with `SSH_ORIGINAL_COMMAND='new-app vue-edit-form-demo' sk-run` (the compose path)."
acceptance: "A new test tests/test_a_compose_demo_is_raised_from_its_compose_file.py (mcp_call patched), each case red before the change and green after, the panel ratchets green: (a) compose:true calls create_demo without kind/subdir and stores kind 'compose'; (b) a static request is unchanged; (c) dash_demos suggests the .freellm/deploy name (a temporary PROJECTS_ROOT); (d) the dash.html raise handler sends compose:true for a compose row."
---

# A project's compose.demo.yaml demo is raised from that file by the panel button, not as a static folder

The panel's "raise demo" button treats every demo candidate as a static folder. A project that ships its demo as `compose.demo.yaml` gets a static
stack over its root instead (403), and the suggested stack name ignores the project's own `.freellm/deploy` `name:`.

## What changes

1. `dash.html`, in both copies (`review-panel/pages` and `host-scripts/dash-page.html`): a row with `via === 'compose.demo.yaml'` posts
   `{action:'up', name, compose:true}`, with no kind and no subdir.
2. `post_demo`: with `compose` true it calls `create_demo` with the name only, so sk-run takes its compose path; the record's kind is `compose`.
3. `dash_demos`: a compose candidate's suggested name comes from `.freellm/deploy` `name:` when the file has one.

## How to check it is done

`python -m pytest -q tests/test_a_compose_demo_is_raised_from_its_compose_file.py` passes, and the panel ratchets stay green.

Reported by the session working on the efi/vbb components (2026-11-22).
