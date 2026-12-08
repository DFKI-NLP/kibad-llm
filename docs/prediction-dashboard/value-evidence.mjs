/** Render the evidence occurrences for a selected predicted value. */

import { createEvidenceEntry } from "./evidence-entry.mjs";
import { formatPath } from "./inspection.mjs";

/**
 * Show selectable occurrences and label anchors that have no source span.
 * @param {HTMLElement} panel Evidence panel for the selected value.
 * @param {Object} review Selected value, comparison status, occurrences, and document evidence.
 * @param {Function} onSelect Receives an evidence index and its source span when available.
 */
export function renderValueEvidence(panel, { path, value, status, matches, evidence }, onSelect) {
  const heading = panel.querySelector("h3");
  const empty = panel.querySelector("p");
  const list = panel.querySelector("ol");
  heading.textContent = `Evidence for ${formatPath(path)} · ${JSON.stringify(value)}`;
  list.replaceChildren(...matches.map(({ index, anchor, span }) => {
    const item = document.createElement("li");
    const button = createEvidenceEntry(
      span ? anchor : `${anchor} · No source match`,
      { confidence: evidence[index].confidence, comparisonStatus: status },
      span ? "Jump to this evidence occurrence in the source Markdown." : "This evidence anchor has no source match.",
      () => {
        list.querySelector('[aria-pressed="true"]')?.setAttribute("aria-pressed", "false");
        button.setAttribute("aria-pressed", "true");
        onSelect(index, span);
      },
    );
    item.append(button);
    return item;
  }));
  empty.hidden = Boolean(matches.length);
  list.hidden = !matches.length;
  panel.hidden = false;
}
