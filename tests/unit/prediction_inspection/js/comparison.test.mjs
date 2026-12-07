/** Test the merged view and status of each saved leaf value. */

import assert from "node:assert/strict";
import test from "node:test";

import { comparisonView, filterComparison } from "../../../../docs/prediction-inspection/comparison.mjs";

function leaves(node) {
  if (node.kind === "leaf") return [[node.value, node.status]];
  const children = node.kind === "object" ? node.fields.map(([, value]) => value) : node.items;
  return children.flatMap(leaves);
}

test("pairs reordered scalar entries once and shows values each side is missing", () => {
  const view = comparisonView({
    prediction: { habitat: ["forest", "pond", "forest", "meadow"] },
    reference: { habitat: ["pond", "river", "forest"] },
  });
  assert.deepEqual(leaves(view), [
    ["forest", "correct"],
    ["pond", "correct"],
    ["forest", "missing-reference"],
    ["meadow", "missing-reference"],
    ["river", "missing-prediction"],
  ]);
  const { habitat } = Object.fromEntries(view.fields);
  assert.deepEqual(habitat.items.map((item) => item.predictionPath), [
    ["habitat", 0], ["habitat", 1], ["habitat", 2], ["habitat", 3], undefined,
  ]);
});

test("distinguishes an unavailable reference, empty reference, and absent prediction", () => {
  const prediction = { habitat: ["forest"], species_group: null };
  assert.deepEqual(leaves(comparisonView({ prediction })), [
    ["forest", undefined], [null, undefined],
  ]);
  assert.deepEqual(leaves(comparisonView({ prediction, reference: {} })), [
    ["forest", "missing-reference"], [null, undefined],
  ]);
  assert.deepEqual(leaves(comparisonView({ prediction: null, reference: prediction })), [
    ["forest", "missing-prediction"], [null, undefined],
  ]);
  assert.equal(comparisonView({ prediction: null }), undefined);
});

test("pairs records with reordered keys and omitted null fields even without an identifier", () => {
  const view = comparisonView({
    prediction: { taxa: [{ species_group: "plants", taxonomic_rank: "family", scientific_name: null }] },
    reference: { taxa: [{ german_name: null, taxonomic_rank: "family", species_group: "plants" }] },
  });
  assert.deepEqual(leaves(view).filter(([value]) => value !== null), [
    ["plants", "correct"], ["family", "correct"],
  ]);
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
  });
  const { taxa } = Object.fromEntries(view.fields);
  assert.deepEqual(taxa.items.map(leaves), [
    [["fern", "correct"], ["plants", "missing-reference"]],
    [["pine", "missing-reference"], ["plants", "missing-reference"]],
    [["oak", "missing-prediction"], ["plants", "missing-prediction"]],
  ]);
});

test("aligns both exact and differing Wald trends in the document", () => {
  const fern = { Hauptgruppe_RoteListen: "fern", Lebensraum: "woodland", Antwortvariable: "abundance" };
  const predicted = { ...fern, Trend: "decline" };
  const shared = { ...fern, Trend: "increase" };
  const view = comparisonView({
    prediction: { organism_trends: [predicted, shared] },
    reference: { organism_trends: [shared, { ...fern, Trend: "stable" }] },
  });
  const { organism_trends: trends } = Object.fromEntries(view.fields);
  assert.equal(trends.items.length, 2);
  assert.deepEqual(leaves(trends.items[0]), [
    ["fern", "correct"],
    ["woodland", "correct"],
    ["abundance", "correct"],
    ["decline", "missing-reference"],
    ["stable", "missing-prediction"],
  ]);
  assert.deepEqual(leaves(trends.items[1]), [
    ["fern", "correct"],
    ["woodland", "correct"],
    ["abundance", "correct"],
    ["increase", "correct"],
  ]);
  const { Trend: differingTrend } = Object.fromEntries(trends.items[0].fields);
  const { Trend: sharedTrend } = Object.fromEntries(trends.items[1].fields);
  assert.deepEqual(differingTrend.items.map((item) => item.predictionPath), [
    ["organism_trends", 0, "Trend"], undefined,
  ]);
  assert.deepEqual(sharedTrend.predictionPath, ["organism_trends", 1, "Trend"]);
});

test("does not guess at an ambiguous compound pairing", () => {
  const view = comparisonView({
    prediction: { taxa: [{ german_name: "fern", scientific_name: "A" },
      { german_name: "fern", scientific_name: "B" }] },
    reference: { taxa: [{ german_name: "fern", scientific_name: "C" }] },
  });
  const { taxa } = Object.fromEntries(view.fields);
  assert.equal(taxa.items.length, 3);
  assert.deepEqual(taxa.items.map((item) => leaves(item)[0]), [
    ["fern", "missing-reference"], ["fern", "missing-reference"], ["fern", "missing-prediction"],
  ]);
});

test("filters nested values without changing saved array indices", () => {
  const view = comparisonView({
    prediction: { taxa: [{ german_name: "oak" }, { german_name: "fern", species_group: "plants" }] },
    reference: { taxa: [{ german_name: "fern" }] },
  });
  const correct = filterComparison(view, "correct");
  assert.deepEqual(leaves(correct), [["fern", "correct"]]);
  const { taxa } = Object.fromEntries(correct.fields);
  const { german_name: fern } = Object.fromEntries(taxa.items[0].fields);
  assert.deepEqual(fern.predictionPath, ["taxa", 1, "german_name"]);
  assert.equal(filterComparison(view, "missing-prediction"), undefined);
  assert.equal(leaves(view).length, 3);
});

test("keeps the surviving side of a conflict and removes unrelated fields", () => {
  const view = comparisonView({
    prediction: { trend: "decline", habitat: "pond", taxon: null },
    reference: { trend: "stable", habitat: "pond", taxon: null },
  });
  for (const [status, value] of [["missing-prediction", "stable"], ["missing-reference", "decline"]]) {
    const filtered = filterComparison(view, status);
    assert.deepEqual(filtered.fields.map(([field, node]) => [field, node.kind, node.value]), [
      ["trend", "leaf", value],
    ]);
  }
});
