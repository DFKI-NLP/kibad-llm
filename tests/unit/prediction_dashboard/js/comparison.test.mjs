/** Test filtering and rendering comparison trees supplied by the exporter. */

import assert from "node:assert/strict";
import test from "node:test";

import { createComparisonPanel } from "../../../../docs/prediction-dashboard/comparison-panel.mjs";
import { createPredictionLookup, filterComparison } from "../../../../docs/prediction-dashboard/comparison.mjs";
import { documentEvidence } from "../../../../docs/prediction-dashboard/document.mjs";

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

/** Render the panel with working filters, value selection and rating buttons. */
function setupComparisonPanel(t, onSelectValue = () => {}) {
  const element = () => ({
    children: [],
    classList: { add() {} },
    dataset: {},
    append(...children) { this.children.push(...children); },
    replaceChildren(fragment) { this.children = fragment.children; },
    contains(child) { return this.children.includes(child); },
    setAttribute(name, value) { this[name] = value; },
    getAttribute(name) { return this[name]; },
    removeAttribute(name) { delete this[name]; },
    toggleAttribute() {},
    addEventListener(type, handler) { this[type] = handler; },
    focus() {},
    scrollIntoView() {},
  });
  globalThis.document = { createElement: element, createDocumentFragment: element };
  t.after(() => { delete globalThis.document; });

  const output = element();
  const [all, correct, ungraded] = ["all", "correct", "ungraded"].map((status) => {
    const button = element();
    button.dataset.comparisonFilter = status;
    return button;
  });
  const filters = { querySelectorAll: () => [all, correct, ungraded] };
  const elements = {
    "#comparison-result": output,
    ".comparison-filters": filters,
    '[data-comparison-filter="ungraded"]': ungraded,
  };
  const panel = { querySelector: (selector) => elements[selector] ?? element() };
  const comparisonPanel = createComparisonPanel(panel, onSelectValue, () => {}, () => {});
  const values = () => output.children.filter((child) => child.type === "button");
  return { comparisonPanel, output, values, filters, all, correct, ungraded };
}

test("clears a hidden selection and restores All when following its quote", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let selected;
  const { comparisonPanel, values, all, correct } = setupComparisonPanel(t, (leaf) => { selected = leaf; });
  const first = {
    kind: "leaf", value: "increase", prediction_path: ["trends", 0], reference_path: ["trends", 0], status: "correct",
  };
  const second = { kind: "leaf", value: "increase", prediction_path: ["trends", 1], status: "missing-reference" };
  const comparison = { kind: "object", fields: { trends: { kind: "array", items: [first, second] } } };
  const doc = { comparison, reference: { trends: ["increase"] }, requests: [{
    start: 0, extraction: { trends: ["increase", "increase"] }, evidence: [
      { extraction_path: ["trends", 0], prediction_path: ["trends", 0], anchor: "grew", spans: [[0, 4]] },
      { extraction_path: ["trends", 1], prediction_path: ["trends", 1], anchor: "rose", spans: [[9, 13]] },
    ],
  }] };
  const [grew, rose] = documentEvidence(doc);
  comparisonPanel.render(doc, new Map());

  values()[1].click();
  assert.strictEqual(selected, second);
  correct.click();
  assert.equal(correct.getAttribute("aria-pressed"), "true");
  assert.equal(values().length, 1);
  assert.equal(selected, undefined);

  assert.equal(comparisonPanel.reveal(grew.predictionLeaf), true);
  assert.strictEqual(selected, first);
  assert.equal(all.getAttribute("aria-pressed"), "false");
  assert.equal(comparisonPanel.reveal(rose.predictionLeaf), true);
  assert.strictEqual(selected, second);
  assert.equal(all.getAttribute("aria-pressed"), "true");
  assert.deepEqual(values().map((button) => button.getAttribute("aria-current")), [undefined, "true"]);
  t.mock.timers.tick(1700);
});

test("shows Ungraded only for mixed comparisons and keeps nulls out of that filter", (t) => {
  const { comparisonPanel, output, values, filters, all, correct, ungraded } = setupComparisonPanel(t);
  const group = { kind: "leaf", value: "plants", status: "correct", prediction_path: ["group"], reference_path: ["group"] };
  const name = { kind: "leaf", value: "fern", status: "ungraded", prediction_path: ["name"] };
  const empty = { kind: "leaf", value: null, status: "ungraded", prediction_path: ["empty"] };
  const render = (fields, reference = { group: "plants" }) =>
    comparisonPanel.render({ comparison: { kind: "object", fields }, reference }, new Map());

  render({ group, name, empty });
  assert.equal(ungraded.hidden, false);
  assert.deepEqual(values().map((button) => button.textContent), ['"plants"', '"fern"']);
  ungraded.click();
  const [button] = values();
  assert.equal(button.textContent, '"fern"');
  assert.equal(button.dataset.comparisonStatus, undefined);
  assert.match(button.dataset.tooltip, /Ungraded.*schema.*reference/);
  assert.equal(button["aria-description"], button.dataset.tooltip);
  assert.ok(!output.children.some((child) => child.textContent === "null"));
  correct.click();
  assert.deepEqual(values().map((entry) => entry.textContent), ['"plants"']);
  all.click();
  assert.equal(values().length, 2);

  render({ group, empty });
  assert.equal(ungraded.hidden, true);
  render({ name }, {});
  assert.equal(ungraded.hidden, true);
  render({ name }, null);
  assert.equal(filters.hidden, true);
  assert.match(values()[0].dataset.tooltip, /No reference/);
});

test("rating and clearing a filtered collection only changes its visible values", (t) => {
  const { comparisonPanel, output, correct } = setupComparisonPanel(t);
  const items = [
    { kind: "leaf", value: "forest", prediction_path: ["habitat", 0], reference_path: ["habitat", 0], status: "correct" },
    { kind: "leaf", value: "pond", prediction_path: ["habitat", 1], status: "missing-reference" },
    { kind: "leaf", value: "meadow", prediction_path: ["habitat", 2], reference_path: ["habitat", 1], status: "correct" },
  ];
  const comparison = { kind: "object", fields: { habitat: { kind: "array", items } } };
  const prediction = { habitat: ["forest", "pond", "meadow"] };
  const reference = { habitat: ["forest", "meadow"] };
  const ratings = new Map([[items[0], "accepted"], [items[1], "needs-correction"]]);
  comparisonPanel.render({ comparison, prediction, reference }, new Map(), {
    has: (node) => node.kind === "leaf",
    ratingFor: (node) => ratings.get(node),
    apply(nodes, rating) { for (const node of nodes) ratings.set(node, rating); },
  });
  correct.click();
  const controls = output.children.find((child) => child.className === "rating-controls");
  const accept = controls.children.find((button) => button.dataset.rating === "accepted");
  accept.click();
  assert.deepEqual(items.map((item) => ratings.get(item)), ["accepted", "needs-correction", "accepted"]);
  accept.click();
  assert.deepEqual(items.map((item) => ratings.get(item)), [undefined, "needs-correction", undefined]);
});

test("places thumbs after commas and keeps each rated alternative on its own line", (t) => {
  const { comparisonPanel, output } = setupComparisonPanel(t);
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
