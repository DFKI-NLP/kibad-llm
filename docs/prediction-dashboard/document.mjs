/** Project request evidence onto the full document and match it to predictions. */

import { isRecord, recordKey, valueAtPath } from "./inspection.mjs";

/**
 * Identify a leaf by field, value, and enclosing records, regardless of list position.
 * @param {*} extraction Request extraction or saved document prediction.
 * @param {Array<string | number>} path Object keys and array indices locating the leaf.
 * @param {*} value Resolved value at the path.
 * @returns {string | undefined} Match key for a non-null scalar.
 */
export function evidenceValueKey(extraction, path, value) {
  if (value == null || typeof value === "object") return undefined;
  const fields = path.map((part, index) => typeof part === "number"
    ? [recordKey(valueAtPath(extraction, path.slice(0, index + 1)))] : part);
  const fieldValue = valueAtPath(extraction, path.slice(0, 1));
  const compound = isRecord(fieldValue) ? recordKey(fieldValue) : undefined;
  return JSON.stringify([fields, value, compound]);
}

/**
 * Resolve extracted values and offset evidence spans into the full source.
 * @param {Object} document Inspection document with its saved extraction requests.
 * @returns {Object[]} Evidence entries with document offsets and value match keys.
 */
export function documentEvidence(document) {
  return document.requests.flatMap((request) => request.evidence.map((item) => {
    const value = valueAtPath(request.extraction, item.path);
    return {
      ...item,
      path: item.path.filter((part) => typeof part === "string"),
      value,
      key: evidenceValueKey(request.extraction, item.path, value),
      spans: item.spans.map(([start, end]) => [request.start + start, request.start + end]),
    };
  }));
}

/**
 * Group selected evidence indices by their exact quote, in first appearance order.
 * @param {Object[]} evidence Evidence in document order.
 * @param {Iterable<number>} indices Evidence indices to group.
 * @returns {Map<string, number[]>} Indices grouped by anchor text.
 */
export function groupEvidenceByQuote(evidence, indices) {
  const groups = new Map();
  for (const index of indices) {
    const { anchor } = evidence[index];
    if (!groups.has(anchor)) groups.set(anchor, []);
    groups.get(anchor).push(index);
  }
  return groups;
}

/**
 * List a predicted value's evidence occurrences in source order, then unmatched anchors.
 * @param {Object} prediction Saved document prediction.
 * @param {Array<string | number>} path Original path of the selected value.
 * @param {Object[]} evidence Evidence with document offsets and value match keys.
 * @returns {Object[]} Entries identifying the evidence and its source span when available.
 */
export function evidenceForValue(prediction, path, evidence) {
  const key = evidenceValueKey(prediction, path, valueAtPath(prediction, path));
  if (key === undefined) return [];
  const matches = evidence.flatMap(({ key: evidenceKey, anchor, spans }, index) => {
    if (evidenceKey !== key) return [];
    if (!spans.length) return [{ index, anchor }];
    return spans.map((span) => ({ index, anchor, span }));
  });
  return matches.sort((a, b) =>
    (a.span?.[0] ?? Number.MAX_SAFE_INTEGER) - (b.span?.[0] ?? Number.MAX_SAFE_INTEGER)
  );
}
