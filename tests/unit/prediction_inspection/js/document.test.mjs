/** Test evidence projected into the full document. */

import assert from "node:assert/strict";
import test from "node:test";

import {
  documentEvidence, evidenceForValue, evidenceValueKey, groupEvidenceByQuote,
} from "../../../../docs/prediction-inspection/document.mjs";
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

test("keeps evidence for a request value that is absent from the final prediction", () => {
  const [evidence] = documentEvidence({
    prediction: { taxa: [{ german_name: "fern" }] },
    requests: [{
      start: 0,
      extraction: { taxa: [{ german_name: "fern" }, { german_name: "moss" }] },
      evidence: [
        { path: ["taxa", 1, "german_name"], anchor: "mosses", spans: [], confidence: 4, reference_match: false },
      ],
    }],
  });
  assert.deepEqual(evidence.path, ["taxa", "german_name"]);
  assert.equal(evidence.value, "moss");
  assert.equal(evidence.anchor, "mosses");
  assert.deepEqual(evidence.spans, []);
  assert.equal(evidence.confidence, 4);
  assert.equal(evidence.reference_match, false);
});

test("groups every selected entry under its exact quote in first appearance order", () => {
  const evidence = [
    { anchor: "pond" },
    { anchor: "pond margin" },
    { anchor: "pond" },
    { anchor: "Pond" },
    { anchor: "pond" },
  ];
  assert.deepEqual([...groupEvidenceByQuote(evidence, [1, 0, 3, 2])], [
    ["pond margin", [1]],
    ["pond", [0, 2]],
    ["Pond", [3]],
  ]);
  assert.equal(groupEvidenceByQuote(evidence, []).size, 0);
});

test("lists every matching occurrence in source order followed by unmatched anchors", () => {
  const prediction = { habitat: ["forest", "pond"], climate: "forest" };
  const evidence = documentEvidence({ requests: [
    { start: 20, extraction: { habitat: ["pond", "forest"] }, evidence: [
      { path: ["habitat", 1], anchor: "forest", spans: [[2, 8], [11, 17]] },
      { path: ["habitat", 1], anchor: "woodland", spans: [] },
    ] },
    { start: 0, extraction: { habitat: ["forest"], climate: "forest" }, evidence: [
      { path: ["habitat", 0], anchor: "forest", spans: [[3, 9]] },
      { path: ["climate"], anchor: "forest", spans: [[3, 9]] },
    ] },
  ] });

  assert.deepEqual(evidenceForValue(prediction, ["habitat", 0], evidence), [
    { index: 2, anchor: "forest", span: [3, 9] },
    { index: 0, anchor: "forest", span: [22, 28] },
    { index: 0, anchor: "forest", span: [31, 37] },
    { index: 1, anchor: "woodland" },
  ]);
  assert.deepEqual(evidenceForValue(prediction, ["habitat", 1], evidence), []);
});

test("keeps the same leaf in different records tied to its own evidence", () => {
  const trend = { Hauptgruppe_RoteListen: "ferns", Trend: "increase" };
  const prediction = {
    organism_trends: [
      { ...trend, Lebensraum: "woodland" },
      { ...trend, Lebensraum: "pond" },
    ],
  };
  const evidence = documentEvidence({ requests: [
    { start: 0, extraction: { organism_trends: [
      { Lebensraum: "pond", ...trend },
      { Lebensraum: "woodland", Untergruppe_RoteListen: null, ...trend },
    ] }, evidence: [
      { path: ["organism_trends", 0, "Trend"], anchor: "pond ferns recovered", spans: [[0, 20]] },
      { path: ["organism_trends", 1, "Trend"], anchor: "woodland ferns increased", spans: [[22, 46]] },
    ] },
  ] });

  assert.deepEqual(evidenceForValue(prediction, ["organism_trends", 0, "Trend"], evidence), [
    { index: 1, anchor: "woodland ferns increased", span: [22, 46] },
  ]);
  assert.deepEqual(evidenceForValue(prediction, ["organism_trends", 1, "Trend"], evidence), [
    { index: 0, anchor: "pond ferns recovered", span: [0, 20] },
  ]);
  assert.equal(evidence[0].key, evidenceValueKey(prediction, ["organism_trends", 1, "Trend"], "increase"));
  assert.equal(evidence[1].key, evidenceValueKey(prediction, ["organism_trends", 0, "Trend"], "increase"));
  assert.notEqual(evidence[0].key, evidence[1].key);
});

test("distinguishes values in conflicting single-record extractions", () => {
  const prediction = { location: { country: "Germany", town: "Berlin" } };
  const evidence = documentEvidence({ requests: [
    { start: 0, extraction: { location: { country: "Germany", town: "Bremen" } }, evidence: [
      { path: ["location", "country"], anchor: "Germany", spans: [[0, 7]] },
    ] },
  ] });
  assert.deepEqual(evidenceForValue(prediction, ["location", "country"], evidence), []);
});
