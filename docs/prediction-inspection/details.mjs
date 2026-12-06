/** Render confidence and reference badges for the selected evidence item. */

function describe(element, description) {
  element.tabIndex = 0;
  element.setAttribute("aria-description", description);
  return element;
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
