/** Render document-level evidence and the two structured record views. */

import { recordView } from "./document.mjs";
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

  const reference = document.createElement("span");
  let description;
  if (typeof evidence.reference_match === "boolean") {
    reference.dataset.match = String(evidence.reference_match);
    reference.textContent = evidence.reference_match ? "In reference" : "Absent from reference";
    description = evidence.reference_match
      ? "The evidenced value or its enclosing record matched this document's reference."
      : "The comparison found no matching value or record in this document's reference.";
  } else {
    reference.textContent = referenceAvailable
      ? "Reference match unavailable"
      : "Reference unavailable";
    description = referenceAvailable
      ? "Reference data is available, but this field has no comparison under the configured reference format."
      : "No reference data is available for this document.";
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

export function installRecordPanel(panel, reference = false) {
  const buttons = [...panel.querySelectorAll("button[data-mode]")];
  const output = panel.querySelector("pre");
  let mode = "record";
  let data;
  let evidence;

  function render() {
    const activeMode = evidence ? mode : "full";
    for (const button of buttons) {
      button.disabled = !evidence && button.dataset.mode !== "full";
      button.setAttribute("aria-pressed", String(button.dataset.mode === activeMode));
    }

    const value = recordView(data, activeMode, evidence, reference);
    if (data == null) {
      output.textContent = reference
        ? "No reference is available for this document."
        : "No prediction was saved.";
    } else if (value === undefined) {
      output.textContent = activeMode === "record"
        ? "No matching record."
        : "This field is unavailable.";
    } else {
      output.textContent = JSON.stringify(value, null, 2);
    }
    output.scrollTop = 0;
  }

  for (const button of buttons) {
    button.addEventListener("click", () => {
      mode = button.dataset.mode;
      render();
    });
  }

  return (nextData, nextEvidence) => {
    data = nextData;
    evidence = nextEvidence;
    render();
  };
}
