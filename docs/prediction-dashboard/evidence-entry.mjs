/** Render an evidence entry with its saved confidence and prediction review status. */

import { comparisonStatuses } from "./comparison.mjs";

/**
 * Append indicators to the field or quote and describe them for screen readers.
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
  const symbols = [];
  const descriptions = [];
  if (Number.isInteger(confidence) && confidence >= 1 && confidence <= 5) {
    symbols.push("⭐".repeat(confidence));
    descriptions.push(`Confidence ${confidence} of 5`);
  } else if (confidence !== undefined) {
    text.push(`Confidence ${confidence}`);
  }
  const status = comparisonStatuses[comparisonStatus];
  if (status?.evidenceIcon) {
    symbols.push(status.evidenceIcon);
    descriptions.push(status.label);
  }
  entry.textContent = text.join(" · ");
  if (symbols.length) {
    const indicators = document.createElement("span");
    indicators.className = "evidence-indicators";
    indicators.setAttribute("aria-hidden", "true");
    indicators.textContent = symbols.join(" ");
    entry.append(" ", indicators);
    entry.setAttribute("aria-description", descriptions.join(" · "));
  }
  return entry;
}
