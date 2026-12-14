/** Project request evidence onto the full document and link it to comparison leaves. */

import { createPredictionLookup } from "./comparison.mjs";
import { valueAtPath } from "./inspection.mjs";

/**
 * Resolve extracted values and offset evidence spans into the full source.
 * @param {Object} document Inspection document with its saved extraction requests.
 * @returns {Object[]} Evidence with document offsets and the corresponding prediction leaf, if any.
 */
export function documentEvidence(document) {
  const predictionAt = createPredictionLookup(document.comparison);
  return document.requests.flatMap((request) => request.evidence.map((item) => {
    const value = valueAtPath(request.extraction, item.extraction_path);
    return {
      ...item,
      path: item.extraction_path.filter((part) => typeof part === "string"),
      value,
      predictionLeaf: predictionAt(item.prediction_path),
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
 * @param {Object} leaf Selected prediction leaf from the document comparison.
 * @param {Object[]} evidence Evidence linked to the same comparison.
 * @returns {Object[]} Entries identifying the evidence and its source span when available.
 */
export function evidenceForValue(leaf, evidence) {
  const matches = evidence.flatMap(({ predictionLeaf, anchor, spans }, index) => {
    if (predictionLeaf !== leaf) return [];
    if (!spans.length) return [{ index, anchor }];
    return spans.map((span) => ({ index, anchor, span }));
  });
  return matches.sort((a, b) =>
    (a.span?.[0] ?? Number.MAX_SAFE_INTEGER) - (b.span?.[0] ?? Number.MAX_SAFE_INTEGER)
  );
}
