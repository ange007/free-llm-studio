// fl-orchestrate / roles.js
// Role tables shared by the runner and its helper modules.

// Role -> OpenCode agent (spec 10). `debugger` is diagnosis-side by default;
// fix-side debugging is carried by `implementer` stages in the engine DAG.
export const ROLE_AGENTS = Object.freeze({
  scout: "explore",
  explorer: "explore",
  planner: "fl-planner",
  architect: "fl-planner",
  researcher: "fl-planner",
  analyst: "fl-planner",
  reporter: "fl-planner",
  implementer: "fl-implementer",
  reviewer: "fl-reviewer",
  tester: "fl-reviewer",
  debugger: "fl-reviewer",
});

export const PLANNING_ROLES = new Set(["scout", "explorer", "planner", "architect", "researcher", "analyst", "reporter"]);
export const WRITE_ROLES = new Set(["implementer"]);
// Roles that may run checked commands (bash: ask) -> serialized like writers.
export const EXEC_ROLES = new Set(["tester"]);

// OpenCode 2.x renamed tool permissions (bash -> shell, task -> subagent, apply_patch -> patch; seen in the 2.3.2 binary
// and in its "permission requested: shell (...)" prompts). A rule under the old name alone does not match there.
export const PERMISSION_ALIASES = Object.freeze({ bash: "shell", task: "subagent", apply_patch: "patch" });
