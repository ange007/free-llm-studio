import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { lstatSync, readFileSync, realpathSync } from "node:fs";
import { isAbsolute, relative, resolve } from "node:path";

export function canonicalDirectory(directory) {
  const path = realpathSync(directory);
  return process.platform === "win32" ? path.toLowerCase() : path;
}

// A failed/bounded-out fingerprint is unknown, never an empty/clean tree.
// Non-Git tasks can run normally; automatic recovery requires a verifiable tree.
export function workspaceFingerprint(directory) {
  try {
    const git = (...args) => execFileSync("git", ["-C", directory, ...args], {
      encoding: "utf8", windowsHide: true, timeout: 10000, maxBuffer: 4 * 1024 * 1024,
      stdio: ["ignore", "pipe", "pipe"],
    });
    const hash = createHash("sha256");
    try { hash.update(git("rev-parse", "--verify", "HEAD")); }
    catch { git("rev-parse", "--git-dir"); hash.update("unborn\0"); }
    hash.update(git("diff", "--cached", "--raw"));
    const files = [...new Set(git("ls-files", "--cached", "--others", "--exclude-standard", "-z").split("\0").filter(Boolean))].sort();
    if (files.length > 20000) return null;
    let total = 0;
    for (const file of files) {
      const path = resolve(directory, file);
      const rel = relative(directory, path);
      if (rel.startsWith("..") || isAbsolute(rel)) return null;
      hash.update(file + "\0");
      const stat = lstatSync(path, { throwIfNoEntry: false });
      if (!stat) { hash.update("deleted\0"); continue; }
      if (!stat.isFile() || stat.isSymbolicLink()) return null;
      const canonical = relative(realpathSync(directory), realpathSync(path));
      if (canonical.startsWith("..") || isAbsolute(canonical)) return null;
      total += stat.size;
      if (total > 32 * 1024 * 1024) return null;
      hash.update(String(stat.mode) + "\0");
      hash.update(readFileSync(path));
    }
    return hash.digest("hex");
  } catch { return null; }
}
