# -*- coding: utf-8 -*-
"""Group the provider cards by class, because "add an OpenAI-compatible endpoint" and "configure Bedrock"
are different jobs.

Twenty providers in one flat list asks the reader to know which ones behave alike. The registry now says it:
fourteen are `openai_compatible` (a base URL, a key, models discoverable from the endpoint), two `local`
(no key, nothing to exhaust), two `native` (LiteLLM's own dialect), one `aggregator` (its limits are somebody
else's) and one `subscription` (a purse with a window, not a rate limit).

So the page groups by that, with the class's own one-line explanation above each group - the explanation is
in the registry, not in the page, so it stays true when a class changes.
"""
import ast
import io

PAGE = "/tmp/settings-page.html"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(PAGE, encoding="utf-8").read())

OLD = lf('''  $("providers").innerHTML = (data.can_write ? "" : "<div class=err>" + t("provNoKey") + "</div>") +
    (data.rows || []).map(row =>''')
NEW = lf('''  // Grouped by class: the registry says which providers behave alike, and the class carries its own
  // explanation, so this page does not have to hold an opinion that can go stale.
  const classes = data.classes || {};
  const order = ["openai_compatible", "aggregator", "native", "subscription", "local"];
  const groups = {};
  (data.rows || []).forEach(row => {
    const name = row.klass || "other";
    (groups[name] = groups[name] || []).push(row);
  });
  const card = row =>''')
if "Grouped by class" not in text:
    assert OLD in text, "the providers renderer is not as expected"
    text = text.replace(OLD, NEW, 1)

# the card template ends where the join was; turn the trailing `).join("")` into the function's end
OLD = lf('''      "</div>").join("") +
    ((data.results || []).length ?''')
NEW = lf('''      "</div>";

  $("providers").innerHTML = (data.can_write ? "" : "<div class=err>" + t("provNoKey") + "</div>") +
    order.concat(Object.keys(groups).filter(name => order.indexOf(name) < 0))
      .filter(name => (groups[name] || []).length)
      .map(name => {
        const kind = classes[name] || {};
        const label = (lang === "uk" ? kind.uk : kind.en) || name;
        return "<h3 style='margin:16px 0 2px;font-size:13px'>" + esc(label) +
               " <span class=sub>" + (groups[name] || []).length + "</span></h3>" +
               (kind.note ? "<div class=row>" + esc(kind.note) + "</div>" : "") +
               groups[name].map(card).join("");
      }).join("") +
    ((data.results || []).length ?''')
if "order.concat(Object.keys(groups)" not in text:
    assert OLD in text, "the end of the providers renderer is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the page groups by class")

io.open(PAGE, "w", encoding="utf-8", newline="\n").write(text)
print("  settings page written (%d bytes)" % len(text))
