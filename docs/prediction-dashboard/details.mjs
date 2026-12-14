/** Render evidence choices and group them under their quoted text. */

import { createEvidenceEntry } from "./evidence-entry.mjs";
import { formatPath } from "./inspection.mjs";

/**
 * Build the selectable field and value buttons.
 * @param {Object[]} evidence Evidence in document order.
 * @param {number[]} indices Evidence indices to render.
 * @param {Function} onSelect Receives the selected evidence index.
 * @returns {HTMLButtonElement[]} Buttons in the supplied index order.
 */
export function evidenceButtons(evidence, indices, onSelect) {
  return indices.map((index) => {
    const { path, value, spans, confidence, predictionLeaf } = evidence[index];
    const label = formatPath(path);
    const button = createEvidenceEntry(
      value === undefined ? label : `${label} · ${value}`,
      { confidence, comparisonStatus: predictionLeaf?.status, hasSourceMatch: spans.length > 0 },
      () => onSelect(index),
    );
    button.dataset.evidence = index;
    return button;
  });
}

/**
 * Render each quote as a collapsed disclosure for its field and value choices.
 * @param {HTMLElement} container Destination for the disclosures.
 * @param {Object[]} evidence Evidence in document order.
 * @param {Map<string, number[]>} groups Evidence indices grouped by exact anchor text.
 * @param {Function} onSelect Receives the selected evidence index.
 */
export function renderEvidenceGroups(container, evidence, groups, onSelect) {
  const content = document.createDocumentFragment();
  for (const [anchor, indices] of groups) {
    const group = document.createElement("details");
    group.className = "evidence-group";
    const quote = document.createElement("summary");
    quote.className = "evidence-quote";
    quote.textContent = anchor;
    const entries = document.createElement("div");
    entries.className = "evidence-group-entries";
    entries.append(...evidenceButtons(evidence, indices, onSelect));
    group.append(quote, entries);
    content.append(group);
  }
  container.replaceChildren(content);
}
