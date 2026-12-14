/** Test evidence projected into the full document. */

import assert from "node:assert/strict";
import test from "node:test";

import { createComparisonPanel } from "../../../../docs/prediction-dashboard/comparison-panel.mjs";
import { evidenceButtons } from "../../../../docs/prediction-dashboard/details.mjs";
import {
  documentEvidence, evidenceForValue, groupEvidenceByQuote,
} from "../../../../docs/prediction-dashboard/document.mjs";
import { sourceFieldPalette } from "../../../../docs/prediction-dashboard/source-colors.mjs";
import { evidenceSegments, renderSource } from "../../../../docs/prediction-dashboard/source.mjs";

test("projects all request spans into the full Unicode source", () => {
  const text = "🪲 pine\nfern";
  const evidence = documentEvidence({ requests: [
    { start: 0, extraction: { taxa: ["pine"] }, evidence: [
      { extraction_path: ["taxa", 0], prediction_path: null, anchor: "pine", spans: [[2, 6]] },
    ] },
    { start: 7, extraction: { taxa: ["fern"] }, evidence: [
      { extraction_path: ["taxa", 0], prediction_path: null, anchor: "fern", spans: [[0, 4]] },
      { extraction_path: ["taxa", 0], prediction_path: null, anchor: "missing", spans: [] },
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
      { extraction_path: ["habitat", 0], prediction_path: null, anchor: "pond margin", spans: [[0, 11]], confidence: 4 },
      { extraction_path: ["habitat", 1], prediction_path: null, anchor: "pond", spans: [[0, 4]], confidence: 5 },
      { extraction_path: ["taxa"], prediction_path: null, anchor: "pond", spans: [[0, 4]] },
      { extraction_path: ["taxa"], prediction_path: null, anchor: "water beetles", spans: [], confidence: 0.6 },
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
        { extraction_path: ["taxa", 1, "german_name"], prediction_path: null, anchor: "mosses", spans: [], confidence: 4 },
      ],
    }],
  });
  assert.deepEqual(evidence.path, ["taxa", "german_name"]);
  assert.equal(evidence.value, "moss");
  assert.equal(evidence.key, undefined);
  assert.equal(evidence.anchor, "mosses");
  assert.deepEqual(evidence.spans, []);
  assert.equal(evidence.confidence, 4);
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
  const evidence = documentEvidence({ requests: [
    { start: 20, extraction: { habitat: ["pond", "forest"] }, evidence: [
      { extraction_path: ["habitat", 1], prediction_path: ["habitat", 0], anchor: "forest", spans: [[2, 8], [11, 17]] },
      { extraction_path: ["habitat", 1], prediction_path: ["habitat", 0], anchor: "woodland", spans: [] },
    ] },
    { start: 0, extraction: { habitat: ["forest"], climate: "forest" }, evidence: [
      { extraction_path: ["habitat", 0], prediction_path: ["habitat", 0], anchor: "forest", spans: [[3, 9]] },
      { extraction_path: ["climate"], prediction_path: ["climate"], anchor: "forest", spans: [[3, 9]] },
    ] },
  ] });

  assert.deepEqual(evidenceForValue(["habitat", 0], evidence), [
    { index: 2, anchor: "forest", span: [3, 9] },
    { index: 0, anchor: "forest", span: [22, 28] },
    { index: 0, anchor: "forest", span: [31, 37] },
    { index: 1, anchor: "woodland" },
  ]);
  assert.deepEqual(evidenceForValue(["habitat", 1], evidence), []);
});

test("links duplicate records to their own quotes and statuses in both directions", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  /** Supply only the DOM operations used by the comparison panel and jump handler. */
  const element = () => ({
    dataset: {}, classList: { add() {} },
    querySelector: element, querySelectorAll: () => [],
    append() {}, replaceChildren() {}, contains() { return true; },
    setAttribute() {}, removeAttribute() {}, addEventListener() {}, focus() {}, scrollIntoView() {},
  });
  globalThis.document = { createElement: element, createDocumentFragment: element };
  t.after(() => { delete globalThis.document; });
  const prediction = { organism_trends: [{ Trend: "increase" }, { Trend: "increase" }] };
  const paths = [0, 1].map((i) => ["organism_trends", i, "Trend"]);
  const items = paths.map((prediction_path, i) => ({ kind: "object", fields: {
    Trend: { kind: "leaf", prediction_path, value: "increase", status: i ? "missing-reference" : "correct" },
  } }));
  const comparison = { kind: "object", fields: { organism_trends: { kind: "array", items } } };
  const evidence = documentEvidence({ requests: [{
    start: 0, extraction: prediction,
    evidence: paths.map((path, i) => ({
      extraction_path: path, prediction_path: path, anchor: i ? "rose" : "grew", spans: [[5 * i, 5 * i + 4]],
    })),
  }] });
  let selected;
  const panel = createComparisonPanel(element(), (leaf) => { selected = leaf; }, () => {});
  panel.render({ prediction, comparison, reference: {} }, new Map());
  for (const [i, path] of paths.entries()) {
    assert.deepEqual(evidenceForValue(path, evidence).map(({ index }) => index), [i]);
    assert.equal(panel.reveal(evidence[i].key), true);
    assert.deepEqual(selected.prediction_path, path);
    assert.equal(panel.statusForEvidence(evidence[i].key), items[i].fields.Trend.status);
  }
  t.mock.timers.tick(1700);
});
