/** Render details for the selected evidence leaf or the whole extraction. */

import { enclosingRecord, formatPath, valueAtPath } from "./inspection.mjs";

function recordSection(label, value, description, collapsible = false) {
  const section = document.createElement(collapsible ? "details" : "section");
  const heading = document.createElement(collapsible ? "summary" : "h3");
  const contents = document.createElement("pre");
  heading.textContent = label;
  heading.setAttribute("aria-description", description);
  if (!collapsible) heading.tabIndex = 0;
  contents.textContent = JSON.stringify(value, null, 2);
  contents.setAttribute("aria-description", description);
  contents.tabIndex = 0;
  section.append(heading, contents);
  return section;
}

function evidenceMetadata(evidence, referenceAvailable) {
  const container = document.createElement("div");
  container.className = "evidence-metadata";
  if (evidence.confidence != null) {
    const confidence = document.createElement("span");
    confidence.textContent = `Confidence ${evidence.confidence}`;
    confidence.tabIndex = 0;
    confidence.setAttribute("aria-description", "The model's self-reported score from 1 to 5. Higher scores indicate greater confidence in the extracted value.");
    container.append(confidence);
  }

  const reference = document.createElement("span");
  reference.tabIndex = 0;
  let description;
  if (typeof evidence.reference_match === "boolean") {
    reference.dataset.match = String(evidence.reference_match);
    reference.textContent = evidence.reference_match ? "In reference" : "Absent from reference";
    description = evidence.reference_match
      ? "The selected value or its enclosing record matched this document's reference."
      : "The comparison found no matching value or record in this document's reference.";
  } else {
    reference.textContent = referenceAvailable
      ? "Reference match unavailable"
      : "Reference unavailable";
    description = referenceAvailable
      ? "Reference data is available, but this field has no comparison under the configured reference format."
      : "No reference data is available for this document.";
  }
  reference.setAttribute("aria-description", description);
  container.append(reference);
  return container;
}

export function renderDetails(container, selectedDocument, request, evidence) {
  container.replaceChildren();
  if (!request) return;
  if (!evidence) {
    container.append(recordSection("Extracted record", request.extraction,
      "The structured data extracted by the selected request."));
    return;
  }

  const record = enclosingRecord(request.extraction, evidence.path);
  const anchor = document.createElement("p");
  anchor.textContent = evidence.anchor;
  anchor.tabIndex = 0;
  anchor.setAttribute("aria-description", "Evidence text supplied by the model. Its matches are highlighted in the selected request's source text.");
  const anchorSection = document.createElement("section");
  const heading = document.createElement("h3");
  heading.textContent = formatPath(evidence.path);
  heading.tabIndex = 0;
  heading.setAttribute("aria-description", "The path to the selected value in the extraction. Bracketed list positions start at zero.");
  anchorSection.append(heading, anchor);
  container.append(
    anchorSection,
    evidenceMetadata(evidence, selectedDocument.reference !== undefined),
    recordSection("Extracted record", record,
      "The record that contains the selected value, or the full request output for a top-level value.")
  );

  const fieldPath = evidence.path.slice(0, 1);
  if (selectedDocument.requests.length > 1 && fieldPath.length) {
    const predictionField = valueAtPath(selectedDocument.prediction, fieldPath);
    if (predictionField !== undefined) {
      container.append(recordSection("Prediction field", predictionField,
        "The corresponding field in the document's final prediction after combining requests.", true));
    }
  }
  if (selectedDocument.reference !== undefined) {
    const reference = valueAtPath(selectedDocument.reference, fieldPath);
    container.append(recordSection("Reference field", reference ?? [],
      "The reference values for the same top-level field in this document.", true));
  }
}
