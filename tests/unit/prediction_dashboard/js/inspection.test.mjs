/** Test the viewer's JSON contract and Unicode evidence segmentation. */

import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { documentEvidence } from "../../../../docs/prediction-dashboard/document.mjs";
import { readInspection } from "../../../../docs/prediction-dashboard/inspection.mjs";
import { revealJumpTarget } from "../../../../docs/prediction-dashboard/navigation.mjs";
import { evidenceSegments, evidenceSpansAt } from "../../../../docs/prediction-dashboard/source.mjs";

test("rebuilds the exact source with overlapping and repeated Unicode spans", () => {
  const characters = Array.from("🪲 ferns rocks ferns");
  const segments = evidenceSegments(characters, [
    { anchor: "ferns", spans: [[2, 7], [14, 19]] },
    { anchor: "rns rocks", spans: [[4, 13]] },
    { anchor: "pond", spans: [] },
  ]);
  assert.equal(segments.map(({ text }) => text).join(""), "🪲 ferns rocks ferns");
  assert.deepEqual(segments, [
    { start: 0, end: 2, text: "🪲 ", items: [], quoteCount: 0 },
    { start: 2, end: 4, text: "fe", items: [0], quoteCount: 1 },
    { start: 4, end: 7, text: "rns", items: [0, 1], quoteCount: 2 },
    { start: 7, end: 13, text: " rocks", items: [1], quoteCount: 1 },
    { start: 13, end: 14, text: " ", items: [], quoteCount: 0 },
    { start: 14, end: 19, text: "ferns", items: [0], quoteCount: 1 },
  ]);
});

test("counts quotes once even when they have several fields and overlapping occurrences", () => {
  const segments = evidenceSegments(Array.from("anana"), [
    { anchor: "ana", path: ["a"], spans: [[0, 3], [2, 5]] },
    { anchor: "ana", path: ["b"], spans: [[0, 3]] },
    { anchor: "an", path: ["a"], spans: [[0, 2]] },
  ]);
  assert.deepEqual(segments.map(({ text, quoteCount }) => [text, quoteCount]), [
    ["an", 2], ["a", 1], ["na", 1],
  ]);
});

test("selects full spans at the clicked position and groups identical occurrences", () => {
  const evidence = [
    { spans: [[2, 6], [14, 18]] },
    { spans: [[2, 13]] },
    { spans: [[2, 13]] },
    { spans: [[7, 18]] },
  ];
  assert.deepEqual(evidenceSpansAt({ start: 2, end: 6, items: [0, 1, 2] }, evidence), [
    [2, 6], [2, 13],
  ]);
  assert.deepEqual(evidenceSpansAt({ start: 7, end: 13, items: [1, 2, 3] }, evidence), [
    [2, 13], [7, 18],
  ]);
  assert.deepEqual(evidenceSpansAt({ start: 14, end: 18, items: [0, 3] }, evidence), [
    [14, 18], [7, 18],
  ]);
});

test("keeps the latest jump highlighted across source and prediction targets", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const active = new Set();
  /** Supply only the DOM geometry and listeners used by the jump helper. */
  const element = (name) => ({
    focus() {},
    scrollIntoView() {},
    setAttribute: () => active.add(name),
    removeAttribute: () => active.delete(name),
  });

  revealJumpTarget([element("source"), element("overlap")]);
  assert.deepEqual([...active], ["source", "overlap"]);
  t.mock.timers.tick(1000);

  revealJumpTarget([element("prediction")]);
  assert.deepEqual([...active], ["prediction"]);
  t.mock.timers.tick(1000);
  assert.deepEqual([...active], ["prediction"]);
  t.mock.timers.tick(1000);
  assert.equal(active.size, 0);
});

test("opens the bundled example and rejects wrong versions and invalid spans", async () => {
  const example = JSON.parse(await readFile(
    new URL("../../../../docs/prediction-dashboard/example.json", import.meta.url),
    "utf8"
  ));
  assert.equal(readInspection(example), example);
  const overlap = example.documents.find(({ file_name }) => file_name === "pond-margin-overlap.pdf");
  const quotes = documentEvidence(overlap);
  const pond = evidenceSegments(Array.from(overlap.text), quotes).find(({ text }) => text === "pond");
  assert.equal(pond.quoteCount, 4);
  assert.equal(new Set(pond.items.map((index) => quotes[index].path.join("."))).size, 3);
  assert.throws(() => readInspection({ ...example, version: 1 }), /version 2/);
  const oldExport = structuredClone(example);
  delete oldExport.documents[0].prediction;
  assert.throws(() => readInspection(oldExport), /Missing prediction in pond-survey/);
  example.documents[0].requests[0].evidence[0].spans[0] = [1, 2000];
  assert.throws(() => readInspection(example), /Invalid extraction request in pond-survey/);
});

test("accepts object records and distinguishes how missing records are represented", () => {
  const document = { file_name: "source.pdf", text: "", prediction: null, has_reference: false, comparison: null, requests: [] };
  const inspection = { version: 2, skipped: [], documents: [document] };
  assert.equal(readInspection(inspection), inspection);

  document.prediction = { habitat: ["forest"] };
  document.has_reference = true;
  document.comparison = { kind: "object", fields: {} };
  assert.equal(readInspection(inspection), inspection);

  document.prediction = [];
  assert.throws(() => readInspection(inspection), /Prediction in source.*object or null/);

  document.prediction = null;
  document.comparison = null;
  assert.throws(() => readInspection(inspection), /Invalid comparison/);
  document.has_reference = false;
  assert.equal(readInspection(inspection), inspection);

  for (const flag of [null, "true", 1]) {
    document.has_reference = flag;
    assert.throws(() => readInspection(inspection), /Invalid or missing has_reference/);
  }
  delete document.has_reference;
  assert.throws(() => readInspection(inspection), /Invalid or missing has_reference.*Re-export/);
});

test("accepts a source hash mismatch flag in version 2 inspection files", () => {
  const document = { file_name: "source.pdf", text: "", prediction: null, has_reference: false, comparison: null, requests: [] };
  const inspection = { version: 2, skipped: [], documents: [document] };
  assert.equal(readInspection(inspection), inspection);
  document.text_hash_mismatch = true;
  assert.equal(readInspection(inspection), inspection);
  document.text_hash_mismatch = "yes";
  assert.throws(() => readInspection(inspection), /Invalid text hash mismatch flag in source/);
});

test("requires a valid comparison and checks paths into the saved prediction", () => {
  const leaf = { kind: "leaf", value: "pond", status: "correct", prediction_path: ["habitat", 1] };
  const document = {
    file_name: "source.pdf", text: "", prediction: { habitat: ["forest", "pond"] },
    has_reference: true, requests: [],
  };
  const inspection = { version: 2, skipped: [], documents: [document] };
  assert.throws(() => readInspection(inspection), /Invalid comparison/);
  document.comparison = { kind: "object", fields: [] };
  assert.throws(() => readInspection(inspection), /Invalid comparison.*Re-export/);
  document.comparison = { kind: "object", fields: { habitat: { kind: "array", items: [leaf] } } };
  assert.equal(readInspection(inspection), inspection);
  leaf.prediction_path = ["habitat", 0];
  assert.throws(() => readInspection(inspection), /Invalid comparison/);
  leaf.prediction_path = ["habitat", 1];
  leaf.status = "unknown";
  assert.throws(() => readInspection(inspection), /Invalid comparison/);
});

test("validates request boundaries in code points rather than UTF-16 code units", () => {
  const request = { start: 0, end: 2, extraction: {}, evidence: [] };
  const inspection = {
    version: 2,
    skipped: [],
    documents: [{ file_name: "source.pdf", text: "🪲x", prediction: null, has_reference: false, comparison: null, requests: [request] }],
  };
  assert.equal(readInspection(inspection), inspection);
  request.end = 3;
  assert.throws(() => readInspection(inspection), /Invalid extraction request in source/);
});

test("accepts optional request metadata and validates its object shape", () => {
  const request = { start: 0, end: 0, extraction: null, evidence: [] };
  const inspection = { version: 2, skipped: [], documents: [
    { file_name: "empty.pdf", text: "", prediction: null, has_reference: false, comparison: null, requests: [request] },
  ] };
  assert.equal(readInspection(inspection), inspection);
  request.metadata = { future_field: [true, null] };
  assert.equal(readInspection(inspection), inspection);
  request.metadata = [];
  assert.throws(() => readInspection(inspection), /Invalid extraction request in empty/);
});
