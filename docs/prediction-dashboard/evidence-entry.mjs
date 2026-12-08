/** Render an evidence entry with its saved confidence and prediction review status. */

import { comparisonStatuses } from "./comparison.mjs";

/**
 * Show metadata beside the field or quote so it can be read directly in the list.
 * @param {string} label Visible field, value, or anchor.
 * @param {Object} review Source match, optional saved confidence, and linked comparison status.
 * @param {Function} onSelect Handler for activating the button.
 * @returns {HTMLButtonElement} Evidence entry with visible metadata.
 */
export function createEvidenceEntry(label, { confidence, comparisonStatus, hasSourceMatch }, onSelect) {
  const entry = document.createElement("button");
  entry.type = "button";
  entry.setAttribute("aria-pressed", "false");
  entry.addEventListener("click", onSelect);
  const text = [label];
  if (!hasSourceMatch) text.push("No source match");
  if (confidence !== undefined) {
    const scale = Number.isInteger(confidence) && confidence >= 1 && confidence <= 5 ? "/5" : "";
    text.push(`Confidence ${confidence}${scale}`);
  }
  const status = comparisonStatuses[comparisonStatus];
  if (status) text.push(status.label);
  entry.textContent = text.join(" · ");
  return entry;
}
