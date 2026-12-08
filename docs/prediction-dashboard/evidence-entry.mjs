/** Render an evidence entry with its saved confidence and prediction review status. */

/**
 * Add visual indicators and include their meaning in the entry's description.
 * @param {string} label Visible field, value, or anchor.
 * @param {Object} review Optional saved confidence and linked comparison status.
 * @param {string} description Help text for the entry's action.
 * @param {Function} onSelect Handler for activating the button.
 * @returns {HTMLButtonElement} Evidence entry with accessible descriptions of its indicators.
 */
export function createEvidenceEntry(label, { confidence, comparisonStatus }, description, onSelect) {
  const entry = document.createElement("button");
  entry.type = "button";
  entry.setAttribute("aria-pressed", "false");
  entry.addEventListener("click", onSelect);
  entry.textContent = label;

  const symbols = [];
  const descriptions = [description];
  if (Number.isInteger(confidence) && confidence >= 1 && confidence <= 5) {
    symbols.push("⭐".repeat(confidence));
    descriptions.push(`Confidence ${confidence} of 5.`);
  }
  if (comparisonStatus === "correct") {
    symbols.push("✅");
    descriptions.push("Correct in Prediction review.");
  } else if (comparisonStatus === "missing-reference") {
    symbols.push("❌");
    descriptions.push("Missing reference in Prediction review.");
  }
  if (symbols.length) {
    const indicators = document.createElement("span");
    indicators.className = "evidence-indicators";
    indicators.setAttribute("aria-hidden", "true");
    indicators.textContent = symbols.join(" ");
    entry.append(" ", indicators);
  }
  entry.setAttribute("aria-description", descriptions.join(" "));
  return entry;
}
