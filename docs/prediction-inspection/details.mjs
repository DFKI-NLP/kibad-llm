/** Render evidence choices, quotes, and the selected item's metadata. */

import { groupEvidenceByQuote } from "./document.mjs";
import { formatPath } from "./inspection.mjs";

function describe(element, description) {
  element.tabIndex = 0;
  element.setAttribute("aria-description", description);
  return element;
}

/** Build the selectable field and value buttons for the given evidence indices. */
export function evidenceButtons(evidence, indices, onSelect) {
  return indices.map((index) => {
    const { path, value } = evidence[index];
    const label = formatPath(path);
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.evidence = index;
    button.textContent = value === undefined ? label : `${label} · ${value}`;
    button.setAttribute("aria-description", "Show this item's details and jump to the corresponding prediction value when available.");
    button.addEventListener("click", () => onSelect(index));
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

/** Replace the badges with metadata for the current selection. */
export function renderEvidenceMetadata(container, evidence, referenceAvailable) {
  container.replaceChildren();
  if (!evidence) return;

  if (evidence.confidence != null) {
    const confidence = document.createElement("span");
    confidence.textContent = `Confidence ${evidence.confidence}`;
    container.append(describe(confidence, "The model's self-reported score from 1 to 5 for the value that supplied this evidence."));
  }

  if (!referenceAvailable) return;

  const reference = document.createElement("span");
  let description;
  if (typeof evidence.reference_match === "boolean") {
    reference.textContent = evidence.reference_match ? "In reference" : "Absent from reference";
    description = evidence.reference_match
      ? "The evidenced value or its enclosing record matched this document's reference."
      : "The comparison found no matching value or record in this document's reference.";
  } else {
    reference.textContent = "Reference match unavailable";
    description = "Reference data is available, but this field has no comparison under the configured reference format.";
  }
  container.append(describe(reference, description));
}
