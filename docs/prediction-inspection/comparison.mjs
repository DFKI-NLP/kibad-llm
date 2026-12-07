/** Compare a document's saved prediction and reference. */

import { isRecord, recordKey, valueAtPath } from "./inspection.mjs";

const trendIdentity = ["Hauptgruppe_RoteListen", "Lebensraum", "Antwortvariable"];
const recordIdentities = new Map([
  ["ecosystem_type", [["term"]]],
  ["taxa", [["scientific_name"], ["german_name"]]],
  ["organism_trends", [[...trendIdentity, "Trend"], trendIdentity]],
]);

function identityKey(value, fields) {
  if (!isRecord(value)) return undefined;
  const parts = fields.map((field) => value[field]);
  return parts.every((part) => part != null && part !== "") ? JSON.stringify(parts) : undefined;
}

function positionsByKey(entries, keyFor) {
  const positions = new Map();
  for (const [index, value] of entries) {
    const key = keyFor(value);
    if (key === undefined) continue;
    if (!positions.has(key)) positions.set(key, []);
    positions.get(key).push(index);
  }
  return positions;
}

function alignItems(prediction, reference, field) {
  const pairs = prediction.map((value) => [value, undefined]);
  const left = new Map(prediction.entries());
  const right = new Map(reference.entries());

  function match(keyFor, unique) {
    const references = positionsByKey(right, keyFor);
    for (const [key, predicted] of positionsByKey(left, keyFor)) {
      const expected = references.get(key) ?? [];
      if (unique && (predicted.length !== 1 || expected.length !== 1)) continue;
      for (let index = 0; index < Math.min(predicted.length, expected.length); index++) {
        const p = predicted[index];
        const r = expected[index];
        pairs[p][1] = right.get(r);
        left.delete(p);
        right.delete(r);
      }
    }
  }

  match(recordKey, false);
  for (const fields of recordIdentities.get(field) ?? []) {
    match((value) => identityKey(value, fields), true);
  }
  for (const value of right.values()) pairs.push([undefined, value]);
  return pairs;
}

function compare(prediction, reference, hasReference, path) {
  const p = prediction ?? undefined;
  const r = reference ?? undefined;
  const value = p ?? r;
  if (Array.isArray(value) && (p === undefined || r === undefined || Array.isArray(r))) {
    // Alignment keeps prediction positions and appends reference-only entries.
    const items = alignItems(p ?? [], r ?? [], path.at(-1))
      .map(([left, right], index) => compare(left, right, hasReference, [...path, index]));
    return { kind: "array", items };
  }
  if (isRecord(value) && (p === undefined || r === undefined || isRecord(r))) {
    const keys = new Set([...Object.keys(p ?? {}), ...Object.keys(r ?? {})]);
    const fields = [...keys].map((key) => [
      key,
      compare(valueAtPath(p, [key]), valueAtPath(r, [key]), hasReference, [...path, key]),
    ]);
    return { kind: "object", fields };
  }
  if (p !== undefined && r !== undefined && p !== r) {
    return {
      kind: "alternatives",
      items: [compare(p, undefined, hasReference, path), compare(undefined, r, hasReference, path)],
    };
  }

  let status;
  if (hasReference && value !== undefined) {
    if (p === undefined) status = "missing-prediction";
    else if (r === undefined) status = "missing-reference";
    else status = "correct";
  }
  return { kind: "leaf", value: value ?? null, status, predictionPath: p === undefined ? undefined : path };
}

/** Build the comparison tree when either side has data. */
export function comparisonView({ prediction, reference }) {
  const hasReference = reference !== undefined;
  if (prediction === null && !hasReference) return undefined;
  return compare(prediction, reference, hasReference, []);
}

/** Keep matching leaves and their enclosing fields, with the original prediction paths. */
export function filterComparison(node, status) {
  if (node.kind === "leaf") return node.status === status ? node : undefined;
  if (node.kind === "object") {
    const fields = node.fields.flatMap(([key, child]) => {
      const match = filterComparison(child, status);
      return match ? [[key, match]] : [];
    });
    return fields.length ? { ...node, fields } : undefined;
  }
  const items = node.items.map((child) => filterComparison(child, status)).filter(Boolean);
  if (node.kind === "alternatives" && items.length === 1) return items[0];
  return items.length ? { ...node, items } : undefined;
}
