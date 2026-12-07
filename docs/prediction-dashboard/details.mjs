/** Render evidence choices and group them under their quoted text. */

import { createEvidenceEntry } from "./evidence-entry.mjs";
import { formatPath } from "./inspection.mjs";

/** Build the selectable field and value buttons for the given evidence indices. */
export function evidenceButtons(evidence, indices, onSelect) {
  return indices.map((index) => {
    const item = evidence[index];
    const { path, value } = item;
    const label = formatPath(path);
    const button = createEvidenceEntry(
      value === undefined ? label : `${label} · ${value}`,
      item,
      "Jump to this evidence item's predicted value when available.",
      () => onSelect(index),
    );
    button.dataset.evidence = index;
    return button;
  });
}

/** Render each quote as a collapsed disclosure for its field and value choices. */
export function renderEvidenceGroups(container, evidence, groups, onSelect) {
  const content = document.createDocumentFragment();
  for (const [anchor, indices] of groups) {
    const group = document.createElement("details");
    group.className = "evidence-group";
    const quote = document.createElement("summary");
    quote.className = "evidence-quote";
    quote.textContent = anchor;
    quote.setAttribute("aria-description", "Evidence text supplied by the model. Open to see the associated fields and values.");
    const entries = document.createElement("div");
    entries.className = "evidence-group-entries";
    entries.append(...evidenceButtons(evidence, indices, onSelect));
    group.append(quote, entries);
    content.append(group);
  }
  container.replaceChildren(content);
}
