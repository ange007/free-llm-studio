'use strict';
// sk-validate-ts.cjs - the TypeScript half of `sk-run validate`, run inside the project's own node container.
//
// It type-checks only the files it is given, with the project's own compiler and the tsconfig that governs
// them, and reports diagnostics for those files alone. The rest of the program is loaded (imports, ambient
// .d.ts from the tsconfig's include) but never checked for its own sake - measured 2026-09-24 on kontrl,
// where `vue-tsc --noEmit -p resources/js/tsconfig.json` takes ~13.5 s and prints 102 errors that already
// exist on master: a model asked "is my file right" cannot use an answer that is mostly other files.
//
// Input: SKV_SPEC (JSON) = {root, groups: [{tsconfig|null, files: [absolute container paths], vue: bool}]}
// Output: one JSON object per line - {file, status, errors[], note} per file, and {group, tool, secs, ...}.
const fs = require('fs');
const path = require('path');
const cp = require('child_process');

const spec = JSON.parse(process.env.SKV_SPEC || '{}');
const out = (o) => process.stdout.write(JSON.stringify(o) + '\n');
const MAX_ERR = 12;

function resolveFrom(dir, request) {
  try {
    return require.resolve(request, { paths: [dir] });
  } catch (e) {
    return null;
  }
}

function flat(ts, d) {
  return ts.flattenDiagnosticMessageText(d.messageText, ' ').replace(/\s+/g, ' ').slice(0, 300);
}

function parseConfig(ts, tsconfig) {
  const diags = [];
  const host = Object.assign({}, ts.sys, { onUnRecoverableConfigFileDiagnostic: (d) => diags.push(d) });
  const parsed = ts.getParsedCommandLineOfConfigFile(tsconfig, {}, host);
  if (!parsed) return { parsed: null, diags };
  // TS18003 "No inputs were found" is about the config's own include, which this run does not use.
  const errs = diags.concat(parsed.errors || []).filter((d) => d.code !== 18003);
  return { parsed, diags: errs };
}

// Config-scope diagnostics, not code errors: TS6059 "File is not under 'rootDir'" and TS6307 "File is not listed
// within the file list of project". A file no tsconfig covers (an e2e spec next to a src-only rootDir) trips them
// without any wrong line in it; the project's own typecheck never sees the file. Real type errors still count.
const SCOPE_CODES = new Set([6059, 6307]);
const notScope = (d) => !SCOPE_CODES.has(d.code);

function noEmit(options) {
  delete options.rootDir;   // nothing is emitted, so rootDir only produces scope errors
  return Object.assign(options, {
    noEmit: true, composite: false, incremental: false, declaration: false, declarationMap: false,
    emitDeclarationOnly: false, sourceMap: false, tsBuildInfoFile: undefined,
  });
}

const DTS = /\.d\.[cm]?ts$/;

// The tsconfig that governs a file is the one that INCLUDES it, not just the nearest tsconfig.json: a package's
// tests are excluded from its tsconfig.json and belong to a sibling (tsconfig.test.json, ...) that maps the
// workspace packages to their source. Checking them with the nearest config reports errors the project's own
// typecheck does not have (pie-js-41). Only when the nearest config does not include the file, and a sibling
// tsconfig*.json in the same directory does, is the sibling used; otherwise nothing changes.
function splitByConfig(ts, group) {
  if (!group.tsconfig) return [group];
  const dir = path.dirname(group.tsconfig);
  let siblings = [];
  try {
    siblings = fs.readdirSync(dir).filter((n) => /^tsconfig.*\.json$/.test(n) && path.join(dir, n) !== group.tsconfig).sort()
      .map((n) => path.join(dir, n));
  } catch (e) { /* no directory listing: nothing to choose from */ }
  if (!siblings.length) return [group];
  const norm = (p) => path.resolve(p);
  const covers = new Map();
  const includes = (cfg, file) => {
    if (!covers.has(cfg)) {
      const { parsed } = parseConfig(ts, cfg);
      covers.set(cfg, parsed ? new Set(parsed.fileNames.map(norm)) : new Set());
    }
    return covers.get(cfg).has(norm(file));
  };
  const by = new Map();
  for (const f of group.files) {
    let cfg = group.tsconfig;
    if (!includes(cfg, f)) cfg = siblings.find((s) => includes(s, f)) || cfg;
    if (!by.has(cfg)) by.set(cfg, []);
    by.get(cfg).push(f);
  }
  return Array.from(by, ([cfg, files]) => Object.assign({}, group, { tsconfig: cfg, files }));
}

// A config the checker could not READ (TS5083 "Cannot read file", TS6053 "File not found": the tsconfig itself or one of its `extends`, a file that
// exists on the host but not as the container sees it) is not a verdict on the code: the options it should have given are missing, so every error
// after it (no `dom` lib, no `paths`) is a cascade of the read failure. Pie-js branch 520e0043 (2026-11-05) was refused for exactly that.
const UNREADABLE_CODES = new Set([5083, 6053]);

function unreadableConfig(diags) {
  return diags.filter((d) => UNREADABLE_CODES.has(d.code));
}

function pause(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

// The config parsed, read once more after a short pause when a read failed (a tree being swapped or synced under the run), with the reason the
// filesystem gives for the file named, so the next occurrence says why.
function parseConfigSteady(ts, tsconfig) {
  let got = parseConfig(ts, tsconfig);
  if (unreadableConfig(got.diags).length || !got.parsed) {
    pause(400);
    got = parseConfig(ts, tsconfig);
  }
  return got;
}

function why(tsconfig) {
  try { fs.readFileSync(tsconfig); return ''; } catch (e) { return ' (' + String(e && e.code || e) + ' on ' + tsconfig + ')'; }
}

function checkWithApi(ts, group, t0) {
  const files = group.files;
  let options;
  let dts = [];
  let refs;
  const globals = [];
  if (group.tsconfig) {
    const { parsed, diags } = parseConfigSteady(ts, group.tsconfig);
    diags.forEach((d) => globals.push('config: ' + flat(ts, d)));
    const unreadable = unreadableConfig(diags);
    if (!parsed || unreadable.length) {
      const said = (unreadable.length ? unreadable.map((d) => flat(ts, d)).join('; ') : globals.join('; ')) + why(group.tsconfig);
      files.forEach((f) => out({ file: f, status: 'unchecked', errors: [], note: 'the tsconfig could not be read, not checked: ' + said }));
      return;
    }
    options = parsed.options;
    dts = parsed.fileNames.filter((f) => DTS.test(f));
    refs = parsed.projectReferences;
  } else {
    options = { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.Bundler,
      strict: false, skipLibCheck: true, allowJs: true, allowImportingTsExtensions: true, jsx: ts.JsxEmit.Preserve };
  }
  noEmit(options);
  const roots = Array.from(new Set(files.concat(dts)));
  const program = ts.createProgram({ rootNames: roots, options, projectReferences: refs });
  program.getOptionsDiagnostics().concat(program.getGlobalDiagnostics()).filter(notScope)
    .forEach((d) => globals.push(flat(ts, d) + ' (TS' + d.code + ')'));
  for (const f of files) {
    const sf = program.getSourceFile(f);
    if (!sf) {
      out({ file: f, status: 'fail', errors: [{ line: 0, col: 0, msg: 'not part of the program built from ' + (group.tsconfig || 'the defaults') }] });
      continue;
    }
    const diags = program.getSyntacticDiagnostics(sf).concat(program.getSemanticDiagnostics(sf))
      .filter((d) => d.category === ts.DiagnosticCategory.Error && notScope(d));
    const errors = diags.slice(0, MAX_ERR).map((d) => {
      const lc = d.start !== undefined ? sf.getLineAndCharacterOfPosition(d.start) : { line: -1, character: -1 };
      return { line: lc.line + 1, col: lc.character + 1, msg: 'TS' + d.code + ': ' + flat(ts, d) };
    });
    out({ file: f, status: errors.length ? 'fail' : 'ok', errors, more: Math.max(0, diags.length - MAX_ERR) });
  }
  out({ group: group.tsconfig || '(no tsconfig: defaults)', tool: 'typescript ' + ts.version + ' (api, given files only)',
    secs: (Date.now() - t0) / 1000, globals: globals.slice(0, 5), program_files: program.getSourceFiles().length });
}

function checkWithVueTsc(ts, group, t0) {
  const files = group.files;
  const base = path.dirname(group.tsconfig || files[0]);
  const pkg = resolveFrom(base, 'vue-tsc/package.json');
  if (!pkg) {
    files.forEach((f) => out({ file: f, status: 'skip', errors: [], note: '.vue needs vue-tsc and the project has none in its node_modules' }));
    return;
  }
  const meta = JSON.parse(fs.readFileSync(pkg, 'utf8'));
  const binRel = typeof meta.bin === 'string' ? meta.bin : (meta.bin && (meta.bin['vue-tsc'] || Object.values(meta.bin)[0]));
  const bin = path.join(path.dirname(pkg), binRel || 'bin/vue-tsc.js');
  const cfg = { compilerOptions: { noEmit: true, composite: false, incremental: false, declaration: false,
    declarationMap: false, emitDeclarationOnly: false }, files: files.slice(), include: [] };
  if (group.tsconfig) {
    cfg.extends = group.tsconfig;
    const { parsed } = parseConfig(ts, group.tsconfig);
    if (parsed) {
      cfg.files = Array.from(new Set(files.concat(parsed.fileNames.filter((f) => DTS.test(f)))));
      // The temporary config sits in /tmp, and the default typeRoots walk up from the config's own directory:
      // without this, every @types package the project relies on implicitly would vanish.
      if (!parsed.options.typeRoots && ts.getEffectiveTypeRoots) {
        const roots = ts.getEffectiveTypeRoots(parsed.options, { directoryExists: ts.sys.directoryExists,
          getCurrentDirectory: () => path.dirname(group.tsconfig) });
        if (roots && roots.length) cfg.compilerOptions.typeRoots = roots;
      }
    }
  }
  const tmp = path.join('/tmp', 'skv-' + process.pid + '-' + Math.random().toString(36).slice(2) + '.json');
  fs.writeFileSync(tmp, JSON.stringify(cfg));
  const r = cp.spawnSync(process.execPath, [bin, '--noEmit', '-p', tmp, '--pretty', 'false'],
    { cwd: spec.root, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, timeout: 240000 });
  const text = (r.stdout || '') + (r.stderr || '');
  const want = new Map(files.map((f) => [f, []]));
  let other = 0;
  const globals = [];
  for (const ln of text.split('\n')) {
    const m = /^(.+?)\((\d+),(\d+)\): error (TS\d+): (.*)$/.exec(ln);
    if (m && (m[4] === 'TS6059' || m[4] === 'TS6307')) {
      continue;     // config scope, not a code error
    } else if (m) {
      const abs = path.resolve(spec.root, m[1]);
      if (want.has(abs)) want.get(abs).push({ line: +m[2], col: +m[3], msg: m[4] + ': ' + m[5].slice(0, 300) });
      else other += 1;
    } else if (/^error TS\d+/.test(ln)) {
      globals.push(ln.slice(0, 300));
    }
  }
  if (r.error) globals.push('vue-tsc did not finish: ' + r.error.message);
  for (const [f, errs] of want) {
    out({ file: f, status: errs.length ? 'fail' : 'ok', errors: errs.slice(0, MAX_ERR), more: Math.max(0, errs.length - MAX_ERR) });
  }
  out({ group: group.tsconfig || '(no tsconfig)', tool: 'vue-tsc ' + meta.version + ' (whole program of the given files)',
    secs: (Date.now() - t0) / 1000, other_files_errors: other, globals: globals.slice(0, 5) });
}

for (const group of spec.groups || []) {
  const t0 = Date.now();
  const base = path.dirname(group.tsconfig || group.files[0]);
  const tsPath = resolveFrom(base, 'typescript');
  if (!tsPath) {
    group.files.forEach((f) => out({ file: f, status: 'skip', errors: [], note: 'typescript is not in the project\'s node_modules (not a dependency of it, or install_deps has not run)'}));
    continue;
  }
  const ts = require(tsPath);
  try {
    if (group.vue) checkWithVueTsc(ts, group, t0);
    else for (const g of splitByConfig(ts, group)) checkWithApi(ts, g, t0);
  } catch (e) {
    group.files.forEach((f) => out({ file: f, status: 'fail', errors: [{ line: 0, col: 0, msg: 'the checker itself failed: ' + String(e && e.message || e).slice(0, 300) }] }));
  }
}
