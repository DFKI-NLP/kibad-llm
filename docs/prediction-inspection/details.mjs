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

function evidenceMetadata(evidence, prediction) {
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
    reference.textContent = prediction.reference === undefined
      ? "Reference unavailable"
      : "Reference match unavailable";
  }
  container.append(reference);
  return container;
}

export function renderDetails(container, prediction, request, evidence) {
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
    evidenceMetadata(evidence, prediction),
    recordSection("Extracted record", record)
  );

  const fieldPath = evidence.path.slice(0, 1);
  const aggregate = valueAtPath(prediction.aggregate, fieldPath);
  const reference = valueAtPath(prediction.reference, fieldPath);
  if (aggregate !== undefined) container.append(recordSection("Aggregated field", aggregate, true));
  if (prediction.reference !== undefined) {
    container.append(recordSection("Reference field", reference ?? [], true));
  }
}
