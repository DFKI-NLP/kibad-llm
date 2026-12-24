/** Render the evidence occurrences for a selected predicted value. */

import { createEvidenceEntry } from "./evidence-entry.mjs";
import { formatPath } from "./inspection.mjs";

/**
 * Show selectable occurrences and label anchors that have no source span.
 * @param {HTMLElement} panel Evidence panel for the selected value.
 * @param {Object} leaf Selected prediction leaf.
 * @param {Object[]} occurrences Evidence occurrences for this leaf in display order.
 * @param {Function} onSelect Receives the selected occurrence.
 * @returns {Function} Update the pressed occurrence when the source selection changes.
 */
export function renderValueEvidence(panel, leaf, occurrences, onSelect) {
  const heading = panel.querySelector("h3");
  const empty = panel.querySelector("p");
  const list = panel.querySelector("ol");
  const buttons = [];
  heading.textContent = `Evidence for ${formatPath(leaf.prediction_path)} · ${JSON.stringify(leaf.value)}`;
  list.replaceChildren(...occurrences.map((occurrence) => {
    const { item } = occurrence;
    const row = document.createElement("li");
    const button = createEvidenceEntry(item.anchor, item, () => onSelect(occurrence));
    buttons.push({ occurrence, button });
    row.append(button);
    return row;
  }));
  empty.hidden = Boolean(occurrences.length);
  list.hidden = !occurrences.length;
  panel.hidden = false;

  // The same anchor can occur more than once. Both references survive a list rebuild.
  return (selected) => {
    for (const { occurrence, button } of buttons) {
      const pressed = occurrence.item === selected?.item && occurrence.span === selected?.span;
      button.setAttribute("aria-pressed", String(pressed));
    }
  };
}
