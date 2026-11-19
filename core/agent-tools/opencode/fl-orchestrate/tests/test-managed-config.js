// fl-orchestrate tests: the plugin owns its agents and commands at runtime (2.x registry transforms); registration no longer writes them.
import assert from "node:assert/strict";
import { MANAGED_AGENTS, MANAGED_COMMANDS, applyManagedAgentsV2, v2AgentFields } from "../default-config.js";
import { registerConfigText, unregisterConfigText, readConfigText } from "../config-registration.js";
import { parsePlainMessage } from "../contracts.js";

// --- the managed definitions ---
assert.equal(MANAGED_AGENTS["fl-coordinator"].mode, "primary");
for (const name of ["fl-planner", "fl-implementer", "fl-reviewer"]) {
  assert.equal(MANAGED_AGENTS[name].mode, "subagent", `${name} is a subagent`);
  assert.equal(MANAGED_AGENTS[name].prompt, undefined, `${name} carries no prompt (an agent prompt replaces the system prompt)`);
}
assert.match(MANAGED_AGENTS["fl-coordinator"].prompt, /ANY user message/);
assert.match(MANAGED_AGENTS["fl-coordinator"].prompt, /never pass an approval, consent or nonce/);

// --- registration no longer writes agents/commands ---
{
  const text = registerConfigText('{ "plugin": [] }', "/x/plugin");
  const value = readConfigText(text);
  assert.equal(value.agent, undefined, "install writes no agent section");
  assert.equal(value.command, undefined, "install writes no command section");
  assert.equal(value.plugin.length, 1);
  const withOld = '{ "plugin": [], "agent": { "fl-planner": { "prompt": "old" } }, "command": { "fl-run": { "template": "old" } } }';
  const next = registerConfigText(withOld, "/x/plugin");
  assert.equal(readConfigText(next).agent["fl-planner"].prompt, "old", "install leaves existing entries alone");
  const gone = unregisterConfigText(next, "/x/plugin");
  assert.equal(readConfigText(gone).plugin.length, 0, "uninstall removes the plugin entry");
  assert.equal(readConfigText(gone).agent["fl-planner"].prompt, "old", "uninstall leaves fl-* agent entries (documented)");
}

// --- 2.x: agents are edited through ctx.agent.transform (only existing agents) ---
{
  const base = { action: "*", resource: "*", effect: "allow" };
  const agents = new Map([["fl-coordinator", { id: "fl-coordinator", system: "stale", mode: "all", model: { id: "m" } }], ["fl-planner", { id: "fl-planner", system: "stale", permissions: [base] }], ["other", { id: "other", system: "keep" }]]);
  applyManagedAgentsV2({ get: (id) => agents.get(id), update: (id, change) => change(agents.get(id)) });
  const planner = agents.get("fl-planner").permissions;
  assert.deepEqual(planner[0], base, "2.x keeps the agent's existing rules first");
  assert.ok(planner.length > 1 && planner.slice(1).every((r) => r.effect !== "allow"), "2.x appends only the plugin's narrowing rules, last");
  assert.equal(agents.get("fl-coordinator").system, MANAGED_AGENTS["fl-coordinator"].prompt);
  assert.equal(agents.get("fl-coordinator").mode, "primary");
  assert.deepEqual(agents.get("fl-coordinator").model, { id: "m" }, "2.x keeps the user model");
  assert.equal("system" in agents.get("fl-planner"), false, "2.x stage agent loses its stale prompt");
  assert.equal(agents.get("fl-planner").mode, "subagent");
  assert.equal(agents.get("other").system, "keep");
  assert.equal(agents.has("fl-reviewer"), false, "an agent absent from the 2.x registry is not created");
  const own = new Map([["fl-coordinator", { id: "fl-coordinator", permissions: [{ action: "question", resource: "*", effect: "deny" }] }]]);
  applyManagedAgentsV2({ get: (id) => own.get(id), update: (id, change) => change(own.get(id)) });
  assert.ok(!own.get("fl-coordinator").permissions.some((r) => r.action === "question" && r.effect === "allow"), "2.x does not grant `question` over the user's own deny");
  const rules = v2AgentFields(MANAGED_AGENTS["fl-planner"]).permissions;
  assert.ok(rules.some((r) => r.action === "edit" && r.effect === "deny") && rules.some((r) => r.action === "fl_orchestrate" && r.effect === "deny"));
}

// --- plain-message parsing ---
{
  assert.deepEqual(parsePlainMessage("fix it"), { op: "run", args: "fix it", task: "fix it", write: false, dry: false, plain: true });
  assert.equal(parsePlainMessage("--read look").write, false);
  assert.equal(parsePlainMessage("--dry --read look").dry, true);
  assert.equal(parsePlainMessage("--read --write go").write, true);
  assert.equal(parsePlainMessage("   "), null);
  assert.equal(parsePlainMessage("--read"), null, "flags without a task are no task");
  assert.equal(parsePlainMessage("note --write").write, false, "flags only at the start");
  assert.equal(parsePlainMessage("--write go").write, true, "a typed --write is the only way a plain message writes by itself");
}
console.log("all managed config tests passed");
