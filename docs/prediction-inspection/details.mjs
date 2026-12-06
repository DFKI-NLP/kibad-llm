/** Render details for the selected evidence leaf or the whole extraction. */

import { enclosingRecord, formatPath, valueAtPath } from "./inspection.mjs";

function recordSection(label, value, collapsible = false) {
  const section = document.createElement(collapsible ? "details" : "section");
  const heading = document.createElement(collapsible ? "summary" : "h3");
  const contents = document.createElement("pre");
  heading.textContent = label;
  contents.textContent = JSON.stringify(value, null, 2);
  section.append(heading, contents);
  return section;
}

function evidenceMetadata(evidence, referenceAvailable) {
  const container = document.createElement("div");
  container.className = "evidence-metadata";
  if (evidence.confidence != null) {
    const confidence = document.createElement("span");
    confidence.textContent = `Confidence ${evidence.confidence}`;
    container.append(confidence);
  }

  const reference = document.createElement("span");
  if (typeof evidence.reference_match === "boolean") {
    reference.dataset.match = String(evidence.reference_match);
    reference.textContent = evidence.reference_match ? "In reference" : "Absent from reference";
  } else {
    reference.textContent = referenceAvailable
      ? "Reference match unavailable"
      : "Reference unavailable";
  }
  container.append(reference);
  return container;
}

export function renderDetails(container, selectedDocument, request, evidence) {
  container.replaceChildren();
  if (!request) return;
  if (!evidence) {
    container.append(recordSection("Extracted record", request.extraction));
    return;
  }

  const record = enclosingRecord(request.extraction, evidence.path);
  const anchor = document.createElement("p");
  anchor.textContent = evidence.anchor;
  const anchorSection = document.createElement("section");
  const heading = document.createElement("h3");
  heading.textContent = formatPath(evidence.path);
  anchorSection.append(heading, anchor);
  container.append(
    anchorSection,
    evidenceMetadata(evidence, selectedDocument.reference !== undefined),
    recordSection("Extracted record", record)
  );

  const fieldPath = evidence.path.slice(0, 1);
  if (selectedDocument.requests.length > 1 && fieldPath.length) {
    const predictionField = valueAtPath(selectedDocument.prediction, fieldPath);
    if (predictionField !== undefined) {
      container.append(recordSection("Prediction field", predictionField, true));
    }
  }
  if (selectedDocument.reference !== undefined) {
    const reference = valueAtPath(selectedDocument.reference, fieldPath);
    container.append(recordSection("Reference field", reference ?? [], true));
  }
}
