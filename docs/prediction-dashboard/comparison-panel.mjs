/** Render the combined prediction and reference view. */

import { filterComparison } from "./comparison.mjs";
import { evidenceValueKey } from "./document.mjs";
import { revealJumpTarget } from "./navigation.mjs";

const statusDescriptions = {
  correct: "Correct. This value appears in both the prediction and the reference.",
  "missing-prediction": "Missing prediction. This value appears only in the reference.",
  "missing-reference": "Missing reference. This value appears only in the prediction.",
};

/** Render a leaf as a button when it belongs to the saved prediction. */
function renderLeaf(node) {
  const predicted = node.prediction_path !== undefined;
  const statusDescription = statusDescriptions[node.status];
  const leaf = document.createElement(predicted ? "button" : "span");
  const type = node.value === null ? "null" : typeof node.value;
  leaf.classList.add(`json-${type}`);
  leaf.textContent = JSON.stringify(node.value);
  if (statusDescription) {
    leaf.classList.add("comparison-value");
    leaf.dataset.comparisonStatus = node.status;
  }
  if (predicted) {
    leaf.type = "button";
    leaf.classList.add("predicted-value");
    leaf.setAttribute("aria-controls", "value-evidence");
  }
  const description = [statusDescription, predicted && "Show evidence for this predicted value."];
  if (statusDescription || predicted) leaf.setAttribute("aria-description", description.filter(Boolean).join(" "));
  return leaf;
}

function appendComparison(container, node, linkPrediction, depth = 0) {
  if (node.kind === "leaf") {
    const leaf = renderLeaf(node);
    const color = node.prediction_path === undefined ? undefined : linkPrediction(leaf, node);
    if (color) {
      const swatch = document.createElement("span");
      swatch.className = "prediction-field-swatch field-color";
      swatch.setAttribute("aria-hidden", "true");
      swatch.style.setProperty("--field-color", color);
      container.append(swatch);
    }
    container.append(leaf);
    return;
  }
  if (node.kind === "alternatives") {
    appendComparison(container, node.prediction, linkPrediction, depth);
    container.append(" | ");
    appendComparison(container, node.reference, linkPrediction, depth);
    return;
  }

  const object = node.kind === "object";
  const values = object ? Object.entries(node.fields) : node.items.entries();
  container.append(object ? "{" : "[");
  let separator = "";
  for (const [key, child] of values) {
    container.append(separator, "\n", "  ".repeat(depth + 1));
    if (object) {
      const property = document.createElement("span");
      property.className = "json-key";
      property.textContent = JSON.stringify(key);
      container.append(property, ": ");
    }
    appendComparison(container, child, linkPrediction, depth + 1);
    separator = ",";
  }
  if (separator) container.append("\n", "  ".repeat(depth));
  container.append(object ? "}" : "]");
}

/** Render and navigate to predicted leaves in the document comparison. */
export function createComparisonPanel(panel, onSelectValue) {
  const filters = panel.querySelector(".comparison-filters");
  const filterButtons = filters.querySelectorAll("button");
  const unavailable = panel.querySelector("#comparison-unavailable");
  const output = panel.querySelector("#comparison-result");
  const targets = new Map();
  const leavesByEvidenceKey = new Map();
  let evidenceColors;
  let prediction;
  let comparison;
  let selected;

  /** Update the selected value and its evidence list. */
  function selectValue(target, focusList) {
    selected?.button.removeAttribute("aria-current");
    selected = target;
    selected?.button.setAttribute("aria-current", "true");
    onSelectValue(target?.leaf, focusList);
  }

  /** Jump to the first saved leaf with the given evidence key. */
  function reveal(key) {
    const leaf = leavesByEvidenceKey.get(key);
    if (leaf && !targets.has(leaf)) showFilter("all");
    const target = targets.get(leaf);
    selectValue(target, false);
    if (!target) return false;
    revealJumpTarget([target.button]);
    return true;
  }

  function showFilter(status) {
    for (const button of filterButtons) {
      button.setAttribute("aria-pressed", String(button.dataset.comparisonFilter === status));
    }
    targets.clear();
    if (status === "all") leavesByEvidenceKey.clear();
    const view = status === "all" || !comparison ? comparison : filterComparison(comparison, status);
    if (view) {
      const content = document.createDocumentFragment();
      appendComparison(content, view, (button, leaf) => {
        const key = evidenceValueKey(prediction, leaf.prediction_path, leaf.value);
        if (status === "all" && key !== undefined && !leavesByEvidenceKey.has(key)) {
          leavesByEvidenceKey.set(key, leaf);
        }
        const target = { button, leaf };
        targets.set(leaf, target);
        if (leaf === selected?.leaf) {
          selected = target;
          button.setAttribute("aria-current", "true");
        }
        button.addEventListener("click", () => selectValue(target, true));
        return evidenceColors.get(key);
      });
      output.replaceChildren(content);
    } else {
      output.textContent = comparison ? "No values match this filter." : "No prediction was saved.";
    }
    if (selected && !output.contains(selected.button)) selectValue(undefined, false);
    output.scrollTop = 0;
    output.scrollLeft = 0;
  }

  /** Refresh the comparison and its jump targets for this document. */
  function render(documentData, colorsByEvidenceKey) {
    prediction = documentData.prediction;
    comparison = documentData.comparison;
    evidenceColors = colorsByEvidenceKey;
    selected = undefined;
    const hasReference = documentData.has_reference;
    filters.hidden = !hasReference;
    unavailable.hidden = hasReference;
    showFilter("all");
  }

  for (const button of filterButtons) {
    button.addEventListener("click", () => {
      if (button.getAttribute("aria-pressed") !== "true") showFilter(button.dataset.comparisonFilter);
    });
  }

  function statusForEvidence(key) {
    return leavesByEvidenceKey.get(key)?.status;
  }

  return { render, reveal, statusForEvidence };
}
