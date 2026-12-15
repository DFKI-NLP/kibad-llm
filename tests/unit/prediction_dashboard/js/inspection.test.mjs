/** Test the viewer's JSON contract and Unicode evidence segmentation. */

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { documentEvidence } from "../../../../docs/prediction-dashboard/document.mjs";
import { readInspection } from "../../../../docs/prediction-dashboard/inspection.mjs";
import { revealJumpTarget } from "../../../../docs/prediction-dashboard/navigation.mjs";
import { evidenceSegments, evidenceSpansAt } from "../../../../docs/prediction-dashboard/source.mjs";

const dashboard = new URL("../../../../docs/prediction-dashboard/", import.meta.url);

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
  const example = JSON.parse(await readFile(new URL("example.json", dashboard), "utf8"));
  assert.equal(readInspection(example), example);
  const overlap = example.documents.find(({ file_name }) => file_name === "pond-margin-overlap.pdf");
  const quotes = documentEvidence(overlap);
  const pond = evidenceSegments(Array.from(overlap.text), quotes).find(({ text }) => text === "pond");
  assert.equal(pond.quoteCount, 4);
  assert.equal(new Set(pond.items.map((index) => quotes[index].path.join("."))).size, 3);
  assert.throws(() => readInspection({ ...example, version: 2 }), /version 1/);
  const oldExport = structuredClone(example);
  delete oldExport.documents[0].prediction;
  assert.throws(() => readInspection(oldExport), /#\/documents\/0\/prediction/);
  example.documents[0].requests[0].evidence[0].spans[0] = [1, 2000];
  assert.throws(() => readInspection(example), /Invalid extraction request in pond-survey/);
});

test("keeps the standalone validator in sync with the JSON Schema", async () => {
  const [schema, validator] = await Promise.all([
    readFile(new URL("inspection.schema.json", dashboard), "utf8"),
    readFile(new URL("validate-inspection-schema.mjs", dashboard), "utf8"),
  ]);
  const digest = createHash("sha256").update(JSON.stringify(JSON.parse(schema))).digest("hex");
  assert.ok(validator.includes(`// Schema SHA-256: ${digest}\n`), "Regenerate the inspection validator.");
});

test("rejects malformed request and evidence fields with a schema location", async () => {
  const example = JSON.parse(await readFile(new URL("example.json", dashboard), "utf8"));
  const request = example.documents[0].requests[0];
  const evidence = request.evidence[0];
  const mutations = [
    [request, "reasoning", [], /#\/documents\/0\/requests\/0\/reasoning/],
    [evidence, "confidence", "high", /\/evidence\/0\/confidence/],
    [evidence, "reference_match", true, /\/evidence\/0/],
    [evidence, "extraction_path", ["habitat", -1], /\/evidence\/0\/extraction_path\/1/],
    [evidence, "spans", [[0, 1, 2]], /\/evidence\/0\/spans\/0/],
  ];
  for (const [object, key, value, location] of mutations) {
    const original = Object.getOwnPropertyDescriptor(object, key);
    object[key] = value;
    assert.throws(() => readInspection(example), location);
    if (original) Object.defineProperty(object, key, original);
    else delete object[key];
  }
  assert.equal(readInspection(example), example);
});

test("requires explicit evidence links and validates both paths against their sources", async () => {
  const example = JSON.parse(await readFile(new URL("example.json", dashboard), "utf8"));
  const [doc] = example.documents;
  const [item] = doc.requests[0].evidence;
  delete item.prediction_path;
  assert.throws(() => readInspection(example), /evidence\/0/);
  item.prediction_path = null;
  assert.equal(readInspection(example), example);
  item.prediction_path = ["habitat", 1];
  assert.throws(() => readInspection(example), /Invalid evidence path/);
  item.prediction_path = ["habitat", "0"];
  assert.throws(() => readInspection(example), /Invalid evidence path/);
  item.prediction_path = ["habitat", 0];
  item.extraction_path = ["taxa", 0, "german_name"];
  assert.throws(() => readInspection(example), /Invalid evidence path/);
  item.prediction_path = null;
  item.extraction_path = ["nonexistent"];
  assert.throws(() => readInspection(example), /Invalid evidence path/);
});

test("allows multiple quotes per prediction path but requires a single comparison leaf", async () => {
  const example = JSON.parse(await readFile(new URL("example.json", dashboard), "utf8"));
  const [doc] = example.documents;
  const { evidence } = doc.requests[0];
  const { items } = doc.comparison.fields.habitat;
  evidence.push({ ...evidence[0], anchor: "pond edge", spans: [] });
  const linked = documentEvidence(readInspection(example).documents[0]);
  assert.strictEqual(linked.at(-1).predictionLeaf, items[0]);
  assert.strictEqual(linked[0].predictionLeaf, items[0]);

  items.push(structuredClone(items[0]));
  assert.throws(() => readInspection(example), /Duplicate prediction path.*pond-survey/);
  items.pop();
  delete items[0].prediction_path;
  assert.throws(() => readInspection(example), /Invalid evidence path in pond-survey/);
});

test("accepts object records and distinguishes how missing records are represented", () => {
  const document = { file_name: "source.pdf", text: "", prediction: null, reference: null, comparison: null, requests: [] };
  const inspection = { version: 1, skipped: [], documents: [document] };
  assert.equal(readInspection(inspection), inspection);

  document.prediction = { habitat: ["forest"] };
  document.reference = {};
  document.comparison = { kind: "object", fields: {} };
  assert.equal(readInspection(inspection), inspection);

  document.prediction = [];
  assert.throws(() => readInspection(inspection), /#\/documents\/0\/prediction/);

  document.prediction = null;
  document.comparison = null;
  assert.throws(() => readInspection(inspection), /#\/documents\/0\/reference/);
  document.reference = null;
  assert.equal(readInspection(inspection), inspection);

  for (const value of [true, [], "reference"]) {
    document.reference = value;
    assert.throws(() => readInspection(inspection), /#\/documents\/0\/reference/);
  }
  delete document.reference;
  assert.throws(() => readInspection(inspection), /#\/documents\/0\/reference.*Re-export/);
});

test("accepts a source hash mismatch flag in version 1 inspection files", () => {
  const document = { file_name: "source.pdf", text: "", prediction: null, reference: null, comparison: null, requests: [] };
  const inspection = { version: 1, skipped: [], documents: [document] };
  assert.equal(readInspection(inspection), inspection);
  document.text_hash_mismatch = true;
  assert.equal(readInspection(inspection), inspection);
  document.text_hash_mismatch = "yes";
  assert.throws(() => readInspection(inspection), /#\/documents\/0\/text_hash_mismatch/);
});

test("requires a valid comparison and checks paths into both sources", () => {
  const leaf = {
    kind: "leaf", value: "pond", status: "correct", prediction_path: ["habitat", 1], reference_path: ["habitat", 0],
  };
  const document = {
    file_name: "source.pdf", text: "", prediction: { habitat: ["forest", "pond"] },
    reference: { habitat: ["pond"] }, requests: [],
  };
  const inspection = { version: 1, skipped: [], documents: [document] };
  assert.throws(() => readInspection(inspection), /#\/documents\/0\/comparison/);
  document.comparison = { kind: "object", fields: [] };
  assert.throws(() => readInspection(inspection), /#\/documents\/0\/comparison.*Re-export/);
  document.comparison = { kind: "object", fields: { habitat: { kind: "array", items: [leaf] } } };
  assert.equal(readInspection(inspection), inspection);
  leaf.prediction_path = ["habitat", 0];
  assert.throws(() => readInspection(inspection), /Invalid comparison/);
  leaf.prediction_path = ["habitat", 1];
  leaf.reference_path = ["habitat", 1];
  assert.throws(() => readInspection(inspection), /Invalid comparison/);
  leaf.reference_path = ["habitat", 0];
  document.reference = null;
  assert.throws(() => readInspection(inspection), /Invalid comparison/);
  document.reference = { habitat: ["pond"] };
  leaf.status = "unknown";
  assert.throws(() => readInspection(inspection), /#\/documents\/0\/comparison/);
});

test("validates request boundaries in code points rather than UTF-16 code units", () => {
  const request = { start: 0, end: 2, extraction: {}, evidence: [] };
  const inspection = {
    version: 1,
    skipped: [],
    documents: [{ file_name: "source.pdf", text: "🪲x", prediction: null, reference: null, comparison: null, requests: [request] }],
  };
  assert.equal(readInspection(inspection), inspection);
  request.end = 3;
  assert.throws(() => readInspection(inspection), /Invalid extraction request in source/);
});

test("accepts optional request metadata and validates its object shape", () => {
  const request = { start: 0, end: 0, extraction: null, evidence: [] };
  const inspection = { version: 1, skipped: [], documents: [
    { file_name: "empty.pdf", text: "", prediction: null, reference: null, comparison: null, requests: [request] },
  ] };
  assert.equal(readInspection(inspection), inspection);
  request.metadata = {
    errors: null,
    error: "Timeout",
    future_field: [true, null],
    backend_metadata: {
      backend_field: true,
      usage: { total_tokens: "unavailable", custom_counter: [0, 3] },
    },
  };
  assert.equal(readInspection(inspection), inspection);
  request.metadata = [];
  assert.throws(() => readInspection(inspection), /#\/documents\/0\/requests\/0\/metadata/);
});
