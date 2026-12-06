/** Test document-relative evidence and matching against saved records. */

import assert from "node:assert/strict";
import test from "node:test";

import { documentEvidence, matchingRecords } from "../../../../docs/prediction-inspection/document.mjs";
import { evidenceSegments } from "../../../../docs/prediction-inspection/source.mjs";

test("projects all request spans into the full Unicode source", () => {
  const text = "🪲 pine\nfern";
  const evidence = documentEvidence({ requests: [
    { start: 0, extraction: { taxa: ["pine"] }, evidence: [
      { path: ["taxa", 0], anchor: "pine", spans: [[2, 6]] },
    ] },
    { start: 7, extraction: { taxa: ["fern"] }, evidence: [
      { path: ["taxa", 0], anchor: "fern", spans: [[0, 4]] },
      { path: ["taxa", 0], anchor: "missing", spans: [] },
    ] },
  ] });
  assert.deepEqual(evidence.map((item) => item.spans), [[[2, 6]], [[7, 11]], []]);
  assert.deepEqual(evidenceSegments(Array.from(text), evidence).map((part) => part.text), [
    "🪲 ", "pine", "\n", "fern",
  ]);
});

test("resolves reordered predictions by record content", () => {
  const fern = { german_name: "fern", species_group: "plants" };
  const prediction = { taxa: [{ german_name: "pine" }, fern], habitat: ["forest"] };
  const [evidence, dropped, scalar] = documentEvidence({ requests: [{
    start: 0,
    extraction: { taxa: [{ species_group: "plants", german_name: "fern", scientific_name: null },
      { german_name: "moss" }], habitat: ["forest"] },
    evidence: [
      { path: ["taxa", 0, "german_name"], spans: [] },
      { path: ["taxa", 1, "german_name"], spans: [] },
      { path: ["habitat", 0], spans: [] },
    ],
  }] });
  assert.deepEqual(matchingRecords(prediction, evidence), [fern]);
  assert.deepEqual(matchingRecords(prediction, dropped), []);
  assert.deepEqual(matchingRecords(prediction, scalar), ["forest"]);
});

test("shows all Core reference records with the selected leaf in the same field", () => {
  const reference = { taxa: [
    { german_name: "fern", scientific_name: "A" },
    { german_name: "pine" },
    { german_name: "fern", scientific_name: "B" },
  ] };
  const [evidence] = documentEvidence({ requests: [{
    start: 0, extraction: { taxa: [{ german_name: "fern", species_group: "plants" }] },
    evidence: [{ path: ["taxa", 0, "german_name"], spans: [], reference_match: true }],
  }] });
  assert.deepEqual(matchingRecords(reference, evidence, true), [
    reference.taxa[0], reference.taxa[2],
  ]);
  assert.deepEqual(matchingRecords(reference, { ...evidence, reference_match: false }, true), []);
});

test("matches the whole Wald relation and ignores subgroup for the reference", () => {
  const fern = { Hauptgruppe_RoteListen: "fern", Lebensraum: "woodland", Trend: "increase" };
  const reference = { organism_trends: [
    { ...fern, Lebensraum: "pond" },
    { ...fern, Untergruppe_RoteListen: "gold subgroup" },
  ] };
  const [evidence] = documentEvidence({ requests: [{
    start: 0,
    extraction: { organism_trends: [{ ...fern, Untergruppe_RoteListen: "predicted subgroup" }] },
    evidence: [{ path: ["organism_trends", 0, "Trend"], spans: [], reference_match: true }],
  }] });
  assert.deepEqual(matchingRecords(reference, evidence, true), [reference.organism_trends[1]]);
  assert.deepEqual(matchingRecords(reference, evidence), []);
});
