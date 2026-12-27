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

test("opens the bundled example and counts overlapping quotes and fields", async () => {
  const example = JSON.parse(await readFile(new URL("example.json", dashboard), "utf8"));
  assert.equal(readInspection(example), example);
  const overlap = example.documents.find(({ file_name }) => file_name === "pond-margin-overlap.pdf");
  const quotes = documentEvidence(overlap);
  const pond = evidenceSegments(Array.from(overlap.text), quotes).find(({ text }) => text === "pond");
  assert.equal(pond.quoteCount, 4);
  assert.equal(new Set(pond.items.map((index) => quotes[index].path.join("."))).size, 3);
});

test("keeps the standalone validator in sync with the JSON Schema", async () => {
  const [schema, validator] = await Promise.all([
    readFile(new URL("inspection.schema.json", dashboard), "utf8"),
    readFile(new URL("validate-inspection-schema.mjs", dashboard), "utf8"),
  ]);
  const digest = createHash("sha256").update(JSON.stringify(JSON.parse(schema))).digest("hex");
  assert.ok(validator.includes(`// Schema SHA-256: ${digest}\n`), "Regenerate the inspection validator.");
});

/** A request's first habitat moves to index 1. Another field has the same value. */
function evidenceInspection() {
  const prediction = { habitat: ["forest", "pond"], other: ["pond"] };
  const fields = {};
  for (const [name, values] of Object.entries(prediction)) {
    const items = values.map((value, i) => ({
      kind: "leaf", value, status: "ungraded", prediction_path: [name, i],
    }));
    fields[name] = { kind: "array", items };
  }
  const item = { extraction_path: ["habitat", 0], prediction_path: ["habitat", 1], anchor: "pond", spans: [[0, 4]] };
  const request = { start: 0, end: 4, extraction: { habitat: ["pond"] }, evidence: [item] };
  const doc = {
    file_name: "source.pdf", text: "pond", prediction, reference: null,
    comparison: { kind: "object", fields }, requests: [request],
  };
  return { inspection: { version: 1, skipped: [], documents: [doc] }, request, item, habitat: fields.habitat.items };
}

test("rejects unsupported versions and missing predictions", () => {
  const { inspection } = evidenceInspection();
  assert.throws(() => readInspection({ ...inspection, version: 2 }), /version 1/);
  delete inspection.documents[0].prediction;
  assert.throws(() => readInspection(inspection), /#\/documents\/0\/prediction/);
});

test("rejects malformed request and evidence fields with a schema location", () => {
  const malformed = evidenceInspection();
  malformed.request.reasoning = [];
  assert.throws(() => readInspection(malformed.inspection), /#\/documents\/0\/requests\/0\/reasoning/);
  for (const [change, location] of [
    [{ confidence: "high" }, /\/evidence\/0\/confidence/],
    [{ reference_match: true }, /\/evidence\/0/],
    [{ extraction_path: ["habitat", -1] }, /\/evidence\/0\/extraction_path\/1/],
    [{ spans: [[0, 1, 2]] }, /\/evidence\/0\/spans\/0/],
  ]) {
    const { inspection, item } = evidenceInspection();
    Object.assign(item, change);
    assert.throws(() => readInspection(inspection), location);
  }
});

test("rejects evidence extending past the request", () => {
  const { inspection, item } = evidenceInspection();
  item.spans = [[0, 5]];
  assert.throws(() => readInspection(inspection), /Invalid extraction request in source/);
});

test("allows several quotes to follow a value to a new index in the same field", () => {
  const { inspection, request, item, habitat } = evidenceInspection();
  request.evidence.push({ ...item, anchor: "pond edge", spans: [] });
  const [first, second] = documentEvidence(readInspection(inspection).documents[0]);
  assert.strictEqual(first.predictionLeaf, habitat[1]);
  assert.strictEqual(second.predictionLeaf, habitat[1]);
});

test("rejects an equal value in a different field", () => {
  const { inspection, item } = evidenceInspection();
  item.prediction_path = ["other", 0];
  assert.throws(() => readInspection(inspection), /Invalid evidence path/);
});

test("rejects an equal value at a different path depth", () => {
  const { inspection, request, item } = evidenceInspection();
  request.extraction = { habitat: "pond" };
  item.extraction_path = ["habitat"];
  assert.throws(() => readInspection(inspection), /Invalid evidence path/);
});

test("rejects a different value, an out-of-range index or a string index", () => {
  for (const index of [0, 2, "1"]) {
    const { inspection, item } = evidenceInspection();
    item.prediction_path = ["habitat", index];
    assert.throws(() => readInspection(inspection), /Invalid evidence path/, JSON.stringify(item.prediction_path));
  }
});

test("requires an explicit null for unlinked evidence and a valid extraction path", () => {
  const missing = evidenceInspection();
  delete missing.item.prediction_path;
  assert.throws(() => readInspection(missing.inspection), /evidence\/0/);
  const unlinked = evidenceInspection();
  unlinked.item.prediction_path = null;
  assert.equal(readInspection(unlinked.inspection), unlinked.inspection);
  const invalid = evidenceInspection();
  invalid.item.prediction_path = null;
  invalid.item.extraction_path = ["nonexistent"];
  assert.throws(() => readInspection(invalid.inspection), /Invalid evidence path/);
});

test("requires exactly one comparison leaf for a linked prediction path", () => {
  const duplicate = evidenceInspection();
  duplicate.habitat.push({ ...duplicate.habitat[1] });
  assert.throws(() => readInspection(duplicate.inspection), /Duplicate prediction path.*source/);
  const { inspection, habitat } = evidenceInspection();
  delete habitat[1].prediction_path;
  assert.throws(() => readInspection(inspection), /Invalid evidence path in source/);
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

test("only the reference can keep extra fields in an empty comparison object", () => {
  const record = { kind: "object", fields: {}, prediction_path: ["taxa", 0], reference_path: ["taxa", 0] };
  const comparison = { kind: "object", fields: { taxa: { kind: "array", items: [record] } } };
  const extra = { collective_term: false };
  const inspection = (prediction, reference) => ({
    version: 1, skipped: [], documents: [{
      file_name: "source.pdf", text: "", requests: [], comparison,
      prediction: { taxa: [prediction] }, reference: { taxa: [reference] },
    }],
  });
  const full = inspection({}, extra);
  assert.equal(readInspection(full), full);
  assert.throws(() => readInspection(inspection(extra, {})), /Invalid comparison/);
  assert.throws(() => readInspection(inspection({}, [])), /Invalid comparison/);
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
