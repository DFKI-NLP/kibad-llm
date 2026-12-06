/** Project request evidence onto the full document. */

import { valueAtPath } from "./inspection.mjs";

/** Resolve extracted values and offset evidence spans into the full source. */
export function documentEvidence(document) {
  return document.requests.flatMap((request) => request.evidence.map((item) => ({
    ...item,
    path: item.path.filter((part) => typeof part === "string"),
    value: valueAtPath(request.extraction, item.path),
    spans: item.spans.map(([start, end]) => [request.start + start, request.start + end]),
  })));
}
