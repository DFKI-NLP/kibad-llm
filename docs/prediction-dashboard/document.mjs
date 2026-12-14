/** Project request evidence onto the full document and index it by prediction path. */

import { valueAtPath } from "./inspection.mjs";

/**
 * Resolve extracted values and offset evidence spans into the full source.
 * @param {Object} document Inspection document with its saved extraction requests.
 * @returns {Object[]} Evidence entries with document offsets and prediction path keys.
 */
export function documentEvidence(document) {
  return document.requests.flatMap((request) => request.evidence.map((item) => {
    const value = valueAtPath(request.extraction, item.extraction_path);
    return {
      ...item,
      path: item.extraction_path.filter((part) => typeof part === "string"),
      value,
      key: item.prediction_path === null ? undefined : JSON.stringify(item.prediction_path),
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
 * @param {Array<string | number>} path Original path of the selected value.
 * @param {Object[]} evidence Evidence with document offsets and prediction path keys.
 * @returns {Object[]} Entries identifying the evidence and its source span when available.
 */
export function evidenceForValue(path, evidence) {
  const key = JSON.stringify(path);
  const matches = evidence.flatMap(({ key: evidenceKey, anchor, spans }, index) => {
    if (evidenceKey !== key) return [];
    if (!spans.length) return [{ index, anchor }];
    return spans.map((span) => ({ index, anchor, span }));
  });
  return matches.sort((a, b) =>
    (a.span?.[0] ?? Number.MAX_SAFE_INTEGER) - (b.span?.[0] ?? Number.MAX_SAFE_INTEGER)
  );
}
