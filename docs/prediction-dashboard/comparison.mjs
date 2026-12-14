/** Index and filter the exporter's comparison tree and label its statuses. */

export const comparisonStatuses = {
  correct: { label: "Correct", detail: "In both the prediction and the reference", evidenceIcon: "✅" },
  "missing-prediction": { label: "Missing prediction", detail: "Only in the reference" },
  "missing-reference": { label: "Missing reference", detail: "Only in the prediction", evidenceIcon: "❌" },
};

/**
 * List the immediate children of an aligned comparison node in display order.
 * @param {Object} node Comparison subtree.
 * @returns {Object[]} Children, including both alternatives for a disagreement.
 */
export function comparisonChildren(node) {
  switch (node.kind) {
    case "object": return Object.values(node.fields);
    case "array": return node.items;
    case "alternatives": return [node.prediction, node.reference];
    case "leaf": return [];
  }
}

/** Only non-null prediction leaves can be selected or linked to evidence. */
export function isPredictedValue(node) {
  return node.kind === "leaf" && node.prediction_path !== undefined && node.value !== null;
}

/**
 * Index predicted values before rendering so evidence can link to the original leaves.
 * @param {Object | null} comparison Full document comparison, when available.
 * @returns {Function} Look up the original comparison leaf for an evidence item's prediction path.
 */
export function createPredictionLookup(comparison) {
  const leaves = new Map();

  /** Follow the comparison tree, including both sides of a disagreement. */
  function visit(node) {
    if (isPredictedValue(node)) {
      leaves.set(JSON.stringify(node.prediction_path), node);
    } else {
      for (const child of comparisonChildren(node)) visit(child);
    }
  }

  if (comparison) visit(comparison);
  return (path) => path === null ? undefined : leaves.get(JSON.stringify(path));
}

/**
 * Filter the enclosing structure while reusing the original matching leaves.
 * Ratings and navigation both identify leaves by object identity.
 * @param {Object} node Comparison subtree from the export.
 * @param {string} status Leaf status to show.
 * @returns {Object | undefined} Filtered subtree, if it contains a matching leaf.
 */
export function filterComparison(node, status) {
  if (node.kind === "leaf") return node.status === status ? node : undefined;
  if (node.kind === "object") {
    const fields = Object.entries(node.fields).flatMap(([key, child]) => {
      const match = filterComparison(child, status);
      return match ? [[key, match]] : [];
    });
    return fields.length ? { ...node, fields: Object.fromEntries(fields) } : undefined;
  }
  if (node.kind === "alternatives") {
    const prediction = filterComparison(node.prediction, status);
    const reference = filterComparison(node.reference, status);
    return prediction && reference ? { ...node, prediction, reference } : (prediction ?? reference);
  }
  const items = node.items.map((child) => filterComparison(child, status)).filter(Boolean);
  return items.length ? { ...node, items } : undefined;
}
