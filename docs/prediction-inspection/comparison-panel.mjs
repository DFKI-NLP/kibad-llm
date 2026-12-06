/** Render the combined prediction and reference view. */

import { comparisonView } from "./comparison.mjs";

const statusDescriptions = {
  correct: "Correct. This value appears in both the prediction and the reference.",
  "missing-prediction": "Missing prediction. This value appears only in the reference.",
  "missing-reference": "Missing reference. This value appears only in the prediction.",
};

function appendComparison(container, node, depth = 0) {
  if (node.kind === "leaf") {
    const text = JSON.stringify(node.value);
    if (!node.status) {
      container.append(text);
    } else {
      const leaf = document.createElement("span");
      leaf.className = "comparison-value";
      leaf.dataset.comparisonStatus = node.status;
      leaf.setAttribute("aria-description", statusDescriptions[node.status]);
      leaf.textContent = text;
      container.append(leaf);
    }
    return;
  }
  if (node.kind === "alternatives") {
    appendComparison(container, node.items[0], depth);
    container.append(" | ");
    appendComparison(container, node.items[1], depth);
    return;
  }

  const object = node.kind === "object";
  const values = object ? node.fields : node.items.entries();
  container.append(object ? "{" : "[");
  let separator = "";
  for (const [key, child] of values) {
    container.append(separator, "\n", "  ".repeat(depth + 1));
    if (object) container.append(JSON.stringify(key), ": ");
    appendComparison(container, child, depth + 1);
    separator = ",";
  }
  if (separator) container.append("\n", "  ".repeat(depth));
  container.append(object ? "}" : "]");
}

/** Create a renderer for the selected document's comparison. */
export function createComparisonRenderer(panel) {
  const legend = panel.querySelector(".comparison-legend");
  const unavailable = panel.querySelector("#comparison-unavailable");
  const output = panel.querySelector("#comparison-result");

  return (documentData) => {
    const hasReference = documentData.reference !== undefined;
    legend.hidden = !hasReference;
    unavailable.hidden = hasReference;
    const comparison = comparisonView(documentData);
    if (comparison) {
      const content = document.createDocumentFragment();
      appendComparison(content, comparison);
      output.replaceChildren(content);
    } else {
      output.textContent = "No prediction was saved.";
    }
    output.scrollTop = 0;
  };
}
