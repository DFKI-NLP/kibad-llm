/** Render the combined prediction and reference view. */

import { comparisonView } from "./comparison.mjs";
import { evidenceValueKey } from "./document.mjs";
import { revealJumpTarget } from "./navigation.mjs";

const statusDescriptions = {
  correct: "Correct. This value appears in both the prediction and the reference.",
  "missing-prediction": "Missing prediction. This value appears only in the reference.",
  "missing-reference": "Missing reference. This value appears only in the prediction.",
};

/** Render a leaf as a button when it belongs to the saved prediction. */
function renderLeaf(node, linkPrediction) {
  const predicted = node.predictionPath !== undefined;
  const leaf = document.createElement(predicted ? "button" : "span");
  const type = node.value === null ? "null" : typeof node.value;
  leaf.classList.add(`json-${type}`);
  leaf.textContent = JSON.stringify(node.value);
  if (node.status) {
    leaf.classList.add("comparison-value");
    leaf.dataset.comparisonStatus = node.status;
  }
  if (predicted) {
    leaf.type = "button";
    leaf.classList.add("predicted-value");
    leaf.setAttribute("aria-controls", "value-evidence");
    linkPrediction(leaf, node.predictionPath, node.value);
  }
  const description = [statusDescriptions[node.status], predicted && "Show evidence for this predicted value."];
  if (node.status || predicted) leaf.setAttribute("aria-description", description.filter(Boolean).join(" "));
  return leaf;
}

function appendComparison(container, node, linkPrediction, depth = 0) {
  if (node.kind === "leaf") {
    container.append(renderLeaf(node, linkPrediction));
    return;
  }
  if (node.kind === "alternatives") {
    appendComparison(container, node.items[0], linkPrediction, depth);
    container.append(" | ");
    appendComparison(container, node.items[1], linkPrediction, depth);
    return;
  }

  const object = node.kind === "object";
  const values = object ? node.fields : node.items.entries();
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
  const legend = panel.querySelector(".comparison-legend");
  const unavailable = panel.querySelector("#comparison-unavailable");
  const output = panel.querySelector("#comparison-result");
  const targets = new Map();

  /** Update the selected value and open its evidence list. */
  function selectValue(target, focusList) {
    output.querySelector('[aria-current="true"]')?.removeAttribute("aria-current");
    if (!target) return;
    target.button.setAttribute("aria-current", "true");
    onSelectValue(target.path, target.value, focusList);
  }

  /** Jump to the first saved leaf with the given evidence key. */
  function reveal(key) {
    const target = targets.get(key);
    selectValue(target, false);
    if (!target) return false;
    revealJumpTarget([target.button]);
    return true;
  }

  /** Refresh the comparison and its jump targets for this document. */
  function render(documentData) {
    targets.clear();
    const hasReference = documentData.reference !== undefined;
    legend.hidden = !hasReference;
    unavailable.hidden = hasReference;
    const comparison = comparisonView(documentData);
    if (comparison) {
      const content = document.createDocumentFragment();
      appendComparison(content, comparison, (button, path, value) => {
        const key = evidenceValueKey(documentData.prediction, path, value);
        const target = { button, path, value };
        if (!targets.has(key)) targets.set(key, target);
        button.addEventListener("click", () => selectValue(target, true));
      });
      output.replaceChildren(content);
    } else {
      output.textContent = "No prediction was saved.";
    }
    output.scrollTop = 0;
    output.scrollLeft = 0;
  }

  return { render, reveal };
}
