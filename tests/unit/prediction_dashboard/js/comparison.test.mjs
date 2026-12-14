/** Test filtering and rendering comparison trees supplied by the exporter. */

import assert from "node:assert/strict";
import test from "node:test";

import { createComparisonPanel } from "../../../../docs/prediction-dashboard/comparison-panel.mjs";
import { createPredictionLookup, filterComparison } from "../../../../docs/prediction-dashboard/comparison.mjs";

test("indexes only selectable prediction leaves, including predictions in disagreements", () => {
  const prediction = { kind: "leaf", value: false, prediction_path: ["present"], status: "missing-reference" };
  const reference = { kind: "leaf", value: true, reference_path: ["present"], status: "missing-prediction" };
  const predictionAt = createPredictionLookup({ kind: "object", fields: {
    present: { kind: "alternatives", prediction, reference },
    unknown: { kind: "leaf", value: null, prediction_path: ["unknown"], status: "ungraded" },
    empty: { kind: "array", items: [], prediction_path: ["empty"] },
  } });
  assert.strictEqual(predictionAt(["present"]), prediction);
  assert.equal(predictionAt(["unknown"]), undefined);
  assert.equal(predictionAt(["empty"]), undefined);
  assert.equal(predictionAt(null), undefined);
  assert.equal(createPredictionLookup(null)(["present"]), undefined);
});

test("filtering preserves the original leaf object and its saved array index", () => {
  const oak = { kind: "leaf", value: "oak", status: "missing-reference", prediction_path: ["records", 0] };
  const fern = { kind: "leaf", value: "fern", status: "correct", prediction_path: ["records", 1] };
  const records = { kind: "array", items: [oak, fern] };
  const view = { kind: "object", fields: { records } };
  const filtered = filterComparison(view, "correct");
  assert.deepEqual(filtered, {
    kind: "object", fields: { records: { kind: "array", items: [fern] } },
  });
  assert.strictEqual(filtered.fields.records.items[0], fern);
  assert.equal(filterComparison(view, "missing-prediction"), undefined);
  assert.deepEqual(records.items, [oak, fern]);
});

test("keeps the surviving side of a conflict and removes unrelated fields", () => {
  const decline = { kind: "leaf", value: "decline", status: "missing-reference", prediction_path: ["trend"] };
  const stable = { kind: "leaf", value: "stable", status: "missing-prediction" };
  const trend = { kind: "alternatives", prediction: decline, reference: stable };
  const habitat = { kind: "leaf", value: "pond", status: "correct", prediction_path: ["habitat"] };
  const view = { kind: "object", fields: { trend, habitat } };
  const prediction = filterComparison(view, "missing-reference");
  const reference = filterComparison(view, "missing-prediction");
  assert.deepEqual(prediction, { kind: "object", fields: { trend: decline } });
  assert.deepEqual(reference, { kind: "object", fields: { trend: stable } });
  assert.strictEqual(prediction.fields.trend, decline);
  assert.strictEqual(reference.fields.trend, stable);
});

test("places thumbs after commas and keeps each rated alternative on its own line", (t) => {
  /** Stub the element operations used by the comparison renderer. */
  const element = () => ({
    children: [],
    classList: { add() {} },
    dataset: {},
    append(...children) { this.children.push(...children); },
    replaceChildren(fragment) { this.children = fragment.children; },
    querySelectorAll: () => [],
    setAttribute() {},
    toggleAttribute() {},
    addEventListener() {},
  });
  globalThis.document = { createElement: element, createDocumentFragment: element };
  t.after(() => { delete globalThis.document; });

  const output = element();
  const panel = { querySelector: (selector) => selector === "#comparison-result" ? output : element() };
  const comparisonPanel = createComparisonPanel(panel, () => {}, () => {}, () => {});
  const leaf = (value) => ({ kind: "leaf", value, status: "ungraded" });
  const comparison = { kind: "object", fields: {
    taxa: { kind: "array", items: [
      leaf("Fern"),
      { kind: "object", fields: { name: leaf("Oak"), count: leaf(1) } },
    ] },
    trend: { kind: "alternatives", prediction: leaf("decline"), reference: leaf("stable") },
    note: leaf("sample"),
  } };
  const inspectionDocument = { prediction: {}, reference: {}, comparison };
  const text = () => output.children.map((child) =>
    typeof child === "string" ? child : child.className === "rating-controls" ? " 👍👎" : child.textContent,
  ).join("");

  comparisonPanel.render(inspectionDocument, new Map());
  assert.match(text(), /  "trend": "decline" \| "stable",\n/);

  comparisonPanel.setAssessment({ has: (node) => node.kind === "leaf", ratingFor: () => undefined });
  assert.deepEqual(text().split("\n"), [
    "{ 👍👎",
    '  "taxa": [ 👍👎',
    '    "Fern", 👍👎',
    "    { 👍👎",
    '      "name": "Oak", 👍👎',
    '      "count": 1 👍👎',
    "    }",
    "  ],",
    '  "trend": "decline" 👍👎',
    '  | "stable", 👍👎',
    '  "note": "sample" 👍👎',
    "}",
  ]);
});
