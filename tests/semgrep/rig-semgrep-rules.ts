// semgrep --test fixture for devtools-stacks/app-host-scripts/rig-semgrep-rules.yaml (the JS rules on TypeScript)
export function render(el: HTMLElement, html: string, code: string): void {
  // ruleid: rig-js-html-from-variable
  el.innerHTML = html;
  // ruleid: rig-js-eval
  eval(code);
  // ok: rig-js-html-from-variable
  el.textContent = html;
}
