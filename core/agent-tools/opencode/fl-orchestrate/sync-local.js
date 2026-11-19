#!/usr/bin/env node
// Copies this checkout's plugin files into a local directory OpenCode loads the plugin from.
// Why a copy and not a link: OpenCode on Windows cannot watch a directory under \\wsl.localhost
// (`failed to watch directory ... EISDIR` on every start), so a checkout inside WSL is loaded
// from a plain local copy instead. Only changed files are written; tests/ and node_modules/
// are never copied; nothing in the target is deleted. When the dependencies differ, the
// target needs `npm install` (said, not done).
//
//   node sync-local.js [target]        target: argument, else FL_ORCHESTRATE_COPY, else ~/.config/opencode/fl-orchestrate
//   node sync-local.js --check [target] lists what would change, writes nothing (exit 1 if something would)

import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { homedir } from "node:os";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
// Beside OpenCode's config, not under its plugins/ directory (OpenCode loads everything there by itself, a backup too).
const DEFAULT_TARGET = join(homedir(), ".config", "opencode", "fl-orchestrate");
const TOP_LEVEL = /\.(js|cjs|mjs|tsx|ps1|json)$/;

/** The files a local copy needs, relative to `root`: the top-level plugin files and the built `dist/`. */
export function pluginFiles(root = HERE) {
  const out = readdirSync(root).filter((name) => TOP_LEVEL.test(name) && statSync(join(root, name)).isFile());
  const dist = join(root, "dist");
  if (existsSync(dist)) for (const name of readdirSync(dist)) if (statSync(join(dist, name)).isFile()) out.push(`dist/${name}`);
  return out.sort();
}

const digest = (path) => createHash("sha256").update(readFileSync(path)).digest("hex");

function dependencies(path) {
  try {
    const pkg = JSON.parse(readFileSync(path, "utf8"));
    return JSON.stringify({ dependencies: pkg.dependencies || {}, optionalDependencies: pkg.optionalDependencies || {} });
  } catch { return null; }
}

/** `{ changed, dependenciesDiffer }`; writes the changed files unless `check`. */
export function sync({ source = HERE, target, check = false } = {}) {
  if (!target) throw new Error("no target directory");
  if (resolve(target) === resolve(source)) throw new Error("the target is the checkout itself");
  const changed = [];
  const before = dependencies(join(target, "package.json"));
  for (const rel of pluginFiles(source)) {
    const from = join(source, rel), to = join(target, rel);
    if (existsSync(to) && digest(to) === digest(from)) continue;
    changed.push(rel);
    if (!check) {
      mkdirSync(dirname(to), { recursive: true });
      writeFileSync(to, readFileSync(from));
    }
  }
  const dependenciesDiffer = before !== dependencies(join(source, "package.json"));
  return { changed, dependenciesDiffer };
}

export function main(argv = process.argv.slice(2)) {
  const check = argv.includes("--check");
  const target = argv.find((arg) => arg !== "--check") || process.env.FL_ORCHESTRATE_COPY || DEFAULT_TARGET;
  const { changed, dependenciesDiffer } = sync({ target, check });
  process.stdout.write(`${check ? "would change" : "copied"} ${changed.length} file(s) ${check ? "in" : "to"} ${target}${changed.length ? ":\n  " + changed.join("\n  ") : ""}\n`);
  if (dependenciesDiffer) process.stdout.write(`dependencies differ: run \`npm install\` in ${target}\n`);
  if (!check && changed.length) process.stdout.write("restart OpenCode to load the new plugin code\n");
  return check && changed.length ? 1 : 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) process.exitCode = main();
