/** Render the combined prediction and reference view. */

import { comparisonView } from "./comparison.mjs";

const statusDescriptions = {
  correct: "Correct. This value appears in both the prediction and the reference.",
  "missing-prediction": "Missing prediction. This value appears only in the reference.",
  "missing-reference": "Missing reference. This value appears only in the prediction.",
};

/** Render a leaf as a button when it belongs to the saved prediction. */
function renderLeaf(node, selectValue) {
  const text = JSON.stringify(node.value);
  const predicted = node.predictionPath !== undefined;
  if (!predicted && !node.status) return text;

  const leaf = document.createElement(predicted ? "button" : "span");
  leaf.textContent = text;
  if (node.status) {
    leaf.classList.add("comparison-value");
    leaf.dataset.comparisonStatus = node.status;
  }
  if (predicted) {
    leaf.type = "button";
    leaf.classList.add("predicted-value");
    leaf.setAttribute("aria-controls", "value-evidence");
    leaf.addEventListener("click", () => selectValue(leaf, node.predictionPath, node.value));
  }
  const description = [statusDescriptions[node.status], predicted && "Show evidence for this predicted value."];
  leaf.setAttribute("aria-description", description.filter(Boolean).join(" "));
  return leaf;
}

function appendComparison(container, node, selectValue, depth = 0) {
  if (node.kind === "leaf") {
    container.append(renderLeaf(node, selectValue));
    return;
  }
  if (node.kind === "alternatives") {
    appendComparison(container, node.items[0], selectValue, depth);
    container.append(" | ");
    appendComparison(container, node.items[1], selectValue, depth);
    return;
  }

  const object = node.kind === "object";
  const values = object ? node.fields : node.items.entries();
  container.append(object ? "{" : "[");
  let separator = "";
  for (const [key, child] of values) {
    container.append(separator, "\n", "  ".repeat(depth + 1));
    if (object) container.append(JSON.stringify(key), ": ");
    appendComparison(container, child, selectValue, depth + 1);
    separator = ",";
  }
  if (separator) container.append("\n", "  ".repeat(depth));
  container.append(object ? "}" : "]");
}

/** Create a renderer for the selected document's comparison. */
export function createComparisonRenderer(panel, onSelectValue) {
  const legend = panel.querySelector(".comparison-legend");
  const unavailable = panel.querySelector("#comparison-unavailable");
  const output = panel.querySelector("#comparison-result");

  /** Mark the value whose evidence is open and provide its prediction path. */
  function selectValue(button, path, value) {
    output.querySelector('[aria-current="true"]')?.removeAttribute("aria-current");
    button.setAttribute("aria-current", "true");
    onSelectValue(path, value);
  }

  return (documentData) => {
    const hasReference = documentData.reference !== undefined;
    legend.hidden = !hasReference;
    unavailable.hidden = hasReference;
    const comparison = comparisonView(documentData);
    if (comparison) {
      const content = document.createDocumentFragment();
      appendComparison(content, comparison, selectValue);
      output.replaceChildren(content);
    } else {
      output.textContent = "No prediction was saved.";
    }
    output.scrollTop = 0;
  };
}
