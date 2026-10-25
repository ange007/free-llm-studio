---
id: rig-apphost-2026-09-23-sk-run-export-serverkit-template
project: free-llm-studio
source: owner request
severity: minor
status: proposed
depends_on: []
evidence:
  - "The jhd3197 ServerKit panel on the app host (container `serverkit`, /opt/stacks mounted read-only,
    its apps/ directory empty) manages nothing; sk-run does everything (measured by the coordinator
    2026-09-23)."
  - "Its template catalog (upstream docs/TEMPLATE_CATALOG_SCHEMA.md: YAML with `compose` or
    `dockerfile`, `variables`, magic `${SERVICE_PASSWORD_*}`, `scripts.pre_install/post_install`,
    `auto_domain`) installs image-based apps only - no local source build, no per-project template."
  - "Projects now declare their demo as portable compose (`compose.demo.yaml`, docs/demo-compose.md)."
priority: P2
estimate_h: 3
triage: "no `export` verb in sk-run; owner request, low urgency (2026-10-13)"
---

# `sk-run export --serverkit`: a catalog template from what a project resolves to

## What to do

A read-only verb that prints a catalog-schema YAML for a project: its `compose.demo.yaml` as the
template's `compose`, every `${NAME}` as a `variables` entry (secret-sounding names mapped to
`${SERVICE_PASSWORD_<NAME>}`), `auto_domain` on the routed service. Where the project builds from
source (`build:`), say so in the output: the catalog cannot build, so the template needs an image
pushed somewhere first - print that as the one manual step rather than faking it. A legacy-only
project exports the equivalent nginx/php image with the directory as a bind mount.

## Acceptance

- `sk-run export pie-js --serverkit` prints YAML that the upstream schema validator accepts.
- Importing it into the ServerKit panel on 247 installs a pie-js demo that answers 200 (with an image
  built and tagged locally beforehand, as the output instructs).
