/** Render the evidence occurrences for a selected predicted value. */

import { createEvidenceEntry } from "./evidence-entry.mjs";
import { formatPath } from "./inspection.mjs";

/**
 * Show selectable occurrences and label anchors that have no source span.
 * @param {HTMLElement} panel Evidence panel for the selected value.
 * @param {Object} leaf Selected prediction leaf.
 * @param {Object[]} occurrences Evidence occurrences for this leaf in display order.
 * @param {Function} onSelect Receives the selected occurrence.
 */
export function renderValueEvidence(panel, leaf, occurrences, onSelect) {
  const heading = panel.querySelector("h3");
  const empty = panel.querySelector("p");
  const list = panel.querySelector("ol");
  heading.textContent = `Evidence for ${formatPath(leaf.prediction_path)} · ${JSON.stringify(leaf.value)}`;
  list.replaceChildren(...occurrences.map((occurrence) => {
    const { item } = occurrence;
    const row = document.createElement("li");
    const button = createEvidenceEntry(item.anchor, item, () => {
      list.querySelector('[aria-pressed="true"]')?.setAttribute("aria-pressed", "false");
      button.setAttribute("aria-pressed", "true");
      onSelect(occurrence);
    });
    row.append(button);
    return row;
  }));
  empty.hidden = Boolean(occurrences.length);
  list.hidden = !occurrences.length;
  panel.hidden = false;
}
