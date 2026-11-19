# Portable skills for free-llm-studio

Environment-agnostic skills (SKILL.md with YAML frontmatter) for cost-aware development.
Usable in Codex, Claude, OpenHands, and any LLM environment that reads SKILL.md.

## Skills

| Skill | Purpose |
|---|---|
| `cost-aware-development` | Cost-aware workflow: model selection, delegation, verification |
| `model-routing` | Which model for which phase, when to delegate/offload |
| `free-llm-helper` | Offload bounded verifiable subtasks to free-llm |
| `free-llm-long-task` | Delegate long concrete tasks to free-llm rooms; receive summaries, files, corrections |
| `free-llm-rig-ops` | Operational details for free-llm rig: access, workflow, ship, cleanup |
| `development-workflow` | Practical development workflow with phases |

## Format

Each skill is a directory with `SKILL.md`:

```
skill-name/
  SKILL.md
```

Frontmatter:
```yaml
---
name: skill-name
description: >
  When to use this skill.
triggers: [keyword1, keyword2]
---
```

## Installation

### Codex
Copy skill directories to `~/.codex/skills/`:
```bash
cp -r devtools-stacks/portable-skills/* ~/.codex/skills/
```

### Claude Code
Copy to `~/.claude/skills/`:
```bash
cp -r devtools-stacks/portable-skills/* ~/.claude/skills/
```

### OpenHands
Copy to the skills directory mounted in the container:
```bash
cp -r devtools-stacks/portable-skills/* /root/.openhands-canvas/skills/
```

## Notes

- Skills with `triggers:` are on-demand and cost nothing until invoked.
- Do not duplicate always-on rules; keep them in AGENTS.md / system suffix.
- Verify after installation: skill should appear once in the skill list.
