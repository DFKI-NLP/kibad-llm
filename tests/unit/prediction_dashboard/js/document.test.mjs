/** Test evidence projected into the full document. */

import assert from "node:assert/strict";
import test from "node:test";

import { evidenceButtons } from "../../../../docs/prediction-dashboard/details.mjs";
import {
  documentEvidence, evidenceForValue, evidenceValueKey, groupEvidenceByQuote,
} from "../../../../docs/prediction-dashboard/document.mjs";
import { sourceFieldPalette } from "../../../../docs/prediction-dashboard/source-colors.mjs";
import { evidenceSegments, renderSource } from "../../../../docs/prediction-dashboard/source.mjs";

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

test("previews distinct linked fields and shows confidence and status on evidence entries", (t) => {
  /** Stub only the element operations used during evidence rendering. */
  const element = () => ({
    dataset: {},
    attributes: new Map(),
    style: { setProperty() {} },
    setAttribute(name, value) { this.attributes.set(name, value); },
    toggleAttribute() {},
    addEventListener() {},
    append() {},
    replaceChildren() {},
  });
  globalThis.document = { createElement: element, createDocumentFragment: element };
  t.after(() => { delete globalThis.document; });

  const input = { requests: [{
    start: 0,
    extraction: { habitat: ["pond margin", "pond"], taxa: "beetles" },
    evidence: [
      { path: ["habitat", 0], anchor: "pond margin", spans: [[0, 11]], confidence: 4 },
      { path: ["habitat", 1], anchor: "pond", spans: [[0, 4]], confidence: 5 },
      { path: ["taxa"], anchor: "pond", spans: [[0, 4]] },
      { path: ["taxa"], anchor: "water beetles", spans: [], confidence: 0.6 },
    ],
  }] };
  const evidence = documentEvidence(input);
  evidence[1].comparisonStatus = "correct";
  const [{ mark }, { mark: margin }] = renderSource({
    container: element(),
    legend: element(),
    characters: Array.from("pond margin"),
    evidence,
    palette: sourceFieldPalette([input]),
    selectHighlight() {},
  });
  assert.equal(mark.dataset.tooltip, "2 overlapping quotes · habitat, taxa");
  assert.equal(mark.attributes.get("aria-description"), mark.dataset.tooltip);
  assert.equal(margin.dataset.tooltip, "habitat");

  const [matched, unmatched] = evidenceButtons(evidence, [1, 3], () => {});
  assert.equal(matched.textContent, "habitat · pond · Confidence 5/5 · Correct");
  assert.equal(unmatched.textContent, "taxa · beetles · No source match · Confidence 0.6");
  assert.equal(matched.dataset.tooltip, undefined);
  assert.equal(unmatched.dataset.tooltip, undefined);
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
