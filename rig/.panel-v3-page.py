# -*- coding: utf-8 -*-
"""The page half of the seven corrections.

1. the second address of a demo is a link, not grey text;
2. the language switch on the review page moves into the shared top bar (it was still the old button inside
   the tasks pane, so the two pages had two switches);
3. a room shows the **queue** it runs on and the model that actually answers it;
4. the day chart becomes a real chart (uPlot, served from this host) with a readout under the cursor;
5. rooms and the per-task table carry the start time and how long the work has been going;
6. every table that had a status word buried in another cell gets its own status column (demos, services,
   limits);
7. a denied model shows the reason taken from the file's comments and how old that decision is - a ban
   measured a month ago is visibly a month old.
"""
import io
import sys

PAGE = sys.argv[1] if len(sys.argv) > 1 else "rig/dash-page.html"
REVIEW = sys.argv[2] if len(sys.argv) > 2 else "devtools-stacks/host-scripts/review-server"

page = io.open(PAGE, encoding="utf-8").read()

# ---------------------------------------------------------------- 4. the chart
page = page.replace("<title>стенд</title>",
                    "<title>стенд</title>\n"
                    '<link rel="stylesheet" href="/static/uplot.min.css">\n'
                    '<script src="/static/uplot.min.js"></script>', 1)
page = page.replace("svg.spark{display:block;width:100%;height:64px;background:var(--panel);"
                    "border:1px solid var(--line);\n  border-radius:10px}",
                    "/* uPlot is served from this host, so the chart works with no way out of the network. */\n"
                    ".chart{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:6px}\n"
                    ".u-legend{font-size:12px;color:var(--dim)}\n"
                    ".u-legend .u-marker{width:9px;height:9px}\n"
                    ".u-tooltip{font-size:12px}", 1)

OLD_SPARK = page[page.index("function spark(points, pick, colour){"):page.index("async function drawRooms(){")]
NEW_SPARK = '''let chart = null;

// The chart is drawn by uPlot, which is vendored on this host: the sparkline before it could show a shape
// and nothing else - no hours, no values, nothing to compare. Hovering now reads out the hour under the
// cursor with both numbers.
function drawHistory(usageData){
  const points = usageData.history || [];
  const box = $('history');
  if(!points.length){ box.innerHTML = '<div class=sub>' + t('noData') + '</div>'; return; }
  if(typeof uPlot === 'undefined'){
    box.innerHTML = '<div class=sub>' + points.length + ' ' + t('history') + '</div>';
    return;
  }
  const stamps = points.map(p => Date.parse(p.hour.replace(' ', 'T') + ':00Z') / 1000);
  const calls = points.map(p => p.calls);
  const failed = points.map(p => p.failed);
  const tokens = points.map(p => Math.round((p.tok_in || 0) / 1e6 * 10) / 10);
  box.innerHTML = '<div id=chart class=chart></div>';
  const width = Math.max(320, box.clientWidth - 12);
  if(chart){ chart.destroy(); chart = null; }
  chart = new uPlot({
    width: width,
    height: 190,
    cursor: {y: false},
    legend: {live: true},
    scales: {x: {time: true}},
    axes: [
      {stroke: '#8b94a3', grid: {stroke: '#242a33'}, ticks: {stroke: '#242a33'}},
      {stroke: '#8b94a3', grid: {stroke: '#242a33'}, ticks: {stroke: '#242a33'}},
      {side: 1, stroke: '#8b94a3', grid: {show: false}, scale: 'M'},
    ],
    series: [
      {label: t('colUpdated')},
      {label: t('colCalls'), stroke: '#4c8dff', width: 1.6, fill: 'rgba(76,141,255,0.12)'},
      {label: t('colFailures'), stroke: '#ff9aa2', width: 1.6},
      {label: t('colPrompt') + ', M', stroke: '#7ee2a8', width: 1.2, scale: 'M', dash: [4, 3]},
    ],
  }, [stamps, calls, failed, tokens], $('chart'));
}

'''
page = page.replace(OLD_SPARK, NEW_SPARK, 1)
page = page.replace("  drawHistory(data);", "  drawHistory(data);", 1)

# ---------------------------------------------------------------- 1. the alternative address is a link
page = page.replace("""      (raised[name].url_alt ? " <span class=sub>" + esc(raised[name].url_alt) + '</span>' : '') +""",
                    """      (raised[name].url_alt ? " · <a href='" + esc(raised[name].url_alt) +
        "' target=_blank>" + esc(raised[name].url_alt.replace('http://', '')) + '</a>' : '') +""", 1)

# ---------------------------------------------------------------- 6. a status column for demos
page = page.replace("""  const up = Object.keys(raised).map(name => [
    '<td><code>' + esc(name) + "</code> <span class='pill run'>" + t('demoRaised') + '</span></td>',""",
                    """  const up = Object.keys(raised).map(name => [
    '<td><code>' + esc(name) + '</code></td>',
    "<td><span class='pill run'>" + t('demoRaised') + '</span></td>',""", 1)
page = page.replace("""  const rows = free.map(c => [
    '<td><code>' + esc(c.suggested) + '</code></td>',""",
                    """  const rows = free.map(c => [
    '<td><code>' + esc(c.suggested) + '</code></td>',
    '<td><span class=pill>' + t('demoIdle') + '</span></td>',""", 1)
page = page.replace("""    ? table([t('demoName'), t('demoWhere'), '', ''], up.concat(rows))""",
                    """    ? table([t('demoName'), t('colStatus'), t('demoWhere'), '', ''], up.concat(rows))""", 1)
page = page.replace('    demoAfterRaise: "адреса зʼявиться після підняття",',
                    '    demoAfterRaise: "адреса зʼявиться після підняття", demoIdle: "не піднято",', 1)
page = page.replace('    demoAfterRaise: "the address appears once it is up",',
                    '    demoAfterRaise: "the address appears once it is up", demoIdle: "not up",', 1)

# ---------------------------------------------------------------- 6. a status column for services
page = page.replace("""    return ["<td><code>" + esc(r.provider) + "</code>" +
              (extra.length ? " <span class=sub>" + esc(extra.join(" · ")) + "</span>" : "") + "</td>",""",
                    """    return ["<td><code>" + esc(r.provider) + "</code>" +
              (extra.length ? " <span class=sub>" + esc(extra.join(" · ")) + "</span>" : "") + "</td>",
            "<td><span class='pill " + (r.enabled === false ? "" : "run") + "'>" +
              (r.free === false ? t('paidLane') : t('freeLane')) + "</span></td>",""", 1)
page = page.replace("""    ? table([t("colService"), t("colCalls"), t("colFailures"), t("colCap"), t("colUsedShare"),
             t("colServedAs")], rows)""",
                    """    ? table([t("colService"), t("colStatus"), t("colCalls"), t("colFailures"), t("colCap"),
             t("colUsedShare"), t("colServedAs")], rows)""", 1)
page = page.replace('    countedByUs: "рахуємо самі — сервіс не публікує квоту", noCap: "без добової межі",',
                    '    countedByUs: "рахуємо самі — сервіс не публікує квоту", noCap: "без добової межі",\n'
                    '    paidLane: "платний", freeLane: "безкоштовний",', 1)
page = page.replace('    countedByUs: "counted by us - the service publishes no quota", noCap: "no daily ceiling",',
                    '    countedByUs: "counted by us - the service publishes no quota", noCap: "no daily ceiling",\n'
                    '    paidLane: "paid", freeLane: "free",', 1)

# ---------------------------------------------------------------- 6. a status column for limits
page = page.replace("""    return ["<td><code>" + esc(r.lane) + "</code> " +
              "<span class='pill " + (r.enabled ? "run" : "") + "'>" +
              (r.enabled ? t("paidOn") : t("paidOff")) + "</span></td>",""",
                    """    return ["<td><code>" + esc(r.lane) + "</code></td>",
            "<td><span class='pill " + (r.enabled ? "run" : "") + "'>" +
              (r.enabled ? t("paidOn") : t("paidOff")) + "</span></td>",""", 1)
page = page.replace("""    (rows.length ? table([t("colLane"), t("colKind"), t("colUsed"), t("colResets")], rows)""",
                    """    (rows.length ? table([t("colLane"), t("colStatus"), t("colKind"), t("colUsed"),
                          t("colResets")], rows)""", 1)

# ---------------------------------------------------------------- 3 & 5. queue, model, start, duration
page = page.replace("""    [t("colId"), t("colStatus"), t("colTask"), t("colModel"), t("colSteps"), t("colPrompt"),
     t("colAnswer"), t("colUpdated"), t("colOpen")],""",
                    """    [t("colId"), t("colStatus"), t("colTask"), t("colQueue"), t("colModel"), t("colSteps"),
     t("colPrompt"), t("colStarted"), t("colFor"), t("colUpdated"), t("colOpen")],""", 1)
page = page.replace("""      "<td><code>" + esc(r.model || t("none")) + "</code></td>",
      "<td class=num>" + num(r.events) + "</td>",
      "<td class=num>" + mtok(r.prompt_tokens) + "</td>",
      "<td class=num>" + num(r.completion_tokens) + "</td>",""",
                    """      "<td><code>" + esc(r.queue || t("none")) + "</code></td>",
      "<td><code>" + esc((r.model || t("none")).split("/").slice(-1)[0]) + "</code></td>",
      "<td class=num>" + num(r.events) + "</td>",
      "<td class=num>" + mtok(r.prompt_tokens) + "</td>",
      "<td class=num>" + at(r.created) + "</td>",
      "<td class=num>" + span(r.duration_s) + "</td>",""", 1)
page = page.replace("""const locale = () => (lang === "uk" ? "uk-UA" : "en-GB");""",
                    """const locale = () => (lang === "uk" ? "uk-UA" : "en-GB");
const at = stamp => stamp ? new Date(stamp).toLocaleTimeString(locale(), {hour: '2-digit', minute: '2-digit'})
                          : '—';
// How long the work has been going: minutes while it is short, hours once it is not.
const span = seconds => {
  if(seconds == null) return '—';
  if(seconds < 90) return seconds + ' s';
  if(seconds < 5400) return Math.round(seconds / 60) + (lang === 'uk' ? ' хв' : ' min');
  return (seconds / 3600).toFixed(1) + (lang === 'uk' ? ' год' : ' h');
};""", 1)
page = page.replace('    colTier: "рівень", colFirst: "перша модель", colChain: "черга далі",',
                    '    colTier: "рівень", colFirst: "перша модель", colChain: "черга далі",\n'
                    '    colQueue: "черга", colStarted: "початок", colFor: "триває",', 1)
page = page.replace('    colTier: "tier", colFirst: "first model", colChain: "queue behind it",',
                    '    colTier: "tier", colFirst: "first model", colChain: "queue behind it",\n'
                    '    colQueue: "queue", colStarted: "started", colFor: "running for",', 1)

# ---------------------------------------------------------------- 5. the per-task table gains time
page = page.replace("""    const row = byTask[key] || (byTask[key] = {rooms: 0, prompt: 0, answer: 0, steps: 0});
    row.rooms += 1; row.prompt += r.prompt_tokens || 0;
    row.answer += r.completion_tokens || 0; row.steps += r.events || 0;""",
                    """    const row = byTask[key] || (byTask[key] = {rooms: 0, prompt: 0, answer: 0, steps: 0,
                                             seconds: 0, first: null});
    row.rooms += 1; row.prompt += r.prompt_tokens || 0;
    row.answer += r.completion_tokens || 0; row.steps += r.events || 0;
    row.seconds += r.duration_s || 0;
    if(r.created && (!row.first || r.created < row.first)) row.first = r.created;""", 1)
page = page.replace("""    "<td class=num>" + mtok(byTask[key].prompt) + "</td>",
    "<td class=num>" + num(byTask[key].answer) + "</td>"]);""",
                    """    "<td class=num>" + mtok(byTask[key].prompt) + "</td>",
    "<td class=num>" + at(byTask[key].first) + "</td>",
    "<td class=num>" + span(byTask[key].seconds) + "</td>"]);""", 1)
page = page.replace("""    table([t("colTask"), t("rooms") === "Rooms" ? "rooms" : "кімнат", t("colSteps"), t("colPrompt"),
           t("colAnswer")], perTask);""",
                    """    table([t("colTask"), t("colRooms"), t("colSteps"), t("colPrompt"), t("colStarted"),
           t("colFor")], perTask);""", 1)
page = page.replace('    colQueue: "черга", colStarted: "початок", colFor: "триває",',
                    '    colQueue: "черга", colStarted: "початок", colFor: "триває", colRooms: "кімнат",', 1)
page = page.replace('    colQueue: "queue", colStarted: "started", colFor: "running for",',
                    '    colQueue: "queue", colStarted: "started", colFor: "running for", colRooms: "rooms",', 1)

# ---------------------------------------------------------------- 7. the age of a decision
page = page.replace("""  const deny = (data.deny || []).slice(0, 14).map(d =>
    "<tr><td><code>" + esc(d.model) + "</code></td><td>" + esc(d.reason || t("none")) +
    "</td><td>" + (d.tiers || []).map(x => "<span class=pill>" + esc(x) + "</span>").join(" ") +
    "</td></tr>").join("");""",
                    """  const deny = (data.deny || []).slice(0, 20).map(d => {
    // A ban nobody has re-checked in a fortnight is worth noticing: the model may be back, or gone.
    const stale = d.age_days != null && d.age_days >= 14;
    const age = d.age_days == null ? "<span class=sub>" + t("noDate") + "</span>"
      : "<span class='pill " + (stale ? "wait" : "") + "'>" + d.age_days + " " + t("daysOld") + "</span>";
    return "<tr><td><code>" + esc(d.model) + "</code></td><td>" + esc(d.reason || t("none")) +
      "</td><td>" + (d.tiers || []).map(x => "<span class=pill>" + esc(x) + "</span>").join(" ") +
      "</td><td class=num>" + age + "</td></tr>";
  }).join("");""", 1)
page = page.replace("""    "<table><tr><th>" + t("colDeny") + "</th><th>" + t("colReason") + "</th><th>" + t("colWhere") +
    "</th></tr>" + deny + "</table>";""",
                    """    "<table><tr><th>" + t("colDeny") + "</th><th>" + t("colReason") + "</th><th>" + t("colWhere") +
    "</th><th>" + t("colChecked") + "</th></tr>" + deny + "</table>";""", 1)
page = page.replace('    colDeny: "заборонено", colWhere: "де",',
                    '    colDeny: "заборонено", colWhere: "де", colChecked: "вирішено",\n'
                    '    daysOld: "дн", noDate: "без дати",', 1)
page = page.replace('    colDeny: "denied", colWhere: "where",',
                    '    colDeny: "denied", colWhere: "where", colChecked: "decided",\n'
                    '    daysOld: "d ago", noDate: "no date",', 1)

io.open(PAGE, "w", encoding="utf-8", newline="\n").write(page)
print("  page: chart, links, status columns, queue/model, times, decision age")

# ---------------------------------------------------------------- 2. one language switch, in the top bar
text = io.open(REVIEW, encoding="utf-8").read()
OLD_BUTTON = '      <button class=lang id=lang onclick=toggleLang()>EN</button>\n'
if OLD_BUTTON not in text:
    raise SystemExit("  [!!] the review page's language button is not where this patch expects it")
text = text.replace(OLD_BUTTON, "", 1)
text = text.replace("""<nav class=topbar><a href="/" class="on">рев'ю змін</a><a href="/dash" class="">стенд</a>""",
                    """<nav class=topbar><a href="/" class="on">рев'ю змін</a><a href="/dash" class="">стенд</a>""", 1)
text = text.replace('''<a class=out href="http://code.local" target="_blank">код</a></nav>''',
                    '''<a class=out href="http://code.local" target="_blank">код</a>'''
                    '''<button class=lang id=lang onclick=toggleLang()'''
                    ''' style="margin-left:6px;min-height:28px">EN</button></nav>''', 1)
io.open(REVIEW, "w", encoding="utf-8", newline="\n").write(text)
print("  review page: the language switch lives in the top bar")
