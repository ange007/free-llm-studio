/* One script for the four panel pages: the dictionary mechanism, the escapes, the top bar, the theme, the
 * tables, and the two dialogs the browser used to draw.
 *
 * Every page had its own copy of all of this and they had drifted: `esc` escaped quotes on two pages and
 * not on the other two, `num` grouped digits with a space on two and with the locale's separator on the
 * others, and `t()` took substitution variables everywhere except on /providers - where a string with a
 * `{name}` in it would have been printed with the braces.
 *
 * These are deliberately globals, not a namespace: the pages are classic scripts sharing one global scope,
 * so a page must not re-declare any name defined here.
 */

const $ = id => document.getElementById(id);

// Both kinds of quote: this is interpolated into attributes as often as into text, and the pages write
// attributes with either. The apostrophe is not optional - a registry note reading "somebody else's
// routing" closed a single-quoted `title` early and swallowed the pill after it.
const esc = value => String(value === undefined || value === null ? "" : value)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
  .replace(/"/g, "&quot;").replace(/'/g, "&#39;");

// ---------------------------------------------------------------- language
//
// The base dictionary holds only what this file uses. Each page adds its own with addDict() and wins on a
// shared key, so no page's wording changed when its dictionary stopped being its own mechanism.
const DICT = {
  uk: {
    navReview: "рев'ю змін", navDash: "стенд", navProviders: "провайдери",
    navSettings: "налаштування", navCanvas: "канва", navCode: "код",
    filter: "фільтр", nothingMatched: "нічого не підійшло",
    emptyNothing: "нічого немає — джерело відповіло, але порожнім",
    emptyUnmeasured: "ще не заміряно — інструмент тут ще нічого не писав",
    emptyStale: "джерело застаріле", staleAge: "оновлено {n} тому",
    chipMore: "ще {n}",
    // The gateway measures four states and writes them to providers-state.json. Both pages that show a
    // provider's status read them from here, because they used to disagree: /dash called `cerebras` and
    // `llm7` "працює" while /providers called them "помилка", and `lmstudio` "не додано" against
    // "чекає" - four of the forty-nine on the morning this was measured.
    state_working: "працює", state_failing: "помилка", state_waiting: "чекає",
    state_not_added: "не додано",
    tags: "мітки", access: "доступ", clearChips: "зняти",
    cancel: "скасувати", ok: "далі", confirmTitle: "Підтвердь",
    none: "—", noData: "даних немає",
    uMin: " хв", uHour: " год", uDay: " дн",
  },
  en: {
    navReview: "review changes", navDash: "dashboard", navProviders: "providers",
    navSettings: "settings", navCanvas: "canvas", navCode: "code",
    filter: "filter", nothingMatched: "nothing matched",
    emptyNothing: "nothing to show - the source answered, with nothing in it",
    emptyUnmeasured: "not measured yet - nothing has been written here",
    emptyStale: "the source is stale", staleAge: "read {n} ago",
    chipMore: "{n} more",
    state_working: "in use", state_failing: "failing", state_waiting: "waiting",
    state_not_added: "not added",
    tags: "tags", access: "access", clearChips: "clear",
    cancel: "cancel", ok: "go ahead", confirmTitle: "Confirm",
    none: "—", noData: "no data",
    uMin: " min", uHour: " h", uDay: " d",
  },
};

function addDict(extra){
  for(const code in extra){
    DICT[code] = DICT[code] || {};
    for(const key in extra[code]) DICT[code][key] = extra[code][key];
  }
}

let lang = localStorage.getItem("reviewLang") || "uk";

const t = (key, vars) => {
  let out = (DICT[lang] && DICT[lang][key] !== undefined) ? DICT[lang][key] : DICT.uk[key];
  if(out === undefined) return key;
  if(vars) for(const name in vars) out = String(out).split("{" + name + "}").join(vars[name]);
  return out;
};

const locale = () => (lang === "uk" ? "uk-UA" : "en-GB");

// A number, or the thing that was passed if it is not one: the two pages that used a regex on the string
// printed "NaN" for anything unparseable, and the one that used toLocaleString printed it too.
const num = value => {
  if(value === undefined || value === null) return "—";
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString(locale()) : String(value);
};
const mtok = value => (value ? (value / 1e6).toFixed(1) + "M" : "—");
const at = stamp => stamp
  ? new Date(stamp).toLocaleTimeString(locale(), {hour: "2-digit", minute: "2-digit"})
  : "—";
// How long the work has been going: seconds while it is short, minutes, then hours.
const span = seconds => {
  if(seconds === undefined || seconds === null) return "—";
  if(seconds < 90) return seconds + " s";
  if(seconds < 5400) return Math.round(seconds / 60) + t("uMin");
  return (seconds / 3600).toFixed(1) + t("uHour");
};

async function get(url){
  const answer = await fetch(url);
  if(!answer.ok) throw new Error(answer.status + " " + url);
  return answer.json();
}
// The token the page was served with. An audit measured what its absence cost: every write was a CORS
// simple request, so any page the operator visited could drive `remove` for all 49 providers. The header
// is the other half - a cross-origin page cannot set one without a preflight this server never answers.
const PANEL_TOKEN = (document.querySelector("meta[name=panel-token]") || {content: ""}).content;
const post = (url, body) => fetch(url, {
  method: "POST",
  headers: {"Content-Type": "application/json", "X-Panel-Token": PANEL_TOKEN},
  body: JSON.stringify(body),
}).then(answer => answer.json());

// ---------------------------------------------------------------- appearance
//
// The keys are the ones the settings page writes: `dash.theme` and `dash.density` in localStorage. Three
// pages carried a copy of this function and the fourth had none, which is how the review page stayed dark
// after the theme setting shipped.
const LOCAL_PREFIX = "dash.";

function applyAppearance(){
  const theme = localStorage.getItem(LOCAL_PREFIX + "theme") || "dark";
  const dark = theme === "dark" || (theme === "system" && window.matchMedia &&
    window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.documentElement.dataset.density = localStorage.getItem(LOCAL_PREFIX + "density") ||
    "comfortable";
}

function refreshSeconds(){
  const raw = localStorage.getItem(LOCAL_PREFIX + "refresh");
  const value = raw === null ? 60 : Number(raw);
  return Number.isFinite(value) ? value : 60;
}

// ---------------------------------------------------------------- the top bar
//
// Rendered rather than written out four times: the settings and providers pages were missing the two
// outside links, and every page had its own copy of which tab was current.
const NAV = [["/", "navReview"], ["/dash", "navDash"], ["/providers", "navProviders"],
             ["/settings", "navSettings"]];
const OUT = [["http://canvas.local/canvas/", "navCanvas"], ["http://code.local", "navCode"]];

function drawTopbar(){
  const bar = $("topbar");
  if(!bar) return;
  const here = location.pathname.replace(/\/+$/, "") || "/";
  bar.innerHTML =
    NAV.map(item => "<a href=\"" + item[0] + "\"" + (item[0] === here ? " class=on" : "") + ">" +
      esc(t(item[1])) + "</a>").join("") +
    "<span class=gap></span>" +
    OUT.map(item => "<a class=out href=\"" + item[0] + "\" target=_blank>" + esc(t(item[1])) +
      "</a>").join("") +
    "<button id=lang type=button title=\"uk / en\">" + (lang === "uk" ? "EN" : "UK") + "</button>";
  $("lang").onclick = toggleLang;
}

// A page that has more to redraw than its top bar declares onLang().
function toggleLang(){
  lang = lang === "uk" ? "en" : "uk";
  localStorage.setItem("reviewLang", lang);
  document.documentElement.lang = lang;
  drawTopbar();
  if(typeof onLang === "function") onLang();
}

// ---------------------------------------------------------------- toast and confirm
//
// What replaced alert(): the server's own message, on screen, selectable, and for a failure it stays
// twelve seconds rather than two - an error nobody can quote is an error nobody can act on.
function toast(text, kind){
  let box = $("toast");
  if(!box){
    box = document.createElement("div");
    box.id = "toast";
    document.body.appendChild(box);
  }
  box.className = kind ? kind : "";
  box.textContent = String(text === undefined || text === null ? "" : text);
  box.classList.add("show");
  clearTimeout(box.hideTimer);
  box.hideTimer = setTimeout(() => box.classList.remove("show"), kind === "bad" ? 12000 : 2600);
  box.onclick = () => box.classList.remove("show");
}

// What replaced confirm(): the action as the button's own label and the thing it will happen to, quoted.
// `confirm("Delete room 8f21ac3b? ...")` said all of it in one line of prose with an OK button.
function ask(spec){
  return new Promise(resolve => {
    const box = document.createElement("dialog");
    box.className = "ask";
    box.innerHTML = "<form class=in method=dialog>" +
      "<h3>" + esc(spec.action || t("confirmTitle")) + "</h3>" +
      "<p class=what>" +
        (spec.target ? "<span class=target>" + esc(spec.target) + "</span> " : "") +
        esc(spec.what || "") + "</p>" +
      "<div class=acts>" +
        "<button type=submit value=no>" + esc(t("cancel")) + "</button>" +
        "<button type=submit value=yes class=" + (spec.danger ? "danger" : "go") + ">" +
          esc(spec.action || t("ok")) + "</button>" +
      "</div></form>";
    box.addEventListener("close", () => {
      const said = box.returnValue;
      box.remove();
      resolve(said === "yes");
    }, {once: true});
    document.body.appendChild(box);
    box.showModal();
    // A destructive action does not get the focused button: Enter on a dialog you did not read should
    // not delete a room.
    const first = box.querySelector(spec.danger ? "button[value=no]" : "button.go");
    if(first) first.focus();
  });
}

// ---------------------------------------------------------------- tables
//
// `keys` names the two columns worth reading on a phone; every other cell is labelled with its header so
// it can fold onto a second line. `name` is what the sort and the filter are called in the URL.
function table(head, rows, opts){
  const spec = opts || {};
  const keys = spec.keys || [0, 1];
  const label = text => String(text === undefined || text === null ? "" : text)
    .replace(/<[^>]*>/g, "").trim();
  const cells = row => row.map((cell, index) => {
    const extra = keys.indexOf(index) >= 0
      ? " data-k=1"
      : " data-h=\"" + esc(label(head[index])) + "\"";
    return String(cell).replace(/^<td/, "<td" + extra);
  }).join("");
  return "<table class=rt" + (spec.name ? " data-name=\"" + esc(spec.name) + "\"" : "") + ">" +
    "<thead><tr>" + head.map(cell => "<th>" + cell + "</th>").join("") + "</tr></thead>" +
    "<tbody>" + rows.map(row => "<tr>" + cells(row) + "</tr>").join("") + "</tbody></table>";
}

// Ten rows fit on a screen; a filter box over fewer is furniture. Above that it is the only way to find
// the one row you came for - which is why twenty open tasks were being read line by line.
const MIN_FILTER_ROWS = 11;

const urlNow = () => new URLSearchParams(location.search);

// The state a view is made of goes in the URL so the view can be sent to somebody: nothing on the panel
// was linkable, and "the rooms table, sorted by what is broken" had to be described in words.
function urlPut(name, value){
  const params = urlNow();
  if(value === null || value === "") params.delete(name); else params.set(name, value);
  const query = params.toString();
  history.replaceState(null, "", location.pathname + (query ? "?" + query : "") + location.hash);
}

// An empty block used to say "даних немає" whichever of three different things had happened, and they
// want different actions: nothing happened, nobody has measured yet, or what we are reading is old. The
// lanes block was the first to distinguish them ("not measured yet") and it is the only one that did.
function emptyNote(kind, detail){
  const words = {nothing: t("emptyNothing"), unmeasured: t("emptyUnmeasured"),
                 stale: t("emptyStale")};
  return "<div class=sub>" + esc(words[kind] || words.nothing) +
         (detail ? " \u2014 " + esc(detail) : "") + "</div>";
}

// How old is too old, taken from the judgement this page already makes elsewhere: the health block
// calls the usage snapshot old past 45 minutes and the config mirror old past 60.
const STALE_SNAPSHOT_MINUTES = 45;
const STALE_MIRROR_MINUTES = 60;
// The words for an age, so a stale note says how stale.
const agedFor = minutes => minutes == null ? ""
  : (minutes < 90 ? Math.round(minutes) + t("uMin")
                  : (minutes / 60).toFixed(1) + t("uHour"));

// A model name without its provider is half the fact, and the half that is missing is the one that
// decides what to do about it: `nemotron-3-super-120b-a12b` is served by three of the providers we
// route to, with different allowances, different rates and different reliability. Measured on the lanes
// block - the row was handed `nvidia_nim/nvidia/nemotron-3-super-120b-a12b` and printed the last path
// element on its own, so the screen could not say which of the three had answered.
//
// Which account pays is a lookup, not a guess. `/api/dash/accounts` carries three maps built from the
// registry, the measured `served_as`, health.json and the catalogue; see `dash_accounts` for how each is
// derived. Loaded once per page and cached, because `splitRoute` below is synchronous.
let ACCOUNTS = null;
async function loadAccounts(){
  if(ACCOUNTS !== null) return ACCOUNTS;
  try { ACCOUNTS = await get("/api/dash/accounts"); }
  // A missing map must not cost the page a table: without it every route simply names no provider,
  // which is the same honest blank the unresolvable ones get.
  catch(error){ ACCOUNTS = {prefixes: {}, models: {}, shared: {}, baskets: []}; }
  ACCOUNTS.isBasket = {};
  (ACCOUNTS.baskets || []).forEach(name => { ACCOUNTS.isBasket[name] = true; });
  return ACCOUNTS;
}

const splitRoute = route => {
  const said = String(route === undefined || route === null ? "" : route).trim();
  if(!said || said === "\u2014") return {provider: "", model: ""};
  const cut = said.indexOf("/");
  if(cut < 0) return {provider: "", model: said};
  const map = ACCOUNTS || {};
  const head = said.slice(0, cut), tail = said.slice(cut + 1);

  // 1. The whole string is a model id, and exactly one basket serves it. This is the case that used to
  //    print a vendor namespace: `nvidia/nemotron-3-super-120b-a12b` carries no account prefix at all,
  //    and the catalogue attributes it to `nim`. It is tried first on purpose - `openai/gpt-oss-120b` is
  //    a model id served by `groq`, and reading `openai` as the prefix would have named the wrong purse.
  const whole = (map.models || {})[said];
  if(whole) return {provider: whole, model: said};

  // 2. The leading segment is a LiteLLM prefix that belongs to one account. Name the account, not the
  //    prefix: `gemini/` bills `google`, `nvidia_nim/` bills `nim`, `ollama_chat/` bills `ollama`.
  const account = (map.prefixes || {})[head];
  const shared = (map.shared || {})[head];
  if(account && !shared) return {provider: account, model: tail};

  // 3. A prefix twenty registry entries share - `openai/` - names no account by itself. The catalogue is
  //    the only thing that can, so ask it about the model on its own before giving up.
  if(account || shared){
    const byModel = (map.models || {})[tail];
    if(byModel) return {provider: byModel, model: tail};
    return {provider: "", model: said};
  }

  // 4. Already an account name, which is what the routes table hands over (`basket + "/" + model`).
  if((map.isBasket || {})[head]) return {provider: head, model: tail};

  // 5. Nothing here identifies who pays. Print the whole id and claim nothing - naming the model's own
  //    vendor namespace as the provider is the bug this replaces, and a blank cannot mislead.
  return {provider: "", model: said};
};

// The provider as its own element rather than a prefix inside the name: a route can be long, and the
// answer to truncating the middle is to let the name wrap under a pill that never does. The whole route
// is on the title of both, because the pill is short on purpose.
function modelCell(route){
  const part = splitRoute(route);
  if(!part.model) return "<span class=sub>\u2014</span>";
  const whole = esc(route);
  return (part.provider
      ? "<span class='pill route' title=\"" + whole + "\">" + esc(part.provider) + "</span> "
      : "") +
    "<code title=\"" + whole + "\">" + esc(part.model) + "</code>";
}

// Just the provider, for a place where the model is already named by something else - a chain step is
// its alias, and what a reader wants beside it is who serves it.
function routeProvider(route){
  const part = splitRoute(route);
  return part.provider
    ? "<span class='pill route' title=\"" + esc(route) + "\">" + esc(part.provider) + "</span>"
    : "<span class=sub>?</span>";
}

// One filter for the whole panel. There were two: this one for a table's rows and a second copy on
// /providers for its cards, with the same debounce, the same count and the same empty state written
// twice. `rows()` says what can be hidden, `text()` says what a query is matched against, and `also()`
// lets a caller add a condition of its own - which is how the tag chips and the text box end up being
// one filter rather than two that fight over `style.display`.
function makeFilter(bar, key, rows, text, opts){
  const spec = opts || {};
  const extra = spec.also || (() => true);
  bar.className = "tbar";
  bar.innerHTML = "<input type=search spellcheck=false aria-label=\"" + esc(t("filter")) +
    "\" placeholder=\"" + esc(t("filter")) + "\"><span class=count></span><span class=none></span>";
  const input = bar.querySelector("input");
  if(spec.id) input.id = spec.id;
  input.value = urlNow().get(key) || "";

  const apply = () => {
    const wanted = String(input.value).trim().toLowerCase();
    const all = rows();
    let shown = 0;
    all.forEach(row => {
      const hit = extra(row) && (!wanted || text(row).indexOf(wanted) >= 0);
      row.style.display = hit ? "" : "none";
      if(hit) shown += 1;
    });
    bar.querySelector(".count").textContent = (wanted || shown !== all.length)
      ? shown + " / " + all.length : String(all.length);
    bar.querySelector(".none").textContent = shown ? "" : t("nothingMatched");
    if(spec.after) spec.after(shown, all.length, wanted);
    return shown;
  };

  let timer = null;
  // Filtering happens on the keystroke; the URL is rewritten once the typing stops, so a search leaves
  // one entry in the address bar rather than one per letter.
  input.oninput = () => {
    apply();
    clearTimeout(timer);
    timer = setTimeout(() => urlPut(key, input.value.trim()), 400);
  };
  return apply;
}

// A provider's status, from the gateway's own measurement. `seen` means "the snapshot has an allowance
// row for it today", which is traffic and not health: it read as "працює" for a provider whose last call
// was a refusal.
const STATE_LOOK = {working: "run", failing: "err", waiting: "wait", not_added: ""};
const providerState = row => row.state || (row.seen ? "working" : "not_added");
const providerPill = row => {
  const state = providerState(row);
  return "<span class='pill " + (STATE_LOOK[state] || "") + "'>" + esc(t("state_" + state)) +
         "</span>";
};

// What a provider costs, which is a different question from what it speaks. `free` was one boolean for
// five different answers and wrong on two providers; `access` comes from the registry. Until the registry
// carries it, the boolean is still what there is.
// The registry says which of its values is green and which is amber; the panel only translates that
// into the pill it already has. There were six values against a specification of five, which is reason
// enough not to keep a second list of them here.
const COLOUR_PILL = {good: "run", warn: "wait", bad: "err"};
const accessLook = (map, value) => COLOUR_PILL[(((map || {})[value] || {}).colour)] || "";
// Measured: 49 of 49 registry entries carry `access`. A row without it is not free, it is unmeasured -
// and `unknown` is the registry's own word for that, so the `free` boolean is not consulted at all.
const accessOf = row => row.access || "unknown";

// The registry's own wording for a slug, in the reader's language. The last resort is the slug itself:
// a tag the registry has not described yet should appear as it is rather than as a blank chip.
function registryLabel(map, key, fallback){
  const spec = (map || {})[key] || {};
  const said = lang === "uk" ? spec.uk : spec.en;
  return said || fallback || key;
}
const accessLabel = (map, value) => registryLabel(map, value, t("access_" + value));
// The registry's one-line explanation of a slug, for a title attribute. Reading the label here instead
// is what put "безкоштовний тариф" in the tooltip of a chip already labelled "безкоштовний тариф".
const registryNote = (map, key) => String(((map || {})[key] || {}).note || "");

// A row of chips that filters something. Multi-select, remembered in the URL beside the group state and
// the text query, and every chip carries the count it would leave behind - a chip that would leave
// nothing is dimmed rather than hidden, because a filter that silently drops its own options cannot be
// told apart from one that is broken.
function chipRow(bar, key, chips, opts){
  const spec = opts || {};
  const chosen = () => new Set(String(urlNow().get(key) || "").split(",").filter(Boolean));
  // Thirteen tags is eight lines and 250px on a 390px screen - measured. Past the limit the rest fold
  // behind a count, and anything selected stays visible however far down the list it is, because a
  // filter that hides its own selection cannot be read at all.
  //
  // The limit is smaller where there is less room: eight of these labels still wrapped to five lines
  // and 154px on a phone, because a tag reads "треба увімкнути оплату" rather than "billing".
  const CHIP_LIMIT = (window.matchMedia && window.matchMedia("(max-width:640px)").matches) ? 5 : 8;
  const draw = () => {
    const on = chosen();
    const all = bar.dataset.all === "1" || chips.length <= CHIP_LIMIT;
    const visible = all ? chips
      : chips.filter((chip, index) => index < CHIP_LIMIT || on.has(chip.value));
    const folded = chips.length - visible.length;
    bar.innerHTML = (spec.lead ? "<span class=lead>" + esc(spec.lead) + "</span>" : "") +
      visible.map(chip => {
      const left = spec.count ? spec.count(chip.value, on) : null;
      return "<button type=button class='fchip" + (on.has(chip.value) ? " on" : "") +
        (left === 0 ? " none" : "") + "' data-chip=\"" + esc(chip.value) + "\"" +
        " aria-pressed=" + (on.has(chip.value) ? "true" : "false") +
        (chip.note ? " title=\"" + esc(chip.note) + "\"" : "") + ">" + esc(chip.label) +
        (left === null ? "" : " <i>" + left + "</i>") + "</button>";
      }).join("") +
      (folded > 0 ? "<button type=button class=fchip data-chip-more=1>" +
        esc(t("chipMore", {n: folded})) + "</button>" : "") +
      // A way back out that does not need the reader to remember which chips they pressed.
      (on.size ? "<button type=button class=fchip data-chip-clear=1>" + esc(t("clearChips")) +
        "</button>" : "");
    const more = bar.querySelector("[data-chip-more]");
    if(more) more.onclick = () => { bar.dataset.all = "1"; draw(); };
    const off = bar.querySelector("[data-chip-clear]");
    if(off) off.onclick = () => {
      urlPut(key, "");
      draw();
      if(spec.onChange) spec.onChange();
    };
    bar.querySelectorAll("[data-chip]").forEach(button => {
      button.onclick = () => {
        const now = chosen();
        const value = button.dataset.chip;
        if(now.has(value)) now.delete(value); else now.add(value);
        urlPut(key, Array.from(now).join(","));
        draw();
        if(spec.onChange) spec.onChange();
      };
    });
  };
  draw();
  return {chosen: chosen, draw: draw};
}

// "1 234", "12%", "$0.0031", "3.4M" and "12 s" all read as numbers, so they have to sort as numbers.
function asNumber(text){
  const cleaned = String(text).replace(/[\s,]/g, "").replace(/[%$]/g, "");
  const scale = /m$/i.test(cleaned) ? 1e6 : (/k$/i.test(cleaned) ? 1e3 : 1);
  const value = parseFloat(cleaned);
  return Number.isFinite(value) ? value * scale : null;
}

const cellText = (row, index) => (row.cells[index] ? row.cells[index].textContent : "").trim();

function sortable(node, name){
  if(!node || node.dataset.wired || !node.tBodies[0]) return;
  node.dataset.wired = "1";
  const body = node.tBodies[0];
  const rows = Array.prototype.slice.call(body.rows);
  const heads = Array.prototype.slice.call(node.tHead ? node.tHead.rows[0].cells : []);
  const sortKey = "s." + name;
  const filterKey = "q." + name;
  let runFilter = null;

  const sort = () => {
    const want = String(urlNow().get(sortKey) || "").split(":");
    const column = want[0] === "" ? -1 : Number(want[0]);
    const dir = want[1] === "desc" ? -1 : 1;
    heads.forEach((head, index) => {
      if(!head.classList.contains("so")) return;
      if(index === column) head.setAttribute("aria-sort", dir < 0 ? "descending" : "ascending");
      else head.removeAttribute("aria-sort");
    });
    if(column >= 0 && heads[column]){
      const values = rows.map(row => cellText(row, column));
      const said = values.filter(value => value !== "" && value !== "—");
      const numeric = said.length > 0 &&
        said.filter(value => asNumber(value) !== null).length >= said.length * 0.6;
      // A cell with nothing measured in it sorts last whichever way the arrow points: "no answer yet" is
      // not a small number and it is not a big one either.
      body.append.apply(body, rows.slice().sort((left, right) => {
        const a = cellText(left, column), b = cellText(right, column);
        const empty = value => value === "" || value === "—";
        if(empty(a) && empty(b)) return 0;
        if(empty(a)) return 1;
        if(empty(b)) return -1;
        if(numeric){
          const na = asNumber(a), nb = asNumber(b);
          if(na === null && nb === null) return 0;
          if(na === null) return 1;
          if(nb === null) return -1;
          return (na - nb) * dir;
        }
        return a.localeCompare(b, locale()) * dir;
      }));
    }
    // Sorting moves rows; the filter decides which of them are shown. Re-running it after a sort keeps
    // the count honest.
    if(runFilter) runFilter();
  };

  heads.forEach((head, index) => {
    if(!(head.textContent || "").trim()) return;    // an unlabelled column of buttons sorts by nothing
    head.classList.add("so");
    head.tabIndex = 0;
    head.setAttribute("role", "button");
    const hit = () => {
      // `Number("")` is 0, so an unsorted table read as "already sorted by column 0" and the first
      // click on the first header came out descending. Measured on the deny table: 25 rows, reversed.
      const said = String(urlNow().get(sortKey) || "");
      const want = said.split(":");
      const same = said !== "" && Number(want[0]) === index;
      urlPut(sortKey, index + ":" + (same && want[1] !== "desc" ? "desc" : "asc"));
      sort();
    };
    head.onclick = hit;
    head.onkeydown = event => {
      if(event.key === "Enter" || event.key === " "){ event.preventDefault(); hit(); }
    };
  });

  if(rows.length >= MIN_FILTER_ROWS || urlNow().get(filterKey)){
    const bar = document.createElement("div");
    node.parentNode.insertBefore(bar, node);
    runFilter = makeFilter(bar, filterKey, () => rows,
                           row => (row.textContent || "").toLowerCase());
  }

  sort();
}

// Called after a block writes its innerHTML: the dashboard redraws itself on a timer, and the sort a
// reader chose has to survive the redraw. It does, because it lives in the URL.
function wireTables(root){
  (root || document).querySelectorAll("table.rt[data-name]").forEach(node => {
    sortable(node, node.dataset.name);
  });
}
