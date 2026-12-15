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
import { renderValueEvidence } from "../../../../docs/prediction-dashboard/value-evidence.mjs";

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

/** Stub only the element operations used during evidence rendering. */
function stubEvidenceElements(t) {
  const element = () => ({
    children: [],
    textContent: "",
    dataset: {},
    attributes: new Map(),
    style: { setProperty() {} },
    setAttribute(name, value) { this.attributes.set(name, value); },
    toggleAttribute() {},
    addEventListener(type, handler) { this[type] = handler; },
    append(...nodes) {
      for (const node of nodes) {
        this.textContent += typeof node === "string" ? node : node.textContent;
        if (typeof node !== "string") this.children.push(node);
      }
    },
    replaceChildren(...children) { this.children = children; },
  });
  globalThis.document = { createElement: element, createDocumentFragment: element };
  t.after(() => { delete globalThis.document; });
  return element;
}

test("previews linked fields on the source and shows indicators on the field entries", (t) => {
  const element = stubEvidenceElements(t);
  const pond = { kind: "leaf", prediction_path: ["habitat", 0], value: "pond", status: "correct" };
  const comparison = { kind: "object", fields: { habitat: { kind: "array", items: [pond] } } };
  const input = { comparison, requests: [{
    start: 0,
    extraction: { habitat: ["pond margin", "pond"], taxa: "beetles" },
    evidence: [
      { extraction_path: ["habitat", 0], prediction_path: null, anchor: "pond margin", spans: [[0, 11]], confidence: 4 },
      { extraction_path: ["habitat", 1], prediction_path: ["habitat", 0], anchor: "pond", spans: [[0, 4]], confidence: 5 },
      { extraction_path: ["taxa"], prediction_path: null, anchor: "pond", spans: [[0, 4]] },
      { extraction_path: ["taxa"], prediction_path: null, anchor: "water beetles", spans: [], confidence: 0.6 },
    ],
  }] };
  const evidence = documentEvidence(input);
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

  const [unlinked, matched, unmatched] = evidenceButtons(evidence, [0, 1, 3], () => {});
  assert.equal(unlinked.textContent, "habitat · pond margin ⭐⭐⭐⭐☆");
  assert.equal(matched.textContent, "habitat · pond ⭐⭐⭐⭐⭐ ✅");
  assert.equal(matched.children[0].attributes.get("aria-hidden"), "true");
  assert.equal(matched.attributes.get("aria-description"), "Confidence 5 of 5 · Correct");
  assert.equal(unmatched.textContent, "taxa · beetles · No source match · Confidence 0.6");
  assert.equal(matched.dataset.tooltip, undefined);
  assert.equal(unmatched.dataset.tooltip, undefined);
});

test("shows confidence and comparison icons on quotes without adding tooltips", (t) => {
  const element = stubEvidenceElements(t);
  const list = element();
  const panel = { querySelector: (selector) => selector === "ol" ? list : element() };
  const quotes = (status) => {
    const leaf = { prediction_path: ["habitat"], value: "pond", status };
    const evidence = [
      { predictionLeaf: leaf, anchor: "pond", spans: [[0, 4]], confidence: 1 },
      { predictionLeaf: leaf, anchor: "pool", spans: [] },
    ];
    renderValueEvidence(panel, leaf, evidenceForValue(leaf, evidence), () => {});
    return list.children.map((item) => item.children[0]);
  };
  const [matched, unmatched] = quotes("missing-reference");
  assert.equal(matched.textContent, "pond ⭐☆☆☆☆ ❌");
  assert.equal(matched.attributes.get("aria-description"), "Confidence 1 of 5 · Missing reference");
  assert.equal(matched.dataset.tooltip, undefined);
  assert.equal(unmatched.textContent, "pool · No source match ❌");

  assert.deepEqual(quotes("ungraded").map((button) => button.textContent), ["pond ⭐☆☆☆☆", "pool · No source match"]);
});

test("moves the pressed quote between occurrences and clears it on a new source selection", (t) => {
  const element = stubEvidenceElements(t);
  const list = element();
  const panel = { querySelector: (selector) => selector === "ol" ? list : element() };
  const leaf = { prediction_path: ["habitat"], value: "pond", status: "ungraded" };
  const evidence = [{ predictionLeaf: leaf, anchor: "pond", spans: [[0, 4], [9, 13]] }];
  const occurrences = evidenceForValue(leaf, evidence);
  const update = renderValueEvidence(panel, leaf, occurrences, (selected) => update(selected));
  const buttons = list.children.map((row) => row.children[0]);
  const pressed = () => buttons.map((button) => button.attributes.get("aria-pressed"));

  buttons[0].click();
  assert.deepEqual(pressed(), ["true", "false"]);
  buttons[1].click();
  assert.deepEqual(pressed(), ["false", "true"]);
  // Jumping back from the source supplies a new occurrence for the same item and span.
  update({ index: 0, item: evidence[0], span: evidence[0].spans[0] });
  assert.deepEqual(pressed(), ["true", "false"]);
  update(undefined);
  assert.deepEqual(pressed(), ["false", "false"]);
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
  assert.equal(evidence.predictionLeaf, undefined);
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
  const forest = { kind: "leaf", value: "forest", prediction_path: ["habitat", 0], status: "ungraded" };
  const pond = { kind: "leaf", value: "pond", prediction_path: ["habitat", 1], status: "ungraded" };
  const comparison = { kind: "object", fields: {
    habitat: { kind: "array", items: [forest, pond] },
    climate: { kind: "leaf", value: "forest", prediction_path: ["climate"], status: "ungraded" },
  } };
  const evidence = documentEvidence({ comparison, requests: [
    { start: 20, extraction: { habitat: ["pond", "forest"] }, evidence: [
      { extraction_path: ["habitat", 1], prediction_path: ["habitat", 0], anchor: "forest", spans: [[2, 8], [11, 17]] },
      { extraction_path: ["habitat", 1], prediction_path: ["habitat", 0], anchor: "woodland", spans: [] },
    ] },
    { start: 0, extraction: { habitat: ["forest"], climate: "forest" }, evidence: [
      { extraction_path: ["habitat", 0], prediction_path: ["habitat", 0], anchor: "forest", spans: [[3, 9]] },
      { extraction_path: ["climate"], prediction_path: ["climate"], anchor: "forest", spans: [[3, 9]] },
    ] },
  ] });

  assert.deepEqual(evidenceForValue(forest, evidence), [
    { index: 2, item: evidence[2], span: [3, 9] },
    { index: 0, item: evidence[0], span: [22, 28] },
    { index: 0, item: evidence[0], span: [31, 37] },
    { index: 1, item: evidence[1] },
  ]);
  assert.deepEqual(evidenceForValue(pond, evidence), []);
});

test("links duplicate records to their own quotes and restores All for a hidden target", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const [all, correct] = ["all", "correct"].map((comparisonFilter) => ({
    dataset: { comparisonFilter },
    setAttribute(name, value) { this[name] = value; },
    getAttribute(name) { return this[name]; },
    addEventListener(type, handler) { this[type] = handler; },
  }));
  /** Supply only the DOM operations used by the comparison panel and jump handler. */
  const element = () => ({
    dataset: {}, classList: { add() {} },
    querySelector: element, querySelectorAll: () => [all, correct],
    append() {}, replaceChildren() {}, contains() { return true; },
    setAttribute() {}, removeAttribute() {}, addEventListener() {}, focus() {}, scrollIntoView() {},
  });
  globalThis.document = { createElement: element, createDocumentFragment: element };
  t.after(() => { delete globalThis.document; });
  const prediction = { organism_trends: [{ Trend: "increase" }, { Trend: "increase" }] };
  const reference = { organism_trends: [{ Trend: "increase" }] };
  const paths = [0, 1].map((i) => ["organism_trends", i, "Trend"]);
  const items = paths.map((prediction_path, i) => ({ kind: "object", fields: {
    Trend: {
      kind: "leaf", prediction_path, value: "increase",
      ...(i === 0 ? { status: "correct", reference_path: paths[0] } : { status: "missing-reference" }),
    },
  } }));
  const comparison = { kind: "object", fields: { organism_trends: { kind: "array", items } } };
  const text = "grew and rose";
  const doc = { text, prediction, reference, comparison, requests: [{
    start: 0, end: text.length, extraction: prediction,
    evidence: [
      { extraction_path: paths[0], prediction_path: paths[0], anchor: "grew", spans: [[0, 4]] },
      { extraction_path: paths[1], prediction_path: paths[1], anchor: "rose", spans: [[9, 13]] },
    ],
  }] };
  const evidence = documentEvidence(doc);
  assert.deepEqual(evidence.map(({ predictionLeaf }) => predictionLeaf.status), ["correct", "missing-reference"]);

  let selected;
  const panel = createComparisonPanel(element(), (leaf) => { selected = leaf; }, () => {});
  panel.render(doc, new Map());
  correct.click();
  assert.equal(correct.getAttribute("aria-pressed"), "true");
  for (const [i, item] of items.entries()) {
    const leaf = item.fields.Trend;
    assert.deepEqual(evidenceForValue(leaf, evidence).map(({ index }) => index), [i]);
    assert.equal(panel.reveal(evidence[i].predictionLeaf), true);
    assert.strictEqual(selected, leaf);
    assert.equal(all.getAttribute("aria-pressed"), String(i === 1));
  }
  t.mock.timers.tick(1700);
});
