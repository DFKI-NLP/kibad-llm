/** Keep matching leaves and their enclosing fields, with the original prediction paths. */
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
