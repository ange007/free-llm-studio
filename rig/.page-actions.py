# -*- coding: utf-8 -*-
"""The page side of the two hands: a demos block, and a button on a room that is not running.

Written as a file rather than a heredoc: the JavaScript here is full of quotes, and the shell ate the last
attempt at line 135.
"""
import io

PATH = "rig/dash-page.html"
text = io.open(PATH, encoding="utf-8").read()

if "drawDemos" in text:
    raise SystemExit("  already patched")

# 1. a section for demos, before the queues
OLD_SECTION = """  <section>
    <h2 id=h-queues></h2>"""
NEW_SECTION = """  <section>
    <h2 id=h-demos></h2>
    <div id=demos><div class=sk style="width:50%"></div></div>
  </section>

  <section>
    <h2 id=h-queues></h2>"""
text = text.replace(OLD_SECTION, NEW_SECTION, 1)

# 2. dictionary
text = text.replace(
    '    services: "Сервіси за добу", servicesSub: "наш власний рахунок проти межі в політиці",',
    '    services: "Сервіси за добу", servicesSub: "наш власний рахунок проти межі в політиці",\n'
    '    demos: "Демо", demosSub: "піднімається на вимогу, джерела не чіпаються",\n'
    '    demoUp: "підняти", demoDown: "прибрати", demoOpen: "відкрити", demoRaised: "працює",\n'
    '    demoName: "назва", demoWhere: "звідки",\n'
    '    demoNone: "готових тек із index.html не знайшов", demoAsk: "Підняти демо {name} з {subdir}?",\n'
    '    demoAskDown: "Прибрати демо {name}?", demoDone: "готово: {url}", demoFail: "не вийшло: {e}",\n'
    '    roomRun: "продовжити", roomDelete: "видалити",\n'
    '    roomAskRun: "Продовжити кімнату {cid}?", roomAskDelete: "Видалити кімнату {cid} з сервера?",', 1)
text = text.replace(
    "    services: \"Services today\", servicesSub: \"our own count against the policy's ceiling\",",
    "    services: \"Services today\", servicesSub: \"our own count against the policy's ceiling\",\n"
    '    demos: "Demos", demosSub: "raised on demand, sources untouched",\n'
    '    demoUp: "raise", demoDown: "take down", demoOpen: "open", demoRaised: "up",\n'
    '    demoName: "name", demoWhere: "from",\n'
    '    demoNone: "no directory with an index.html found", demoAsk: "Raise demo {name} from {subdir}?",\n'
    '    demoAskDown: "Take demo {name} down?", demoDone: "done: {url}", demoFail: "failed: {e}",\n'
    '    roomRun: "continue", roomDelete: "delete",\n'
    '    roomAskRun: "Continue room {cid}?", roomAskDelete: "Delete room {cid} from the server?",', 1)
text = text.replace('                 "h-services": ["services", "servicesSub"]};',
                    '                 "h-services": ["services", "servicesSub"],\n'
                    '                 "h-demos": ["demos", "demosSub"]};', 1)

# 3. the translator takes placeholders, and a POST helper appears
text = text.replace("const t = key => (DICT[lang] && DICT[lang][key]) || DICT.uk[key] || key;",
                    "const t = (key, vars) => {\n"
                    "  let out = (DICT[lang] && DICT[lang][key]) || DICT.uk[key] || key;\n"
                    "  if(vars) for(const k in vars) out = out.split('{' + k + '}').join(vars[k]);\n"
                    "  return out;\n"
                    "};", 1)
text = text.replace("async function get(url){",
                    "const post = (url, body) => fetch(url, {method: 'POST', body: JSON.stringify(body)})\n"
                    "  .then(r => r.json());\n"
                    "\n"
                    "async function get(url){", 1)

# 4. the demos block
DEMOS = """async function drawDemos(){
  const data = await get('/api/dash/demos');
  const raised = data.raised || {};
  const up = Object.keys(raised).map(name => [
    '<td><code>' + esc(name) + "</code> <span class='pill run'>" + t('demoRaised') + '</span></td>',
    '<td><code>' + esc(raised[name].subdir) + '</code></td>',
    "<td><a href='" + esc(raised[name].url) + "' target=_blank>" + t('demoOpen') + '</a></td>',
    "<td><button class='pill btn' data-down='" + esc(name) + "'>" + t('demoDown') + '</button></td>']);
  const free = (data.candidates || []).filter(c =>
    !Object.keys(raised).some(name => raised[name].subdir === c.subdir));
  const rows = free.map(c => [
    '<td><code>' + esc(c.suggested) + '</code></td>',
    '<td><code>' + esc(c.subdir) + '</code></td>',
    '<td class=sub>&mdash;</td>',
    "<td><button class='pill btn' data-up='" + esc(c.subdir) + "' data-name='" + esc(c.suggested) +
      "'>" + t('demoUp') + '</button></td>']);
  $('demos').innerHTML = (up.length + rows.length)
    ? table([t('demoName'), t('demoWhere'), '', ''], up.concat(rows))
    : '<div class=sub>' + t('demoNone') + '</div>';

  document.querySelectorAll('#demos [data-up]').forEach(el => {
    el.onclick = async () => {
      const name = el.dataset.name, subdir = el.dataset.up;
      if(!confirm(t('demoAsk', {name: name, subdir: subdir}))) return;
      el.textContent = '…';
      const answer = await post('/api/dash/demo',
                                {action: 'up', name: name, subdir: subdir, kind: 'static'});
      alert(answer.ok ? t('demoDone', {url: 'http://' + name + '.now'})
                      : t('demoFail', {e: answer.error || (answer.output || '').slice(0, 200)}));
      drawDemos();
    };
  });
  document.querySelectorAll('#demos [data-down]').forEach(el => {
    el.onclick = async () => {
      const name = el.dataset.down;
      if(!confirm(t('demoAskDown', {name: name}))) return;
      el.textContent = '…';
      const answer = await post('/api/dash/demo', {action: 'down', name: name});
      if(!answer.ok) alert(t('demoFail', {e: answer.error || (answer.output || '').slice(0, 200)}));
      drawDemos();
    };
  });
}

let queuesAll = localStorage.getItem("dashQueuesAll") === "1";"""
text = text.replace('let queuesAll = localStorage.getItem("dashQueuesAll") === "1";', DEMOS, 1)

# 5. room buttons in the last column
OLD_CELL = ('      "<td>" + (r.canvas_url ? "<a href=\'" + r.canvas_url + "\' target=_blank>" + t("canvas")'
            ' + "</a>" : "") +\n'
            '        (r.topic_url ? " · <a href=\'" + r.topic_url + "\' target=_blank>" + t("topic")'
            ' + "</a>" : "") + "</td>",')
NEW_CELL = ('      "<td>" + (r.canvas_url ? "<a href=\'" + r.canvas_url + "\' target=_blank>" + t("canvas")'
            ' + "</a>" : "") +\n'
            '        (r.topic_url ? " · <a href=\'" + r.topic_url + "\' target=_blank>" + t("topic")'
            ' + "</a>" : "") +\n'
            '        (r.status === "running" ? "" :\n'
            '          " · <button class=\'pill btn\' data-run=\'" + r.cid + "\'>" + t("roomRun")'
            ' + "</button>") +\n'
            '        " · <button class=\'pill btn\' data-del=\'" + r.cid + "\'>" + t("roomDelete")'
            ' + "</button></td>",')
if OLD_CELL not in text:
    raise SystemExit("  [!!] the room link cell is not what this patch expects")
text = text.replace(OLD_CELL, NEW_CELL, 1)

BUTTONS = """  document.querySelectorAll('#rooms [data-run]').forEach(el => {
    el.onclick = async () => {
      const cid = el.dataset.run;
      if(!confirm(t('roomAskRun', {cid: cid.slice(0, 8)}))) return;
      el.textContent = '…';
      const answer = await post('/api/dash/room', {action: 'run', cid: cid});
      if(!answer.ok) alert(t('demoFail', {e: answer.error}));
      boot();
    };
  });
  document.querySelectorAll('#rooms [data-del]').forEach(el => {
    el.onclick = async () => {
      const cid = el.dataset.del;
      if(!confirm(t('roomAskDelete', {cid: cid.slice(0, 8)}))) return;
      el.textContent = '…';
      const answer = await post('/api/dash/room', {action: 'delete', cid: cid});
      if(!answer.ok) alert(t('demoFail', {e: answer.error}));
      boot();
    };
  });

  // Cost per task"""
text = text.replace("  // Cost per task", BUTTONS, 1)

text = text.replace("  drawQueues().catch(e => { $(\"queues\").innerHTML = \"<div class=err>\" + esc(e)"
                    " + \"</div>\"; });",
                    "  drawQueues().catch(e => { $(\"queues\").innerHTML = \"<div class=err>\" + esc(e)"
                    " + \"</div>\"; });\n"
                    "  drawDemos().catch(e => { $(\"demos\").innerHTML = \"<div class=err>\" + esc(e)"
                    " + \"</div>\"; });", 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  page: demos block, room buttons, POST helper, placeholders in t()")
