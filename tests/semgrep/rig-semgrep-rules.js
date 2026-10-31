// semgrep --test fixture for devtools-stacks/app-host-scripts/rig-semgrep-rules.yaml (JavaScript rules)
const cp = require('child_process');

function handlers(code, file, el, html, re, text) {
  // ruleid: rig-js-eval
  eval(code);
  // ruleid: rig-js-eval
  const f = new Function('a', code);
  // ok: rig-js-eval
  JSON.parse(code);

  // ruleid: rig-js-child-process-with-variable
  cp.exec(`convert ${file} out.png`);
  // ruleid: rig-js-child-process-with-variable
  cp.execSync('rm -rf ' + file);
  // ok: rig-js-child-process-with-variable
  cp.exec('ls -la');
  // ok: rig-js-child-process-with-variable
  cp.execFile('convert', [file, 'out.png']);
  // ok: rig-js-child-process-with-variable
  /a+/.exec(text);

  // ruleid: rig-js-html-from-variable
  el.innerHTML = html;
  // ruleid: rig-js-html-from-variable
  el.insertAdjacentHTML('beforeend', html);
  // ok: rig-js-html-from-variable
  el.innerHTML = '';
  // ok: rig-js-html-from-variable
  el.textContent = html;
}
