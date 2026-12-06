/** Test the merged view and status of each saved leaf value. */

import assert from "node:assert/strict";
import test from "node:test";

import { comparisonView } from "../../../../docs/prediction-inspection/comparison.mjs";
import { documentEvidence } from "../../../../docs/prediction-inspection/document.mjs";

function leaves(node) {
  if (node.kind === "leaf") return [[node.value, node.status]];
  const children = node.kind === "object" ? node.fields.map(([, value]) => value) : node.items;
  return children.flatMap(leaves);
}

test("pairs reordered scalar entries once and shows values each side is missing", () => {
  const view = comparisonView({
    prediction: { habitat: ["forest", "pond", "forest", "meadow"] },
    reference: { habitat: ["pond", "river", "forest"] },
  }, "full");
  assert.deepEqual(leaves(view), [
    ["forest", "correct"],
    ["pond", "correct"],
    ["forest", "missing-reference"],
    ["meadow", "missing-reference"],
    ["river", "missing-prediction"],
  ]);
});

test("distinguishes an unavailable reference, empty reference, and absent prediction", () => {
  const prediction = { habitat: ["forest"], species_group: null };
  assert.deepEqual(leaves(comparisonView({ prediction }, "full")), [
    ["forest", undefined], [null, undefined],
  ]);
  assert.deepEqual(leaves(comparisonView({ prediction, reference: {} }, "full")), [
    ["forest", "missing-reference"], [null, undefined],
  ]);
  assert.deepEqual(leaves(comparisonView({ prediction: null, reference: prediction }, "full")), [
    ["forest", "missing-prediction"], [null, undefined],
  ]);
  assert.equal(comparisonView({ prediction: null }, "full"), undefined);
});

test("aligns a partial taxon record and leaves unrelated records separate", () => {
  const view = comparisonView({
    prediction: { taxa: [
      { german_name: "fern", species_group: "plants" },
      { german_name: "pine", species_group: "plants" },
    ] },
    reference: { taxa: [
      { german_name: "oak", species_group: "plants" },
      { german_name: "fern" },
    ] },
  }, "field", { field: "taxa" });
  assert.deepEqual(view.items.map(leaves), [
    [["fern", "correct"], ["plants", "missing-reference"]],
    [["pine", "missing-reference"], ["plants", "missing-reference"]],
    [["oak", "missing-prediction"], ["plants", "missing-prediction"]],
  ]);
});

test("keeps the reference counterpart in Record even when the selected Wald leaf differs", () => {
  const fern = { Hauptgruppe_RoteListen: "fern", Lebensraum: "woodland", Antwortvariable: "abundance" };
  const predicted = { ...fern, Trend: "decline" };
  const shared = { ...fern, Trend: "increase" };
  const document = {
    prediction: { organism_trends: [predicted, shared] },
    reference: { organism_trends: [shared, { ...fern, Trend: "stable" }] },
    requests: [{
      start: 0,
      extraction: { organism_trends: [predicted] },
      evidence: [{ path: ["organism_trends", 0, "Trend"], spans: [], reference_match: false }],
    }],
  };
  const [evidence] = documentEvidence(document);
  const record = comparisonView(document, "record", evidence);
  assert.deepEqual(leaves(record), [
    ["fern", "correct"],
    ["woodland", "correct"],
    ["abundance", "correct"],
    ["decline", "missing-reference"],
    ["stable", "missing-prediction"],
  ]);
  const field = comparisonView(document, "field", evidence);
  assert.equal(field.items.length, 2);
  assert.deepEqual(leaves(field.items[0]), leaves(record));
  assert(leaves(field.items[1]).every(([, status]) => status === "correct"));
});

test("does not guess at an ambiguous compound pairing", () => {
  const view = comparisonView({
    prediction: { taxa: [{ german_name: "fern", scientific_name: "A" },
      { german_name: "fern", scientific_name: "B" }] },
    reference: { taxa: [{ german_name: "fern", scientific_name: "C" }] },
  }, "field", { field: "taxa" });
  assert.equal(view.items.length, 3);
  assert.deepEqual(view.items.map((item) => leaves(item)[0]), [
    ["fern", "missing-reference"], ["fern", "missing-reference"], ["fern", "missing-prediction"],
  ]);
});
