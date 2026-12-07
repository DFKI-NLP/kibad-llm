/** Render an evidence entry with its saved confidence and reference indicators. */

/** Add visual indicators and include their meaning in the entry's description. */
export function createEvidenceEntry(label, evidence, description, onSelect) {
  const entry = document.createElement(onSelect ? "button" : "span");
  if (onSelect) {
    entry.type = "button";
    entry.addEventListener("click", onSelect);
  } else {
    entry.tabIndex = 0;
  }
  entry.textContent = label;

  const symbols = [];
  const descriptions = [description];
  const { confidence, reference_match: referenceMatch } = evidence;
  if (Number.isInteger(confidence) && confidence >= 1 && confidence <= 5) {
    symbols.push("⭐".repeat(confidence));
    descriptions.push(`Confidence ${confidence} of 5.`);
  }
  if (typeof referenceMatch === "boolean") {
    symbols.push(referenceMatch ? "✅" : "❌");
    descriptions.push(referenceMatch ? "In reference." : "Absent from reference.");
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
