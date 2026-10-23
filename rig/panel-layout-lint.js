/* The panel's layout lint: one function, evaluated in the page by rig/panel-smoke (the live panel) and by
 * tests/tier3/test_panel_layout_lint_2026_10_22.py (fixtures). It reads the page, changes nothing, sends nothing.
 * Returns [{rule, a, b, why}] (b only for rule 2). Three rules, from the owner's screenshots of 2026-10-22:
 *   1  a box that extends past what holds it: the viewport (the page scrolls sideways), or an overflow:hidden / clip parent (cut off with
 *      no way to see it), or text wider than its own overflow:hidden box; and a box that scrolls sideways with no visible cue
 *      (no `background-attachment:local` edge shadow, the `.scrollx` look);
 *   2  two stacked, visible, block-level siblings that both look like cards (a border on 3+ sides, or a background that differs from
 *      their parent's) with a vertical gap under 8px (they read as one block);
 *   3  a card nested in a card on the SAME surface (same background) whose border sits on the parent's padding edge (no inset).
 * `opts.skip` is a CSS selector for elements outside the lint (the phone's bottom bar, a dialog). */
(opts) => {
  const skipSel = (opts && opts.skip) || "";
  const html = document.documentElement, vw = html.clientWidth;
  const styles = new Map(), rects = new Map();
  const style = el => { let s = styles.get(el); if (!s) { s = getComputedStyle(el); styles.set(el, s); } return s; };
  const rect = el => { let r = rects.get(el); if (!r) { r = el.getBoundingClientRect(); rects.set(el, r); } return r; };
  const NOT_RENDERED = new Set(["SCRIPT", "STYLE", "META", "LINK", "TITLE", "HEAD", "NOSCRIPT", "TEMPLATE", "BR", "OPTION", "OPTGROUP"]);
  const shown = el => {
    if (NOT_RENDERED.has(el.tagName)) return false;
    if (el.checkVisibility && !el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) return false;
    const s = style(el);
    if (s.display === "none" || s.display === "contents") return false;
    const r = rect(el);
    return r.width > 0 && r.height > 0;
  };
  const skipped = el => !!skipSel && !!el.closest(skipSel);
  const part = e => e.tagName.toLowerCase() + (e.id ? "#" + e.id : "") + Array.from(e.classList).slice(0, 2).map(c => "." + c).join("");
  const sel = el => {
    const parts = [part(el)];
    let p = el.parentElement;
    for (let i = 0; i < 2 && p && p !== document.body && p !== html; i++) { parts.unshift(part(p)); p = p.parentElement; }
    return parts.join(" > ");
  };
  const alpha = c => {
    const m = /^(?:rgba?|color)\(([^)]*)\)/.exec(c || "");
    if (!m) return c === "transparent" ? 0 : 1;
    const parts = m[1].split(/[\s,\/]+/).filter(Boolean);
    return parts.length > 3 ? parseFloat(parts[3]) : 1;
  };
  const px = v => parseFloat(v) || 0;
  // the colour a box shows: its own background, or the nearest ancestor's that paints one (the page's, at the top)
  const surface = el => {
    for (let p = el; p && p !== html; p = p.parentElement) {
      const c = style(p).backgroundColor;
      if (alpha(c) > 0.5) return c;
    }
    return style(document.body).backgroundColor;
  };
  const borderSides = el => {
    const s = style(el);
    return ["Top", "Right", "Bottom", "Left"].filter(side =>
      px(s["border" + side + "Width"]) >= 1 && s["border" + side + "Style"] !== "none" && s["border" + side + "Style"] !== "hidden" &&
      alpha(s["border" + side + "Color"]) > 0).length;
  };
  const ownBg = el => alpha(style(el).backgroundColor) > 0.5;
  const BLOCKISH = new Set(["block", "flex", "grid", "list-item", "flow-root"]);
  // a card: bordered on three sides or more, or painted on a different background than what holds it; and big enough to be a block, not a chip
  const cardLike = el => {
    const r = rect(el);
    if (r.height < 28 || r.width < 80) return false;
    if (borderSides(el) >= 3) return true;
    const parent = el.parentElement;
    return ownBg(el) && !!parent && style(el).backgroundColor !== surface(parent);
  };
  const out = [];
  const add = (rule, a, why, b) => out.push({rule, a: sel(a), b: b ? sel(b) : "", why});

  const all = Array.from(document.body.querySelectorAll("*")).filter(el => !skipped(el) && shown(el));

  // ---------------------------------------------------------------- rule 1: past what holds it
  const TABLEISH = /^(table|inline|table-row|table-row-group|table-header-group|table-footer-group|table-column|table-column-group|contents)$/;
  const clips = s => /^(hidden|clip|auto|scroll)$/.test(s.overflowX) && !TABLEISH.test(s.display);
  const holder = el => {
    const position = style(el).position;
    if (position === "fixed") return null;
    let reached = position !== "absolute";                      // an absolute box is clipped from its containing block upward
    for (let p = el.parentElement; p && p !== document.body && p !== html; p = p.parentElement) {
      const s = style(p);
      if (!reached) { if (s.position !== "static" || s.transform !== "none") reached = true; else continue; }
      if (clips(s)) return p;
    }
    return null;
  };
  const past = new Set();
  const edges = new Map();
  all.forEach(el => {
    const h = holder(el), r = rect(el);
    let left = 0, right = vw, name = "the viewport (" + vw + "px)";
    if (h) {
      if (/^(auto|scroll)$/.test(style(h).overflowX)) return;   // it scrolls: sticking out is its job (the cue is checked below)
      const hr = rect(h);
      left = hr.left + h.clientLeft; right = left + h.clientWidth; name = sel(h);
    }
    if (r.right > right + 1.5) { past.add(el); edges.set(el, ["right edge " + Math.round(r.right) + " > " + Math.round(right) + " of " + name]); }
    else if (r.left < left - 1.5 && r.right > left) { past.add(el); edges.set(el, ["left edge " + Math.round(r.left) + " < " + Math.round(left) + " of " + name]); }
  });
  all.forEach(el => {
    if (past.has(el) && !past.has(el.parentElement)) add(1, el, edges.get(el)[0]);   // the outermost box that sticks out, not each of its cells
  });
  all.forEach(el => {
    const s = style(el);
    if (el.scrollWidth <= el.clientWidth + 1 || el === document.body || el === html) return;
    if (/^(auto|scroll)$/.test(s.overflowX)) {
      if (!s.backgroundAttachment.includes("local")) add(1, el, "scrolls sideways (" + el.scrollWidth + " > " + el.clientWidth + ") with no visible cue (no edge shadow)");
    } else if (/^(hidden|clip)$/.test(s.overflowX) && !TABLEISH.test(s.display) && s.textOverflow !== "ellipsis" && !past.has(el)) {
      // a box that hides a wider content of its own; a child that is itself reported past it stands for it
      const kids = Array.from(el.children).some(k => past.has(k));
      if (!kids && el.clientWidth > 40) add(1, el, "content " + el.scrollWidth + "px wide is cut off in a " + el.clientWidth + "px overflow:hidden box");
    }
  });

  // ---------------------------------------------------------------- rule 2: stacked cards with no gap
  const shownSet = new Set(all);
  const CONTROLS = /^(BUTTON|A|INPUT|SELECT|TEXTAREA|SUMMARY|LABEL)$/;   // a control is not a card, whatever its border
  const flowKids = el => Array.from(el.children).filter(k => shownSet.has(k) && BLOCKISH.has(style(k).display) &&
    !/^(absolute|fixed|sticky)$/.test(style(k).position) && style(k).float === "none");
  // the card at the bottom (or top) edge of a block: the block itself when it is one, else the card at the end of its last (first) child,
  // so a card group followed by a fold is seen as two cards, not as a `div` and a card
  const edgeCard = (el, last) => {
    if (cardLike(el) && !CONTROLS.test(el.tagName)) return el;
    const kids = flowKids(el);
    return kids.length ? edgeCard(kids[last ? kids.length - 1 : 0], last) : null;
  };
  new Set(all.map(el => el.parentElement).concat([document.body])).forEach(parent => {
    if (!parent || skipped(parent)) return;
    const kids = flowKids(parent);
    for (let i = 1; i < kids.length; i++) {
      const a = edgeCard(kids[i - 1], true), b = edgeCard(kids[i], false);
      if (!a || !b || a === b) continue;
      const ra = rect(a), rb = rect(b);
      const overlap = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left);
      if (overlap < Math.min(ra.width, rb.width) * 0.5) continue;           // side by side, not stacked
      const gap = rb.top - ra.bottom;
      if (gap >= -1 && gap < 7.5) add(2, a, "gap " + Math.round(gap * 10) / 10 + "px to the next card", b);
    }
  });

  // ---------------------------------------------------------------- rule 3: a card on its parent's surface with no inset
  all.forEach(el => {
    if (borderSides(el) < 3 || !cardLike(el)) return;
    let p = el.parentElement;
    while (p && p !== document.body && p !== html && !(borderSides(p) >= 3 || (ownBg(p) && p.tagName !== "MAIN"))) p = p.parentElement;
    if (!p || p === document.body || p === html || skipped(p) || !shown(p)) return;
    if (surface(el) !== surface(p)) return;                                 // a different surface is its own separation
    const r = rect(el), pr = rect(p), ps = style(p);
    const inset = {
      left: r.left - (pr.left + px(ps.borderLeftWidth)), right: (pr.right - px(ps.borderRightWidth)) - r.right,
      top: r.top - (pr.top + px(ps.borderTopWidth)), bottom: (pr.bottom - px(ps.borderBottomWidth)) - r.bottom,
    };
    // inside a box that scrolls sideways, left/right are where the scroll puts the content, not a missing inset
    const sideways = /^(auto|scroll)$/.test(ps.overflowX);
    const touching = Object.keys(inset).filter(k => inset[k] < 2 && !(sideways && (k === "left" || k === "right")));
    if (touching.length) add(3, el, "same surface as " + sel(p) + ", border " + touching.join("/") + " touches its padding edge (inset " +
      touching.map(k => Math.round(inset[k] * 10) / 10).join("/") + "px)", p);
  });
  return out;
}
