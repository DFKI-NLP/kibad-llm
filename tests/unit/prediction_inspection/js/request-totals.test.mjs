/** Test coverage and totals across backend-native request metadata. */

import assert from "node:assert/strict";
import test from "node:test";

import { requestTotals } from "../../../../docs/prediction-inspection/request-totals.mjs";

test("sums numeric usage by path and preserves missing report coverage", () => {
  const { usage } = requestTotals([
    { metadata: { backend_metadata: { usage: {
      input_tokens: 70, details: { cached: 0 }, "details.cached": 50, array: [1], flag: true,
    } } } },
    { metadata: { backend_metadata: { usage: {
      input_tokens: 30, details: { cached: 10 }, array: [2, 5], flag: false, number: "9",
    } } } },
    { metadata: { backend_metadata: null } },
    {},
  ]);
  assert.deepEqual(usage, [
    { path: ["input_tokens"], total: 100, reports: 2 },
    { path: ["details", "cached"], total: 10, reports: 2 },
    { path: ["details.cached"], total: 50, reports: 1 },
    { path: ["array", 0], total: 3, reports: 2 },
    { path: ["array", 1], total: 5, reports: 1 },
  ]);
});

test("counts repeated errors and distinguishes an empty report from absent metadata", () => {
  const { errorCount, errorReports, errors } = requestTotals([
    { metadata: { errors: ["ParseError: truncated", "ParseError: truncated", "Timeout"] } },
    { metadata: { errors: [] } },
    { metadata: { error: null } },
    { metadata: { error: "Timeout" } },
    { metadata: { errors: null } },
    {},
  ]);
  assert.equal(errorCount, 4);
  assert.equal(errorReports, 4);
  assert.deepEqual([...errors], [["ParseError: truncated", 2], ["Timeout", 2]]);
});
