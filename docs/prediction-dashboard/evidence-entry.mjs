/** Render an evidence entry with its saved confidence and prediction review status. */

import { comparisonStatuses } from "./comparison.mjs";

const STAR_COUNT = 5;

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
  if (Number.isInteger(confidence) && confidence >= 1 && confidence <= STAR_COUNT) {
    symbols.push("⭐".repeat(confidence));
    if (confidence < STAR_COUNT) {
      const emptyStars = document.createElement("span");
      emptyStars.className = "empty-stars";
      emptyStars.textContent = "☆".repeat(STAR_COUNT - confidence);
      symbols.push(emptyStars);
    }
    descriptions.push(`Confidence ${confidence} of ${STAR_COUNT}`);
  } else if (confidence !== undefined) {
    text.push(`Confidence ${confidence}`);
  }
  const status = comparisonStatuses[comparisonStatus];
  if (status?.evidenceIcon) {
    if (symbols.length) symbols.push(" ");
    symbols.push(status.evidenceIcon);
    descriptions.push(status.label);
  }
  entry.textContent = text.join(" · ");
  if (symbols.length) {
    const indicators = document.createElement("span");
    indicators.className = "evidence-indicators";
    indicators.setAttribute("aria-hidden", "true");
    indicators.append(...symbols);
    entry.append(" ", indicators);
    entry.setAttribute("aria-description", descriptions.join(" · "));
  }
  return entry;
}
