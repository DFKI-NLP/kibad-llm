/** Compare saved predictions and references at document, field, or record scope. */

import { matchingRecords, recordKey } from "./document.mjs";
import { isRecord, valueAtPath } from "./inspection.mjs";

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

function compare(prediction, reference, hasReference, field) {
  const p = prediction ?? undefined;
  const r = reference ?? undefined;
  const value = p ?? r;
  if (Array.isArray(value) && (p === undefined || r === undefined || Array.isArray(r))) {
    const items = alignItems(p ?? [], r ?? [], field)
      .map(([left, right]) => compare(left, right, hasReference));
    return { kind: "array", items };
  }
  if (isRecord(value) && (p === undefined || r === undefined || isRecord(r))) {
    const keys = new Set([...Object.keys(p ?? {}), ...Object.keys(r ?? {})]);
    const fields = [...keys].map((key) => [
      key,
      compare(valueAtPath(p, [key]), valueAtPath(r, [key]), hasReference, key),
    ]);
    return { kind: "object", fields };
  }
  if (p !== undefined && r !== undefined && p !== r) {
    return {
      kind: "alternatives",
      items: [compare(p, undefined, hasReference, field), compare(undefined, r, hasReference, field)],
    };
  }

  let status;
  if (hasReference && value !== undefined) {
    if (p === undefined) status = "missing-prediction";
    else if (r === undefined) status = "missing-reference";
    else status = "correct";
  }
  return { kind: "leaf", value: value ?? null, status };
}

function fieldItems(value) {
  if (value === undefined) return [];
  return Array.isArray(value) ? value : [value];
}

export function comparisonView(document, mode, evidence) {
  const hasReference = document.reference !== undefined;
  if (mode === "full") {
    if (document.prediction === null && !hasReference) return undefined;
    return compare(document.prediction, document.reference, hasReference);
  }
  if (evidence?.field === undefined) return undefined;

  const field = evidence.field;
  const prediction = valueAtPath(document.prediction, [field]);
  const reference = valueAtPath(document.reference, [field]);
  if (mode === "field") {
    if (prediction === undefined && reference === undefined) return undefined;
    return compare(prediction, reference, hasReference, field);
  }

  const predicted = new Set(matchingRecords(document.prediction, evidence));
  const expected = new Set(matchingRecords(document.reference, evidence, true));
  const pairs = evidence.fieldItem
    ? alignItems(fieldItems(prediction), fieldItems(reference), field)
    : [[prediction, reference]];
  // Slice the aligned field so a record keeps its counterpart even when the selected leaf differs.
  const items = pairs.filter(([left, right]) => predicted.has(left) || expected.has(right))
    .map(([left, right]) => compare(left, right, hasReference));
  if (items.length <= 1) return items[0];
  return { kind: "array", items };
}
