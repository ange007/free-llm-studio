---
id: rig-repo-2026-09-27-three-projects-have-no-gitattributes-line-ending-policy
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "measured 2026-09-27 on the app host (192.168.1.247), surveying every project under
    /opt/data/cloud/mega/Domains for a root .gitattributes: components/vue-image-crop,
    components/jQuery.myData, components/vue-edit-form-inputs, components/vue-block-builder,
    components/JQueryFormStyler-Modern, kontrl, vicus, libs/@foundation and libs/php-foundation all
    declare `* text=auto eol=lf`. Three do not: free-llm-core, components/poster-gen,
    components/pie-js."
  - "part of rig-apphost-2026-09-27-a-projects-main-checkout-drifts-to-crlf-outside-git: the merge
    gate now tolerates CR-only dirt so it stops blocking merges, but `.gitattributes` is still the
    thing that makes a *fresh* checkout or a Windows-side `git add` normalize to LF instead of
    drifting to CRLF in the first place. That task's own acceptance named this addition explicitly
    as a filed follow-up, not something to commit into three other projects from inside its own
    change."
acceptance: "each of free-llm-core, components/poster-gen and components/pie-js has a root
  .gitattributes with at least `* text=auto eol=lf` (plus whatever binary exclusions its own file
  types need - check for images/fonts before writing the blanket line), added and reviewed the same
  way the other nine projects already got theirs, on its own branch, one project at a time."
generated_by: measurement
proposed_on: 2026-09-27
priority: P2
estimate_h: 1
triage: "apphost: pie-js, poster-gen, free-llm-core have no `.gitattributes` (2026-10-13)"
---

# Three projects have no `.gitattributes` line-ending policy

## Why it matters

Nine of twelve surveyed projects under the MEGA-synced tree already declare `* text=auto eol=lf`.
`free-llm-core`, `components/poster-gen` and `components/pie-js` do not. `.gitattributes` does not stop
whatever writes CRLF into a working tree from outside git (that is a separate, larger problem -
see rig-apphost-2026-09-27), but it does mean that the *next* time git itself touches one of these
three projects' files (a fresh clone, a `git add --renormalize`, a Windows-side commit), the line
ending it writes is the declared one instead of whatever `core.autocrlf` on that machine happens to
be set to. Left missing, these three are one Windows-side commit away from baking CRLF into their own
history, not just their working tree.

## Boundaries

- One project, one small commit, on its own branch, reviewed like any other change - not bundled with
  each other or with anything else touched while surveying for this.
- Check each project's actual file types before writing the blanket `* text=auto eol=lf`: if any of the
  three ships binary assets under source control (images, fonts, `*.woff*`), those need an explicit
  `binary` rule alongside it, the same way the nine already-covered projects do.
