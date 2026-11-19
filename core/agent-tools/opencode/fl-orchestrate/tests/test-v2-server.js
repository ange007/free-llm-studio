import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import plugin from "../v2.js";

const home = mkdtempSync(join(tmpdir(), "fl-v2-server-"));
const oldLocal = process.env.LOCALAPPDATA;
process.env.LOCALAPPDATA = home;
const oldHome = process.env.HOME;
const oldProfile = process.env.USERPROFILE;
process.env.HOME = home;
process.env.USERPROFILE = home;
let tool;
let reads = 0;
const dispose = () => {};
let cleanup;
let modelTransform;
let rpcHandlers;
try {
  mkdirSync(join(home, ".config", "opencode"), { recursive: true });
  writeFileSync(join(home, ".config", "opencode", "capability-snapshot.json"), JSON.stringify({
    schemaVersion: 1, gatewayOrigin: "fixture", generatedAt: new Date().toISOString(),
    lanes: { discovered: { priceClass: "free", toolCall: true, contextTokens: 32000, outputTokens: 4096 },
      declared: { priceClass: "free", toolCall: true, contextTokens: 64000, outputTokens: 8192 },
      kept: { priceClass: "free", toolCall: true, contextTokens: 64000, outputTokens: 8192 },
      tiny: { priceClass: "free", toolCall: true, contextTokens: 4096, outputTokens: 1024 },
      "acct:model": { priceClass: "free", toolCall: true, contextTokens: 64000, outputTokens: 8192 } },
  }));
  // Match Plugin.Context: the session domain is directly on ctx, and exposes
  // context(), without a nested client or a message.get() API.
  cleanup = await plugin.setup({
    location: { directory: home }, options: { schemaVersion: 1, enabled: true, generation: { providerId: "gateway", lanes: { discovered: "discovered", declared: "declared", kept: "kept", tiny: "tiny", pub: "acct:model" } } },
    model: { list: async () => [], transform: async (change) => { modelTransform = change; return { dispose }; }, reload: async () => {} },
    session: { context: async () => {
      reads++;
      return [
        { id: "user", type: "user", text: "[FL-ORCHESTRATE v1\nop=run\nargs=Inspect README\n]" },
        { id: "assistant", type: "assistant", content: [] },
      ];
    } },
    rpc: { register: async (_definition, handlers) => { rpcHandlers = handlers; return { dispose }; } },
    tool: {
      transform: async (change) => { change({ add: (value) => { tool = value; } }); return { dispose }; },
      hook: async () => ({ dispose }),
    },
  });
  const created = new Map();
  modelTransform({
    list: () => [{ id: "existing", modelID: "existing", providerID: "gateway", capabilities: { tools: true },
      limit: { context: 32000, output: 4096 }, settings: {} },
      { id: "declared", modelID: "declared", providerID: "gateway", capabilities: { tools: true }, settings: {} },
      { id: "kept", modelID: "kept", providerID: "gateway", capabilities: { tools: true }, limit: { context: 20000, output: 3000 }, settings: {} }],
    get: (provider, id) => ["existing", "declared", "kept"].includes(id) ? {} : undefined,
    update: (provider, id, change) => { const model = {}; change(model); created.set(id, model); },
  });
  assert.equal(created.get("discovered").modelID, "discovered", "discovered aliases register through the native model transform");
  assert.deepEqual(created.get("declared").limit, { context: 64000, output: 8192 }, "user-declared lane without limit gets the card limit");
  assert.equal(created.has("kept"), false, "a user-declared limit is left untouched");
  assert.equal(created.has("tiny"), false, "below-floor lane is not registered");
  assert.equal(created.has("acct:model"), false, "public names are not registered");
  const result = await tool.execute({ op: "start" }, { sessionID: "root", messageID: "assistant", agent: "fl-coordinator", signal: new AbortController().signal });
  assert.equal(tool.options.codemode, false, "coordinator entry must be callable directly by gateway models");
  assert.ok(reads > 0, result.content);
  assert.ok(result.content.includes("assessment"));
  assert.ok(!result.content.includes("OUT_OF_SCOPE"));
  // The GUI consent RPC is registered and refuses an unknown run/nonce without dispatching anything.
  assert.equal(typeof rpcHandlers.approveEscalation, "function");
  assert.equal(typeof rpcHandlers.denyEscalation, "function");
  assert.equal((await rpcHandlers.approveEscalation({ runId: "fl-none", stageId: "s1", nonce: "0000000000000000" })).ok, false);
  assert.equal((await rpcHandlers.denyEscalation({ runId: "fl-none", stageId: "s1", nonce: "0000000000000000" })).ok, false);
  console.log("V2 native server context reaches assessment without a nested SDK client");
} finally {
  await cleanup?.();
  if (oldLocal === undefined) delete process.env.LOCALAPPDATA; else process.env.LOCALAPPDATA = oldLocal;
  if (oldHome === undefined) delete process.env.HOME; else process.env.HOME = oldHome;
  if (oldProfile === undefined) delete process.env.USERPROFILE; else process.env.USERPROFILE = oldProfile;
  rmSync(home, { recursive: true, force: true });
}
