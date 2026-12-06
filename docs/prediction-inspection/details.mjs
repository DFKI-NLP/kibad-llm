/** Render the selected document evidence and its metadata. */

import { formatPath } from "./inspection.mjs";

function describe(element, description) {
  element.tabIndex = 0;
  element.setAttribute("aria-description", description);
  return element;
}

function evidenceMetadata(evidence, referenceAvailable) {
  const container = document.createElement("div");
  container.className = "evidence-metadata";
  if (evidence.confidence != null) {
    const confidence = document.createElement("span");
    confidence.textContent = `Confidence ${evidence.confidence}`;
    container.append(describe(confidence, "The model's self-reported score from 1 to 5 for the value that supplied this evidence."));
  }

  if (!referenceAvailable) return container;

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
  return container;
}

export function renderEvidenceDetails(container, evidence, referenceAvailable) {
  container.replaceChildren();
  if (!evidence) return;

  const heading = document.createElement("h3");
  heading.textContent = formatPath(evidence.path);
  const anchor = document.createElement("p");
  anchor.textContent = evidence.anchor;
  const section = document.createElement("section");
  section.append(
    describe(heading, "The field containing the evidenced value."),
    describe(anchor, "Evidence text supplied by the model. Its matches are highlighted in the document."),
  );
  container.append(section, evidenceMetadata(evidence, referenceAvailable));
}
