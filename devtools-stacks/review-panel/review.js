// The Review section of the task page: review rounds, findings anchored to file:line, the diff with its file list,
// the owner's comments and viewed marks, and the decisions. `Review.mount(el, page, host)` draws it from the task page's
// `review` answer (rigcore.panel.taskpage); the diff, the comments and the decisions go through the endpoints the old
// review page used (/api/files, /api/diff, /api/comments, /api/comment, /api/comment/drop, /api/viewed, /api/send,
// /api/decide). Needs panel.js. `host.reload()` re-reads the page after a decision.
addDict({
  uk: {
    rv_title: "Рев'ю", rv_rounds: "Кола рев'ю: хто писав і хто перевіряв", rv_none: "Рев'ю ще не було: у задачі немає кімнати, яку можна дивитися.",
    rv_th_round: "коло", rv_th_author: "автор (код)", rv_th_reviewer: "рев'юер", rv_th_verdict: "вердикт", rv_th_findings: "знахідки",
    rv_author: "автор:", rv_reviewer: "рев'юер:", rv_same: "та сама модель", rv_same_t: "рев'юер - та сама модель, що писала код",
    rv_v_ok: "схвалено", rv_v_changes: "правки", rv_v_diagnosis: "діагноз", rv_v_none: "без вердикту", rv_older: "модель не збережена",
    rv_more_rounds: "ще {n} {n|коло|кола|кіл}: {list}", rv_no_rounds: "Рев'ю ще не було.", rv_nof: "{n} {n|знахідка|знахідки|знахідок}", rv_nolines: "без рядка",
    rv_full: "повний текст", rv_pickfile: "Знахідки без рядка: файл, до якого вони стосуються, не названий. Обери файл зі списку.",
    rv_sev_blocker: "блокер", rv_sev_major: "серйозна", rv_sev_minor: "дрібна", rv_sev_nit: "дрібниця",
    rv_tree: "дерево", rv_flat: "списком", rv_mark_mode: "тільки права", rv_mark_noop: "без змін у вмісті",
    rv_changes: "Зміни", rv_files: "{n} {n|файл|файли|файлів} · переглянуто {v}", rv_more_files: "ще {n} {n|файл|файли|файлів}", rv_noise: "{n} {n|файл|файли|файлів} без реальних змін",
    rv_viewed: "переглянуто", rv_wrap: "перенос рядків", rv_add: "+ коментар до рядка…", rv_add_n: "+ коментар до рядка {n}",
    rv_add_hint: "на телефоні — кнопкою, на комп'ютері — клік по номеру рядка", rv_pick: "обери рядок",
    rv_cue: "↔ довгі рядки гортаються вбік усередині блоку; «перенос рядків» показує їх повністю",
    rv_note_ph: "примітка для кімнати — піде разом з коментарями", rv_comment_ph: "що тут не так?", rv_save: "додати", rv_cancel: "скасувати",
    rv_drop: "видалити", rv_mine: "ти · чернетка", rv_round_of: "рев'ю, коло {n}", rv_loading: "читаю…", rv_no_files: "Файлів у гілці немає.",
    rv_nf: "знахідок: {n}", rv_nc: "коментарів: {n}", rv_no_row: "Цього рядка немає серед змін файлу.", rv_load_failed: "не завантажилось: {e}",
    rv_sub_round: "спроба {c}", rv_sub_rounds: "{n} {n|коло|кола|кіл}", rv_sub_files: "{n} {n|файл|файли|файлів}", rv_sub_open: "{n} {n|знахідка|знахідки|знахідок} відкрито", rv_sub_drafts: "{n} твій коментар не надіслано",
    d_deciding: "рішення виконується: чекай на результат", rv_recheck: "перевірити знову",
    d_more: "ще дії", d_no_room: "У задачі немає кімнати: вирішувати нічого.", d_gate_off: "умови злиття не виконані{why}",
    d_why_shut: "«Злити» вимкнене і нічого не надсилає{why}. «Злити попри рев'ю» лишається видимим у картці й у списку кімнат як перекрите.",
    d_why_open: "Умови злиття виконані: «Злити» працює.", d_gate_open: "рев'ю не відмовляло: перекривати нічого",
    d_not_current: "це не поточна спроба задачі: правки йдуть поточній ({c})",
    rv_c_park: "Лишити гілку й відпустити проєкт?", rv_c_extra: "{a}? Це піде мосту як рішення.", rv_sent: "передано в задачу",
    rv_decided: "рішення передано містку", rv_failed: "не вийшло: {e}",
    x_task: "знахідки окремою задачею", x_minors: "спершу дрібниці", x_preview: "підняти прев'ю",
    x_mark_merged: "позначити злитим", x_paid_yes: "дозволити одну платну спробу", x_paid_no: "не платити - паркувати етап", x_buildfix: "віддати помилки збірки задачі", x_automerge_stop: "зупинити автозлиття", x_revert: "скасувати злиття",
    x_continue: "продовжити +N", x_requeue: "у чергу", x_abandon: "видалити кімнату", x_stop: "спинити кімнату",
    rv_c_stop: "Скасувати запит, що зараз у льоті, і поставити кімнату {cid} на паузу?", rv_c_abandon: "Видалити кімнату {cid} і облишити задачу? Гілка лишається як є.",
    rv_gate: "ворота", rv_preview: "прев'ю", rv_until: "до", rv_build_failed: "не зібралось на цій голові гілки: це помилки в її коді. Повтор на тому самому коді дасть те саме - віддай помилки збірки задачі.",
    rv_outcome: "результат", rv_notes: "нотатки ({n})", rv_check: "перевірка злиття",
    rv_o_merged: "злито", rv_o_refused: "відмовлено", rv_o_parked: "гілку лишено", rv_o_done: "зроблено",
    rv_p_wanted: "збираю", rv_p_failed: "не зібралось", rv_p_up: "піднято", rv_p_ready: "готове", rv_p_building: "збираю", rv_p_refused: "відмовлено",
    rv_p_lost: "без відповіді", rv_p_expired: "вичерпалось", rv_p_gone: "вичерпалось", rv_p_removed: "прибрано", rv_p_dropped: "не збиралось", rv_p_notree: "у кімнати немає власного дерева",
  },
  en: {
    rv_title: "Review", rv_rounds: "Review rounds: who wrote it and who checked it", rv_none: "No review yet: the task has no room to look at.",
    rv_th_round: "round", rv_th_author: "author (code)", rv_th_reviewer: "reviewer", rv_th_verdict: "verdict", rv_th_findings: "findings",
    rv_author: "author:", rv_reviewer: "reviewer:", rv_same: "same model", rv_same_t: "the reviewer is the same model that wrote the code",
    rv_v_ok: "approved", rv_v_changes: "changes", rv_v_diagnosis: "diagnosis", rv_v_none: "no verdict", rv_older: "model not kept",
    rv_more_rounds: "{n} more rounds: {list}", rv_no_rounds: "No review round yet.", rv_nof: "{n} findings", rv_nolines: "no line",
    rv_full: "full text", rv_pickfile: "The findings have no line and name no file. Pick a file from the list.",
    rv_sev_blocker: "blocker", rv_sev_major: "major", rv_sev_minor: "minor", rv_sev_nit: "nit",
    rv_tree: "tree", rv_flat: "flat", rv_mark_mode: "permissions only", rv_mark_noop: "no content change",
    rv_changes: "Changes", rv_files: "{n} files · viewed {v}", rv_more_files: "{n} more files", rv_noise: "{n} files with no real change",
    rv_viewed: "viewed", rv_wrap: "wrap lines", rv_add: "+ comment on a line…", rv_add_n: "+ comment on line {n}",
    rv_add_hint: "on a phone by this button, on a desk by clicking the line number", rv_pick: "pick a line",
    rv_cue: "↔ long lines scroll sideways inside the box; \"wrap lines\" shows them whole",
    rv_note_ph: "a note for the room — goes with the comments", rv_comment_ph: "what is wrong here?", rv_save: "add", rv_cancel: "cancel",
    rv_drop: "delete", rv_mine: "you · draft", rv_round_of: "review, round {n}", rv_loading: "loading…", rv_no_files: "No files on the branch.",
    rv_nf: "{n} finding(s)", rv_nc: "{n} comment(s)", rv_no_row: "That line is not among the file's changes.", rv_load_failed: "failed to load: {e}",
    rv_sub_round: "attempt {c}", rv_sub_rounds: "{n} rounds", rv_sub_files: "{n} files", rv_sub_open: "{n} findings open", rv_sub_drafts: "{n} of your comments not sent",
    d_deciding: "a decision is being carried out: wait for its result", rv_recheck: "check again",
    d_more: "more actions", d_no_room: "The task has no room: nothing to decide.", d_gate_off: "merge conditions not met{why}",
    d_why_shut: "\"Merge\" is off and sends nothing{why}. \"Merge despite review\" stays visible on the card and in the room list as overruled.",
    d_why_open: "The merge conditions are met: \"Merge\" works.", d_gate_open: "review did not refuse: nothing to overrule",
    d_not_current: "not the task's current attempt: fixes go to the current one ({c})",
    rv_c_park: "Keep the branch and release the project?", rv_c_extra: "{a}? It goes to the bridge as a decision.", rv_sent: "sent to the task",
    rv_decided: "decision passed to the bridge", rv_failed: "failed: {e}",
    x_task: "findings as a separate task", x_minors: "minors first", x_preview: "raise the preview",
    x_mark_merged: "mark merged", x_paid_yes: "allow one paid attempt", x_paid_no: "do not pay - park the stage", x_buildfix: "send the build errors to the task", x_automerge_stop: "stop auto-merge", x_revert: "revert the merge",
    x_continue: "continue +N", x_requeue: "back to the queue", x_abandon: "delete the room", x_stop: "stop the room",
    rv_c_stop: "Cancel the request in flight and put room {cid} on pause?", rv_c_abandon: "Delete room {cid} and give up on the task? The branch stays as it is.",
    rv_gate: "gate", rv_preview: "preview", rv_until: "until", rv_build_failed: "did not build on this branch head: errors in its code. Retrying the same code repeats them - send the build errors to the task.",
    rv_outcome: "outcome", rv_notes: "notes ({n})", rv_check: "merge check",
    rv_o_merged: "merged", rv_o_refused: "refused", rv_o_parked: "branch kept", rv_o_done: "done",
    rv_p_wanted: "building", rv_p_failed: "did not build", rv_p_up: "up", rv_p_ready: "ready", rv_p_building: "building", rv_p_refused: "refused",
    rv_p_lost: "no answer", rv_p_expired: "expired", rv_p_gone: "expired", rv_p_removed: "removed", rv_p_dropped: "not built", rv_p_notree: "the room has no tree of its own",
  },
});

const Review = (() => {
  const S = {el: null, page: null, host: null, files: [], viewed: new Set(), comments: [], note: "", file: null, rows: [], sel: null,
             loaded: false, jump: null, dec: {pending: null, result: null}, poll: 0, tick: 0,
             tree: (localStorage.getItem("reviewTree") || "tree") === "tree", collapsed: new Set(), noiseOpen: false};
  const phone = () => window.matchMedia("(max-width:760px)").matches;
  const q = sel => S.el.querySelector(sel);
  const rv = () => S.page.review;
  const slug = text => String(text).replace(/[^A-Za-z0-9]+/g, "-");
  const rowId = (file, line) => "L-" + slug(file) + "-" + line;
  const sameFile = (a, b) => a === b || a.endsWith("/" + b) || b.endsWith("/" + a);
  const findingsOf = file => (rv().findings || []).filter(f => f.anchor && sameFile(file, f.anchor.file));
  const draftsOf = file => S.comments.map((c, i) => Object.assign({i}, c)).filter(c => c.file === file);

  // ------------------------------------------------------------ the head: toggle, summary, decisions
  // The decisions are offered once on the page, here. Their words are cards.js's (`a_<key>`), the same the inbox cards use.
  const DECIDE = ["merge", "fix", "overrule", "park"];
  const CLS = {merge: "go", fix: "fix", overrule: "over", park: ""};
  const actionWord = key => t("a_" + key);
  function decideBtns(){
    const d = rv().decide;
    return DECIDE.map(k => {
      const busy = !!S.dec.pending, off = !d[k].on || busy;
      const title = busy ? t("d_deciding") : d[k].off === "working" ? t("off_working") : d[k].off === "not_current" ? t("d_not_current", {c: rv().current_attempt || "?"}) :
                          off ? (k === "merge" ? t("d_gate_off", {why: rv().gate.why ? ": " + rv().gate.why : ""}) :
                          k === "overrule" ? t("d_gate_open") : t("d_no_room")) : "";
      return "<button type=button class='rv-btn " + CLS[k] + "' data-d=" + k + (off ? " disabled" : "") + (title ? " title='" + esc(title) + "'" : "") +
        ">" + esc(actionWord(k)) + "</button>";
    }).join("");
  }

  function subLine(){
    const r = rv(), added = S.files.reduce((n, f) => n + (Number(f.added) || 0), 0), removed = S.files.reduce((n, f) => n + (Number(f.removed) || 0), 0);
    return [r.cid ? t("rv_sub_round", {c: r.cid.slice(0, 8)}) : "", r.rounds.length ? t("rv_sub_rounds", {n: r.rounds.length}) : "",
      S.loaded ? t("rv_sub_files", {n: S.files.length}) + " <span class=add>+" + added + "</span> <span class=del>−" + removed + "</span>" : "",
      (r.findings || []).length ? t("rv_sub_open", {n: r.findings.length}) : "",
      S.comments.length ? t("rv_sub_drafts", {n: S.comments.length}) : ""].filter(Boolean).join(" · ");
  }

  // ------------------------------------------------------------ the rounds
  const verdict = v => "<span class='" + (v === "ok" ? "v-ok" : v === "changes" ? "v-ch" : "v-no") + "'>" + esc(t("rv_v_" + (v || "none"))) + "</span>";
  // A finding is the reviewer's own words: English stays English (marked, so the page's language does not claim it), the label
  // around it is ours. It is cut at a word, and the whole text is one tap away.
  const clipWord = (text, n) => {
    if(text.length <= n) return text;
    const cut = text.slice(0, n), i = cut.lastIndexOf(" ");
    return (i > n / 2 ? cut.slice(0, i) : cut).replace(/[\s,;:.\-]+$/, "") + "…";
  };
  const sevWord = s => { const key = "rv_sev_" + s, word = t(key); return word === key ? s : word; };
  const sevHtml = f => f.severity ? "<span class='sev " + esc(f.severity) + "'>" + esc(sevWord(f.severity)) + "</span> " : "";
  function findText(f, n){
    return foreign(clipWord(f.what, n)) + (f.what.length > n
      ? "<details class=rv-find><summary>" + esc(t("rv_full")) + "</summary>" + foreign(f.what) + "</details>" : "");
  }
  function findLink(f){
    const where = f.anchor ? [f.anchor.file, f.anchor.line] : f.file ? [f.file, 0] : null;
    const name = f.anchor ? f.anchor.file.split("/").pop() + ":" + f.anchor.line : f.file ? f.file.split("/").pop() : "";
    return (where ? "<a href='#" + (where[1] ? rowId(where[0], where[1]) : "review") + "' data-jump='" + esc(where[0]) + "|" + where[1] + "'>" + esc(name) + "</a> " : "") +
      sevHtml(f) + findText(f, 90) + (f.anchor ? "" : " <small>(" + esc(t("rv_nolines")) + ")</small>");
  }
  function roundRow(r){
    const same = r.same_model ? " <span class=flag-same title='" + esc(t("rv_same_t")) + "'>" + esc(t("rv_same")) + "</span>" : "";
    const found = r.detail ? (r.findings.length ? r.findings.map(f => "<div>" + findLink(f) + "</div>").join("") : esc(t("rv_nof", {n: 0}))) : "";
    return "<tr><td data-l='" + esc(t("rv_th_round")) + "'>" + r.round + "</td><td data-l='" + esc(t("rv_author")) + "' class=mdl>" +
      (r.author ? esc(r.author) : "<span class=lane-n>" + esc(t("rv_older")) + "</span>") + "</td><td data-l='" + esc(t("rv_reviewer")) + "' class=mdl>" +
      (r.reviewer ? esc(r.reviewer) : "<span class=lane-n>" + esc(t("rv_older")) + "</span>") + same + "</td><td>" + verdict(r.verdict) + "</td><td>" + found + "</td></tr>";
  }
  function roundsHtml(){
    const rounds = rv().rounds, shown = rv().rounds_shown;
    if(!rounds.length) return "<p class=rv-empty>" + esc(t("rv_no_rounds")) + "</p>";
    const head = "<thead><tr><th>" + esc(t("rv_th_round")) + "</th><th>" + esc(t("rv_th_author")) + "</th><th>" + esc(t("rv_th_reviewer")) +
      "</th><th>" + esc(t("rv_th_verdict")) + "</th><th>" + esc(t("rv_th_findings")) + "</th></tr></thead>";
    const rest = rounds.slice(shown);
    return "<table class=rv-rounds>" + head + "<tbody>" + rounds.slice(0, shown).map(roundRow).join("") + "</tbody></table>" +
      (rest.length ? "<details class=rv-more><summary><span class=chev>▸</span> " + esc(t("rv_more_rounds", {n: rest.length, list: rest.map(r => r.round).join(", ")})) +
        "</summary><table class=rv-rounds><tbody>" + rest.map(roundRow).join("") + "</tbody></table></details>" : "");
  }

  // ------------------------------------------------------------ the file list
  // ONE component draws it, as a tree (the default) or flat (`rv_flat` / `rv_tree`, remembered in `reviewTree` as the old review page did).
  // The order is the list's own and never follows the selection: a click selects the row IN PLACE and brings its diff into view. A tree
  // groups by folder; a folder collapses (and so does a single-child chain, `packages/core/src`, which is ONE row) and sums its files'
  // counts; a file with only a permission or line-ending change (`mode` / `noop`) sits in the quiet group under the real ones.
  const isNoise = f => f.mark === "mode" || f.mark === "noop";
  const sumOf = node => {
    const sum = {added: 0, removed: 0, found: 0, drafts: 0};
    const add = n => {
      n.files.forEach(f => { sum.added += Number(f.added) || 0; sum.removed += Number(f.removed) || 0; sum.found += findingsOf(f.path).length; sum.drafts += draftsOf(f.path).length; });
      Object.keys(n.dirs).forEach(k => add(n.dirs[k]));
    };
    add(node);
    return sum;
  };
  const countsHtml = s => "<span class=n><span class=add>+" + s.added + "</span> <span class=del>−" + s.removed + "</span></span>";
  const noteOf = s => [s.found ? t("rv_nf", {n: s.found}) : "", s.drafts ? t("rv_nc", {n: s.drafts}) : ""].filter(Boolean).join(" · ");
  function fileLink(f, current, depth, shown){
    const mark = S.viewed.has(f.path) ? "<span class=seen>✓</span>" : "<span class=unseen>○</span>";
    const note = [noteOf(sumOf({files: [f], dirs: {}})), isNoise(f) ? t("rv_mark_" + f.mark) : ""].filter(Boolean).join(" · ");
    return "<a href='#f-" + slug(f.path) + "' data-f='" + esc(f.path) + "' data-p='" + esc(f.project || "") + "' title='" + esc(f.path) + "'" +
      (depth ? " style='--d:" + depth + "'" : "") + (f.path === current ? " aria-current=true" : "") + ">" + mark +
      "<span class=p>" + esc(shown || f.path) + "</span>" + countsHtml(sumOf({files: [f], dirs: {}})) + (note ? "<span class=fd>" + esc(note) + "</span>" : "") + "</a>";
  }
  function treeOf(files){
    const several = new Set(files.map(f => f.project || "")).size > 1;     // files of more than one project: the project is the top folder
    const root = {dirs: {}, files: []};
    files.forEach(f => {
      let node = root;
      ((several && f.project ? f.project + "/" : "") + f.path).split("/").slice(0, -1).forEach(part => {
        node = node.dirs[part] = node.dirs[part] || {dirs: {}, files: []};
      });
      node.files.push(f);
    });
    return root;
  }
  function treeRows(node, depth, prefix, out){
    Object.keys(node.dirs).sort().forEach(name => {
      let label = name, walk = node.dirs[name];
      while(Object.keys(walk.dirs).length === 1 && !walk.files.length){          // a single-child chain is one row
        const key = Object.keys(walk.dirs)[0];
        label += "/" + key; walk = walk.dirs[key];
      }
      const path = prefix ? prefix + "/" + label : label, open = !S.collapsed.has(path), sum = sumOf(walk), note = noteOf(sum);
      out.push("<button type=button class=dir data-dir='" + esc(path) + "' aria-expanded=" + open + " style='--d:" + depth + "'><span class=caret>▸</span>" +
        "<span class=p>" + esc(label) + "</span>" + countsHtml(sum) + (note ? "<span class=fd>" + esc(note) + "</span>" : "") + "</button>");
      if(open) treeRows(walk, depth + 1, path, out);
    });
    node.files.slice().sort((a, b) => a.path.localeCompare(b.path)).forEach(f => out.push(fileLink(f, S.file, depth, f.path.split("/").pop())));
    return out;
  }
  const rowsOf = files => S.tree ? treeRows(treeOf(files), 0, "", []) : files.map(f => fileLink(f, S.file));
  function filesHtml(){
    if(!S.files.length) return "<div class=h>" + esc(t("rv_no_files")) + "</div>";
    const real = S.files.filter(f => !isNoise(f)), noise = S.files.filter(isNoise);
    const rows = rowsOf(real), seen = S.files.filter(f => S.viewed.has(f.path)).length;
    // on a phone a FLAT list shows its first rows and folds the rest; a tree is folded by its folders instead. The order is the list's own.
    const shown = phone() && !S.tree ? 3 : rows.length;
    const selectedLater = S.file && !S.tree && real.slice(shown).some(f => f.path === S.file);
    return "<div class=h><span>" + esc(t("rv_files", {n: S.files.length, v: seen})) + "</span>" +
      "<button type=button class=rv-tool data-tree aria-pressed=" + S.tree + ">" + esc(t(S.tree ? "rv_flat" : "rv_tree")) + "</button></div>" +
      rows.slice(0, shown).join("") +
      (rows.length > shown ? "<details class=fold-m" + (!phone() || selectedLater ? " open" : "") + "><summary>" + esc(t("rv_more_files", {n: rows.length - shown})) + "</summary>" +
        rows.slice(shown).join("") + "</details>" : "") +
      (noise.length ? "<details data-noise" + (S.noiseOpen ? " open" : "") + "><summary>" + esc(t("rv_noise", {n: noise.length})) + "</summary>" + rowsOf(noise).join("") + "</details>" : "");
  }

  // ------------------------------------------------------------ the diff
  const noteHtml = (cls, who, text, extra, theirs) => "<div class='note " + cls + "'><div class=box><div class=who>" + who + (extra || "") + "</div>" + (theirs ? foreign(text) : esc(text)) + "</div></div>";
  function rowsHtml(){
    const finds = findingsOf(S.file), drafts = draftsOf(S.file);
    return S.rows.map(r => {
      if(r.kind === "hunk" || r.kind === "meta") return "<div class=hunk>" + esc(r.text) + "</div>";
      const side = r.kind === "del" ? "old" : "new", line = side === "old" ? r.old : r.new;
      const cls = (r.kind === "add" ? " a" : r.kind === "del" ? " d" : "") + (S.sel && S.sel.side === side && S.sel.line === line ? " sel" : "");
      const id = side === "new" && line != null ? " id='" + rowId(S.file, line) + "'" : "";
      let html = "<div class='ln-row" + cls + "'" + id + " data-side=" + side + " data-line=" + line + "><span class=o>" + (r.old == null ? "" : r.old) + "</span><span class=n>" +
        (r.new == null ? "" : r.new) + "</span><span class=c>" + esc(r.text) + "</span></div>";
      if(side === "new") html += finds.filter(f => f.anchor.line === line).map(f =>
        noteHtml(f.severity === "blocker" ? "finding" : "major", sevHtml(f) + esc(t("rv_round_of", {n: rv().rounds.length ? rv().rounds[0].round : ""})), f.what, "", true)).join("");
      html += drafts.filter(c => (c.side === "old") === (side === "old") && Number(c.line) === Number(line)).map(c =>
        noteHtml("mine", esc(t("rv_mine")) + " ", c.text, "<button type=button class=rv-tool data-drop=" + c.i + ">" + esc(t("rv_drop")) + "</button>")).join("");
      return html;
    }).join("");
  }
  function codeHtml(){
    if(!S.file) return S.pick ? "<div class=rv-empty>" + esc(t("rv_pickfile")) + "</div>" : "";
    const done = S.viewed.has(S.file), sel = S.sel ? t("rv_add_n", {n: S.sel.line}) : t("rv_add");
    return "<div class=fh><code>" + esc(S.file) + "</code><button type=button class='rv-tool rv-wrap' aria-pressed=" + S.el.classList.contains("wrap-lines") + ">" + esc(t("rv_wrap")) +
      "</button><button type=button class=rv-tool data-viewed aria-pressed=" + done + ">" + esc(t("rv_viewed")) + "</button></div><div class=code>" + rowsHtml() + "</div>" +
      "<p class='rv-cue sub' data-cue hidden>" + esc(t("rv_cue")) + "</p><div class=rv-add><button type=button class=rv-tool data-add" + (S.sel ? "" : " disabled title='" + esc(t("rv_pick")) + "'") + ">" + esc(sel) + "</button> <span>" + esc(t("rv_add_hint")) + "</span></div>";
  }

  // ------------------------------------------------------------ the card's extra: preview, outcome, notes, extra actions
  function previewHtml(pv){
    if(!pv || !pv.state) return "";
    if(pv.state === "up") return ((pv.urls || []).filter(u => /\.local$|:\d+$/.test(u)).map(u => "<a href='" + esc(u) + "' target=_blank rel=noopener>" + esc(u) + "</a>").join(" · ")) +
      " (" + esc(t("rv_until")) + " " + esc((pv.expires || "").slice(11, 16)) + " UTC)";
    if(pv.state === "failed") return esc(t("rv_build_failed")) + "<br>" + (pv.errors || []).map(esc).join("<br>");
    return esc(t("rv_p_" + pv.state) + (pv.reason ? ": " + pv.reason : ""));
  }
  const EXTRA_ROOM = ["continue", "requeue", "abandon", "stop"];
  const xWord = a => a === "reviewer" ? actionWord(a) : t("x_" + a);       // "independent reviewer" is cards.js's word too
  function extraHtml(){
    const c = rv().card || {}, pv = c.preview, out = c.outcome;
    const acts = (c.actions || []).filter(a => DECIDE.indexOf(a) < 0 && a !== "fix");
    if(pv && pv.stack && ["expired", "gone", "lost", "removed", "refused"].indexOf(pv.state) >= 0 && acts.indexOf("preview") < 0) acts.push("preview");
    if(pv && pv.state === "failed" && acts.indexOf("buildfix") < 0) acts.push("buildfix");
    const lines = [pv ? "<div><span class=k>" + esc(t("rv_preview")) + ":</span> " + previewHtml(pv) + "</div>" : "",
      out ? "<div><span class=k>" + esc(t("rv_outcome")) + ":</span> " + esc(t("rv_o_" + out.state) + " · " + (out.at || "").slice(11, 16) + " UTC · " + (out.source || "")) + "<br>" + esc(out.text || "") + "</div>" : "",
      (c.merge_check || []).length ? "<div><span class=k>" + esc(t("rv_check")) + ":</span> " + c.merge_check.map(esc).join("<br>") + "</div>" : "",
      (c.notes || []).length ? "<details><summary>" + esc(t("rv_notes", {n: c.notes.length})) + "</summary>" + c.notes.map(n => "<div>" + esc((n.at || "").slice(11, 16) + (n.sent ? "" : " · —") + " " + n.text) + "</div>").join("") + "</details>" : ""].filter(Boolean);
    const menu = acts.length ? "<details class=rv-menu><summary class=rv-btn>" + esc(t("d_more")) + "</summary><div class=sheet>" +
      acts.map(a => "<button type=button class=rv-btn data-x='" + esc(a) + "'" + offWorking((c.off || {})[a] === "working") + ">" + esc(xWord(a)) + "</button>").join("") + "</div></details>" : "";
    return (lines.length ? "<div class=rv-card-extra>" + lines.join("") + "</div>" : "") + menu;
  }
  function whyHtml(){
    const r = rv(), why = r.gate.why ? ": <b>" + esc(r.gate.why) + "</b>" : "";
    if(!r.cid) return esc(t("d_no_room"));
    return r.gate.open ? esc(t("d_why_open")) : t("d_why_shut", {why});
  }

  // ------------------------------------------------------------ skeleton, drawing
  function skeleton(){
    const closed = phone();
    S.el.className = "rvw" + (closed ? " closed" : "");
    S.el.id = "review";
    S.el.innerHTML = "<div class=rv-head><button type=button class=rv-toggle aria-expanded=" + !closed + " aria-controls=rv-body><span class=chev>▸</span><h2>" + esc(t("rv_title")) +
      "</h2></button><span class=sub data-sub></span><div class=rv-headacts role=group data-acts-head></div><div class=rv-dec-box data-dec role=status aria-live=polite></div></div>" +
      "<div class=rv-body id=rv-body><h3>" + esc(t("rv_rounds")) + "</h3><div data-rounds></div><h3>" + esc(t("rv_changes")) + "</h3>" +
      "<div class=rv-diff><nav class=rv-files aria-label='files' data-files></nav><div class=rv-code data-code></div></div>" +
      "<div class=rv-decide><textarea data-note placeholder='" + esc(t("rv_note_ph")) + "' aria-label='" + esc(t("rv_note_ph")) + "'></textarea>" +
      "<div data-extra></div><div class=why data-why></div></div></div>";
  }
  function paintHead(){
    q("[data-sub]").innerHTML = subLine();
    q("[data-acts-head]").innerHTML = decideBtns();
    q("[data-dec]").innerHTML = decHtml();
    q("[data-extra]").innerHTML = extraHtml();
    q("[data-why]").innerHTML = whyHtml();
  }
  function paint(){
    paintHead();
    q("[data-rounds]").innerHTML = roundsHtml();
    q("[data-files]").innerHTML = filesHtml();
    q("[data-code]").innerHTML = codeHtml();
    cue();
  }
  // Say that a line goes on when the code box scrolls sideways (it holds the page's width; the page itself never scrolls).
  function cue(){
    const box = S.el.querySelector(".code"), note = S.el.querySelector("[data-cue]");
    if(box && note) note.hidden = S.el.classList.contains("wrap-lines") || box.scrollWidth <= box.clientWidth + 1;
  }

  // ------------------------------------------------------------ reading
  async function loadFiles(){
    try{
      S.files = await get("/api/files?cid=" + encodeURIComponent(rv().cid));
      const d = await get("/api/comments?cid=" + encodeURIComponent(rv().cid));
      S.comments = d.comments || []; S.viewed = new Set(d.viewed || []); S.note = d.note || "";
      const box = q("[data-note]"); if(box && !box.value) box.value = S.note;
    } catch(error){ S.files = []; toast(t("rv_load_failed", {e: String(error.message || error)}), "bad"); }
    S.loaded = true;
  }
  async function openFile(path){
    const f = S.files.find(x => x.path === path); if(!f) return false;
    S.file = path; S.sel = null; S.rows = [];
    q("[data-code]").innerHTML = "<div class=rv-empty>" + esc(t("rv_loading")) + "</div>";
    try{ S.rows = await get("/api/diff?cid=" + encodeURIComponent(rv().cid) + "&project=" + encodeURIComponent(f.project || "") + "&file=" + encodeURIComponent(path)); }
    catch(error){ toast(t("rv_load_failed", {e: String(error.message || error)}), "bad"); }
    paint();
    return true;
  }
  async function ensureLoaded(){
    if(S.loaded || !rv().cid) return;
    await loadFiles();
    // The diff opens on a file a finding names. Findings that name none must not send the owner into an unrelated file: the
    // list stays and says to pick one. With no findings at all the first real file is as good as any.
    const finds = rv().findings || [];
    const named = finds.map(f => (f.anchor || {}).file || f.file).filter(Boolean);
    const hit = named.map(n => S.files.find(x => sameFile(x.path, n))).find(Boolean);
    const start = hit || (finds.length ? null : S.files.find(x => !isNoise(x)) || S.files[0]);
    S.pick = !start && finds.length > 0;
    if(start) await openFile(start.path); else paint();
  }
  function setOpen(open){
    S.el.classList.toggle("closed", !open);
    q(".rv-toggle").setAttribute("aria-expanded", open);
    if(open) ensureLoaded();
  }

  // The finding links jump here: open the section, pick the file, outline the line.
  async function jumpTo(file, line){
    setOpen(true);
    await ensureLoaded();
    const f = S.files.find(x => sameFile(x.path, file));
    if(!f) return toast(t("rv_no_row"), "bad");
    if(S.file !== f.path) await openFile(f.path);
    if(!line) return;                                          // a finding that names a file and no line: the file is the answer
    const row = document.getElementById(rowId(S.file, line));
    if(!row) return toast(t("rv_no_row"), "bad");
    S.el.querySelectorAll(".ln-row.hit").forEach(x => x.classList.remove("hit"));
    row.classList.add("hit");
    row.scrollIntoView({block: "center"});
  }

  // ------------------------------------------------------------ comments
  function compose(row){
    S.el.querySelectorAll(".note.compose").forEach(x => x.remove());
    const side = row.dataset.side, line = Number(row.dataset.line);
    const box = document.createElement("div");
    box.className = "note mine compose";
    box.innerHTML = "<div class=box><div class=who>" + esc(t("rv_mine")) + " · " + line + "</div><textarea data-ctext placeholder='" + esc(t("rv_comment_ph")) +
      "' aria-label='" + esc(t("rv_comment_ph")) + "'></textarea><button type=button class='rv-tool' data-csave>" + esc(t("rv_save")) + "</button> <button type=button class=rv-tool data-ccancel>" + esc(t("rv_cancel")) + "</button></div>";
    row.after(box);
    box.dataset.side = side; box.dataset.line = line;
    box.querySelector("textarea").focus();
  }
  async function saveComment(box){
    const text = box.querySelector("textarea").value.trim();
    if(!text) return box.remove();
    const f = S.files.find(x => x.path === S.file) || {};
    const r = await post("/api/comment", {cid: rv().cid, project: f.project, file: S.file, side: box.dataset.side, line: Number(box.dataset.line), text});
    if(!r.ok) return toast(t("rv_failed", {e: r.error || "?"}), "bad");
    await refreshDrafts();
  }
  async function refreshDrafts(){
    const d = await get("/api/comments?cid=" + encodeURIComponent(rv().cid));
    S.comments = d.comments || []; S.viewed = new Set(d.viewed || []);
    paint();
  }

  // ------------------------------------------------------------ decisions
  // What the rig does with a decision lives in the bridge's two files, and the page only draws them (rigcore.panel.decisions through
  // /api/decide/result): the status line is there from the moment of the click, survives a reload because the server remembers it, and is
  // replaced in place by the outcome. Five minutes without an outcome is said in place, with a way to ask again - never "lost".
  const elapsed = p => Math.max(0, Math.floor((Date.now() - p.t0) / 1000));
  const decWord = r => { const k = "rv_o_" + r.state, w = t(k); return w === k ? "" : w; };
  function decHtml(){
    const p = S.dec.pending, r = S.dec.result;
    if(p){
      const slow = p.slow || elapsed(p) >= 300;
      return "<div class='rv-dec run" + (slow ? " slow" : "") + "'><span class='st chip deciding'><span data-dec-text>" + esc(Cards.deciding({action: p.action, age_s: elapsed(p), slow, taken: p.taken})) + "</span></span>" +
        (slow ? "<button type=button class=rv-btn data-recheck>" + esc(t("rv_recheck")) + "</button>" : "") + "</div>";
    }
    if(r && r.fresh && r.text){
      const ok = ["merged", "parked", "done", "confirmed"].indexOf(r.state) >= 0;
      return "<div class='rv-dec out " + (ok ? "ok" : "bad") + "'><b>" + esc(decWord(r)) + "</b> <span>" + esc(clipWord(String(r.text).replace(/[`*]/g, ""), 400)) + "</span></div>";
    }
    return "";
  }
  function arm(){
    clearInterval(S.tick); clearTimeout(S.poll);
    const p = S.dec.pending;
    if(!p) return;
    S.tick = setInterval(() => {
      const el = S.el && S.el.querySelector("[data-dec-text]");
      if(!el) return;
      if(elapsed(S.dec.pending) >= 300 && !S.dec.pending.slow) { S.dec.pending.slow = true; return paintHead(); }
      el.textContent = Cards.deciding({action: S.dec.pending.action, age_s: elapsed(S.dec.pending), slow: S.dec.pending.slow, taken: S.dec.pending.taken});
    }, 1000);
    if(elapsed(p) < 300) S.poll = setTimeout(syncDecision, 3000);
  }
  async function syncDecision(){
    clearTimeout(S.poll);
    let got = null;
    try{ got = await get("/api/decide/result?cid=" + encodeURIComponent(rv().cid)); } catch(error){ got = null; }
    const was = !!S.dec.pending;
    if(got && got.ok) S.dec = {pending: got.pending ? Object.assign({t0: Date.now() - got.pending.age_s * 1000}, got.pending) : null, result: got.result};
    paintHead();
    arm();
    if(was && !S.dec.pending) S.host.reload();
  }
  function startPending(p){
    S.dec = {pending: Object.assign({t0: Date.now(), age_s: 0, slow: false, taken: false}, p), result: null};
    paintHead();
    arm();
  }
  const sent = async (request, action) => {
    const r = await request;
    toast(r.ok ? t("rv_decided") : t("rv_failed", {e: r.error || "?"}), r.ok ? "" : "bad");
    if(r.ok && r.pending) startPending({id: r.pending, action});
    else if(r.pending) syncDecision();                              // another click got there first: show that one
    return r;
  };
  async function decide(key){
    const d = rv().decide[key];
    if(!d || !d.on) return;                                        // a disabled button sends nothing, however it is reached
    const cid = rv().cid, task = S.page.task;
    if(key === "merge" && !(await ask({action: actionWord("merge"), target: rv().branch || task, what: t("c_merge", {task})}))) return;
    if(key === "overrule" && !(await ask({action: actionWord("overrule"), target: rv().branch || task, what: t("c_overrule", {task}), danger: true}))) return;
    if(key === "park" && !(await ask({action: actionWord("park"), target: rv().branch || task, what: t("rv_c_park")}))) return;
    if(key === "fix"){
      const note = q("[data-note]").value;
      if(S.comments.length || note.trim()){
        const r = await post("/api/send", {cid, note});
        if(!r.ok) return toast(t("rv_failed", {e: r.error || "?"}), "bad");
        await refreshDrafts();
      }
    }
    sent(post("/api/decide", {cid, action: key}), key);
  }
  async function extra(key){
    const cid = rv().cid;
    if(((rv().card || {}).off || {})[key]) return;                  // off while a room works on the task: a stale menu sends nothing
    if(EXTRA_ROOM.indexOf(key) >= 0){
      let steps = 150;
      if(key === "continue"){
        const got = prompt(t("roomAskContinueSteps"), "150");
        if(got === null) return;
        steps = parseInt(got, 10) || 150;
      }
      const what = t(key === "continue" ? "roomAskContinue" : key === "requeue" ? "roomAskRequeue" : key === "stop" ? "rv_c_stop" : "rv_c_abandon", {cid: cid.slice(0, 8)});
      if(!(await ask({action: xWord(key), target: rv().branch || S.page.task, what, danger: key !== "continue"}))) return;
      const r = await post("/api/dash/room", {action: key, cid, steps});
      toast(r.queued ? t("i_queued", {n: r.position || 1}) : r.ok ? t("rv_decided") : t("rv_failed", {e: r.error || "?"}), r.ok ? "" : "bad");
      if(r.ok) S.host.reload();
      return;
    }
    if(!(await ask({action: xWord(key), target: rv().branch || S.page.task, what: t("rv_c_extra", {a: xWord(key)}), danger: key === "revert"}))) return;
    sent(post("/api/decide", {cid, action: key}), key);
  }

  // ------------------------------------------------------------ one listener
  function wire(){
    S.el.addEventListener("click", async event => {
      const hit = event.target.closest("button, a, .ln-row");
      if(!hit || !S.el.contains(hit)) return;
      if(hit.matches(".rv-toggle")) return setOpen(S.el.classList.contains("closed"));
      if(hit.dataset.d) return decide(hit.dataset.d);
      if(hit.dataset.recheck !== undefined) return syncDecision();
      if(hit.dataset.x) return extra(hit.dataset.x);
      if(hit.dataset.jump){ event.preventDefault(); const [file, line] = hit.dataset.jump.split("|"); return jumpTo(file, Number(line)); }
      if(hit.dataset.f){
        event.preventDefault();
        await openFile(hit.dataset.f);
        // the list keeps its order and its scroll; the diff is what moves into view (on a phone it sits below the list)
        const code = q("[data-code]");
        if(code && code.getBoundingClientRect().top > window.innerHeight * 0.8 || code && code.getBoundingClientRect().bottom < 0) code.scrollIntoView({block: "start"});
        return;
      }
      if(hit.dataset.tree !== undefined){
        S.tree = !S.tree;
        localStorage.setItem("reviewTree", S.tree ? "tree" : "flat");
        return void (q("[data-files]").innerHTML = filesHtml());
      }
      if(hit.dataset.dir !== undefined){
        if(S.collapsed.has(hit.dataset.dir)) S.collapsed.delete(hit.dataset.dir); else S.collapsed.add(hit.dataset.dir);
        return void (q("[data-files]").innerHTML = filesHtml());
      }
      if(hit.matches(".rv-wrap")){ S.el.classList.toggle("wrap-lines"); cue(); return hit.setAttribute("aria-pressed", S.el.classList.contains("wrap-lines")); }
      if(hit.dataset.viewed !== undefined){
        const on = !S.viewed.has(S.file);
        const r = await post("/api/viewed", {cid: rv().cid, file: S.file, viewed: on});
        if(r.ok){ S.viewed = new Set(r.viewed || []); paint(); }
        return;
      }
      if(hit.dataset.drop !== undefined){ await post("/api/comment/drop", {cid: rv().cid, index: Number(hit.dataset.drop)}); return refreshDrafts(); }
      if(hit.dataset.csave !== undefined) return saveComment(hit.closest(".compose"));
      if(hit.dataset.ccancel !== undefined) return hit.closest(".compose").remove();
      if(hit.dataset.add !== undefined){ const row = S.el.querySelector(".ln-row.sel"); return row && compose(row); }
      if(hit.matches(".ln-row")){
        S.el.querySelectorAll(".ln-row.sel").forEach(x => x.classList.remove("sel"));
        hit.classList.add("sel");
        S.sel = {side: hit.dataset.side, line: Number(hit.dataset.line)};
        const add = q("[data-add]");
        if(add){ add.disabled = false; add.removeAttribute("title"); add.textContent = t("rv_add_n", {n: S.sel.line}); }
        if(event.target.closest(".n, .o") && !phone()) compose(hit);
      }
    });
  }
  // the quiet group remembers whether it is open across a redraw of the list (`toggle` does not bubble: caught on the way down)
  const wireQuiet = () => S.el.addEventListener("toggle", event => { if(event.target.matches && event.target.matches("details[data-noise]")) S.noiseOpen = event.target.open; }, true);
  window.addEventListener("resize", () => { if(S.el && S.loaded){ q("[data-files]").innerHTML = filesHtml(); } });

  // Draws the section for `page` (the task page answer). A second call with the same room only redraws what the answer
  // changed (the rounds, the decisions): the open file, a comment being written and the viewed marks are the owner's.
  function mount(el, page, host){
    const again = S.el === el && S.page && S.page.review.cid === page.review.cid;
    S.page = page; S.host = host;
    if(again){
      paintHead(); q("[data-rounds]").innerHTML = roundsHtml();
      if(page.review.pending && !S.dec.pending) syncDecision();     // a decision from the inbox, or another tab
      return;
    }
    clearInterval(S.tick); clearTimeout(S.poll);
    Object.assign(S, {el, files: [], viewed: new Set(), comments: [], file: null, rows: [], sel: null, loaded: false, pick: false, dec: {pending: null, result: null},
                      collapsed: new Set(), noiseOpen: false});
    skeleton();
    if(!el.dataset.wired){ el.dataset.wired = "1"; wire(); wireQuiet(); }
    paint();
    if(!page.review.cid) return void (q("[data-files]").innerHTML = "<div class=h>" + esc(t("rv_none")) + "</div>");
    syncDecision();
    if(!phone()) ensureLoaded();
  }
  return {mount, jumpTo, open: () => setOpen(true)};
})();
