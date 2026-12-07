/** Render evidence choices and group them under their quoted text. */

import { groupEvidenceByQuote } from "./document.mjs";
import { createEvidenceEntry } from "./evidence-entry.mjs";
import { formatPath } from "./inspection.mjs";

function describe(element, description) {
  element.tabIndex = 0;
  element.setAttribute("aria-description", description);
  return element;
}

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

/** Show each quote once with its field and value choices directly below. */
export function renderEvidenceGroups(container, evidence, indices, onSelect) {
  const content = document.createDocumentFragment();
  for (const [anchor, groupIndices] of groupEvidenceByQuote(evidence, indices)) {
    const group = document.createElement("div");
    group.className = "evidence-group";
    group.setAttribute("role", "group");
    const quote = document.createElement("p");
    quote.id = `evidence-quote-${groupIndices[0]}`;
    quote.className = "evidence-quote";
    quote.textContent = anchor;
    group.setAttribute("aria-labelledby", quote.id);
    group.append(
      describe(quote, "Evidence text supplied by the model. Any matches are highlighted in the document."),
      ...evidenceButtons(evidence, groupIndices, onSelect),
    );
    content.append(group);
  }
  container.replaceChildren(content);
}
