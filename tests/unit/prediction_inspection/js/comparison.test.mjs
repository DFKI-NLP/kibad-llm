/** Test filtering comparison trees supplied by the exporter. */

import assert from "node:assert/strict";
import test from "node:test";

import { filterComparison } from "../../../../docs/prediction-inspection/comparison.mjs";

test("filters nested values without changing saved array indices", () => {
  const oak = { kind: "leaf", value: "oak", status: "missing-reference", prediction_path: ["records", 0] };
  const fern = { kind: "leaf", value: "fern", status: "correct", prediction_path: ["records", 1] };
  const records = { kind: "array", items: [oak, fern] };
  const view = { kind: "object", fields: [["records", records]] };
  assert.deepEqual(filterComparison(view, "correct"), {
    kind: "object", fields: [["records", { kind: "array", items: [fern] }]],
  });
  assert.equal(filterComparison(view, "missing-prediction"), undefined);
  assert.deepEqual(records.items, [oak, fern]);
});

test("keeps the surviving side of a conflict and removes unrelated fields", () => {
  const decline = { kind: "leaf", value: "decline", status: "missing-reference", prediction_path: ["trend"] };
  const stable = { kind: "leaf", value: "stable", status: "missing-prediction" };
  const trend = { kind: "alternatives", prediction: decline, reference: stable };
  const habitat = { kind: "leaf", value: "pond", status: "correct", prediction_path: ["habitat"] };
  const view = { kind: "object", fields: [["trend", trend], ["habitat", habitat]] };
  assert.deepEqual(filterComparison(view, "missing-reference"), { kind: "object", fields: [["trend", decline]] });
  assert.deepEqual(filterComparison(view, "missing-prediction"), { kind: "object", fields: [["trend", stable]] });
});
