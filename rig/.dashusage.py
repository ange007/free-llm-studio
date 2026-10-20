# -*- coding: utf-8 -*-
"""Render the usage snapshot the way it is actually shaped: two windows, per alias and per deployment.

The first version of the page expected `/spend/logs` output (a model -> spend map). The snapshot the gateway
writes carries what a dashboard about routing actually needs: for the last hour and the last day, per alias
and per served model - calls, failures, average latency, tokens in and out, spend.
"""
import io
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/dash-server"
text = io.open(PATH, encoding="utf-8").read()

OLD = '''async function drawUsage(){
  const data = await get("/api/usage");
  if(data.error && !data.models.length){
    $("usage").innerHTML = "<div class=err>" + esc(data.error) + "</div>";
    return data;
  }
  const rows = data.models.map(m => [
    "<td><code>" + esc(m.model) + "</code></td>",
    "<td class=num>$" + m.spend.toFixed(4) + "</td>"]);
  $("usage").innerHTML =
    "<div class=sub style='margin-bottom:8px'>запитів: " + num(data.totals.requests) +
    " · токенів: " + num(data.totals.tokens) + "</div>" +
    (rows.length ? table(["модель", "витрати"], rows) : "<div class=sub>витрат немає</div>");
  return data;
}'''

NEW = '''let usageWindow = localStorage.getItem("dashWindow") || "hour";

function usageRows(rows){
  return rows.slice(0, 24).map(r => {
    const bad = r.failed && r.calls ? Math.round(100 * r.failed / r.calls) : 0;
    const failCell = r.failed
      ? "<td class=num><span class='pill " + (bad >= 50 ? "err" : "wait") + "'>" + r.failed +
        " (" + bad + "%)</span></td>"
      : "<td class=num>—</td>";
    return ["<td><code>" + esc(r.alias) + "</code></td>",
            "<td><code>" + esc(r.served) + "</code></td>",
            "<td class=num>" + num(r.calls) + "</td>",
            failCell,
            "<td class=num>" + (r.avg_s ? r.avg_s.toFixed(1) + "s" : "—") + "</td>",
            "<td class=num>" + mtok(r.tok_in) + "</td>",
            "<td class=num>" + num(r.tok_out) + "</td>",
            "<td class=num>" + (r.spend ? "$" + r.spend.toFixed(4) : "—") + "</td>"];
  });
}

async function drawUsage(){
  const data = await get("/api/usage");
  if(data.error && !(data.hour || data.day)){
    $("usage").innerHTML = "<div class=err>" + esc(data.error) + "</div>";
    return data;
  }
  const win = data[usageWindow] || {rows: [], totals: {}};
  const totals = win.totals || {};
  const other = usageWindow === "hour" ? "day" : "hour";
  const label = usageWindow === "hour" ? "за годину" : "за добу";
  const switcher = "<button class=pill id=win-switch style='cursor:pointer'>" +
                   (other === "hour" ? "показати годину" : "показати добу") + "</button>";
  const failShare = totals.calls ? Math.round(100 * (totals.failed || 0) / totals.calls) : 0;
  $("usage").innerHTML =
    "<div class=sub style='margin-bottom:8px'>" + label + ": " + num(totals.calls) + " викликів · " +
    "відмов " + num(totals.failed) + " (" + failShare + "%) · " +
    mtok(totals.tok_in) + " промпту · " + num(totals.tok_out) + " відповіді · $" +
    (totals.spend || 0).toFixed(4) + " · знімок " +
    (data.age_minutes == null ? "?" : data.age_minutes + " хв тому") + " &nbsp; " + switcher + "</div>" +
    (win.rows.length
      ? table(["рівень", "модель, що відповіла", "викликів", "відмов", "сер. час", "промпт", "відповідь",
               "витрати"], usageRows(win.rows))
      : "<div class=sub>у цьому вікні викликів немає</div>");
  const button = $("win-switch");
  if(button) button.onclick = () => {
    usageWindow = other;
    localStorage.setItem("dashWindow", usageWindow);
    drawUsage();
  };
  return data;
}'''

if OLD not in text:
    raise SystemExit("  [!!] drawUsage is not what this patch expects")
text = text.replace(OLD, NEW, 1)

# The card row asked `/spend/logs` for a request count; the snapshot carries it per window.
text = text.replace(
    '  const usageData = results[4].status === "fulfilled" ? results[4].value : {totals: {}};',
    '  const usageData = results[4].status === "fulfilled" ? results[4].value : {};', 1)
text = text.replace(
    '    "<div class=card><b>" + num((usageData.totals || {}).requests) + "</b><span>запитів через шлюз</span></div>";',
    '    "<div class=card><b>" + num(((usageData.day || {}).totals || {}).calls) +\n'
    '      "</b><span>викликів шлюзу за добу</span></div>" +\n'
    '    "<div class=card><b>" + num(((usageData.day || {}).totals || {}).failed) +\n'
    '      "</b><span>з них відмов</span></div>";', 1)
text = text.replace("* **usage** - the gateway's `/spend/logs` and `/global/activity` for the last day, live over HTTP.",
                    "* **usage** - a snapshot the gateway writes for itself (`model-usage-json`, per alias and per\n"
                    "  deployment, one hour and one day) and `litellm-usage-push` carries here every fifteen minutes.\n"
                    "  Not live, and the page says how old it is: the spend log is a database bound to localhost on the\n"
                    "  gateway, and `/spend/logs` needs the master key, which does not leave that host.", 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  usage section rewritten for the snapshot (%d lines)" % len(text.splitlines()))
