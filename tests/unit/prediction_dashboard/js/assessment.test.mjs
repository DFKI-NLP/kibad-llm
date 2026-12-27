/** Test draft isolation and ratings JSON round trips. */

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { createAssessment, inspectionFingerprint } from "../../../../docs/prediction-dashboard/assessment.mjs";
import { filterComparison } from "../../../../docs/prediction-dashboard/comparison.mjs";
import { readInspection } from "../../../../docs/prediction-dashboard/inspection.mjs";

const example = new URL("../../../../docs/prediction-dashboard/example.json", import.meta.url);

/** Provide an isolated in-memory draft store. */
function draftStorage() {
  const saved = new Map();
  return {
    getItem: (key) => saved.get(key),
    setItem: (key, value) => saved.set(key, value),
    removeItem: (key) => saved.delete(key),
  };
}

test("exports a match once with both original paths and retains ratings across documents", async () => {
  const bytes = await readFile(example);
  const fingerprint = await inspectionFingerprint(bytes);
  assert.equal(fingerprint, createHash("sha256").update(bytes).digest("hex"));
  const { documents } = readInspection(JSON.parse(bytes));
  const [pond, woodland] = documents;
  const storage = draftStorage();
  const assessment = createAssessment(documents, fingerprint, storage);
  const [match, referenceOnly] = pond.comparison.fields.habitat.items;
  const nextDocumentValue = woodland.comparison.fields.organism_trends.items[0].fields.Trend;

  const filtered = filterComparison(pond.comparison, "missing-prediction");
  assert.deepEqual(filtered.fields.habitat.items, [referenceOnly]);
  assessment.apply(filtered.fields.habitat.items, "needs-correction");
  assert.equal(assessment.ratingFor(match), undefined);
  assessment.apply([match, nextDocumentValue], "accepted");

  const reloaded = readInspection(JSON.parse(bytes));
  const restored = createAssessment(reloaded.documents, fingerprint, storage);
  const ratings = restored.toJSON();
  assert.equal(ratings.version, 1);
  assert.equal(ratings.inspection_sha256, fingerprint);
  assert.deepEqual(ratings.ratings.slice(0, 2), [
    { file_name: "pond-survey.pdf", rating: "accepted", targets: {
      prediction: ["habitat", 0],
      reference: ["habitat", 1],
    } },
    { file_name: "pond-survey.pdf", rating: "needs-correction", targets: {
      reference: ["habitat", 0],
    } },
  ]);
  assert.equal(ratings.ratings[2].file_name, "woodland-monitoring.pdf");
  assert.deepEqual(createAssessment(documents, "other-file", storage).toJSON().ratings, []);

  const uploaded = structuredClone(ratings);
  const { prediction, reference } = uploaded.ratings[0].targets;
  uploaded.ratings[0].targets = { reference, prediction };
  const uploadStorage = draftStorage();
  const received = createAssessment(reloaded.documents, fingerprint, uploadStorage);
  assert.deepEqual(received.replaceFromJSON(uploaded, assert.fail), { count: 3, saved: true });
  assert.deepEqual(received.toJSON(), ratings);
  assert.deepEqual(createAssessment(reloaded.documents, fingerprint, uploadStorage).toJSON(), ratings);

  assessment.apply([referenceOnly], undefined);
  assert.equal(assessment.ratingFor(referenceOnly), undefined);
  assert.equal(assessment.toJSON().ratings.length, 2);
});

test("asks only when an upload changes or clears existing ratings across documents", () => {
  const documents = ["pond.pdf", "forest.pdf"].map((file_name) => ({
    file_name,
    comparison: { kind: "leaf", value: file_name, prediction_path: ["habitat"] },
  }));
  const storage = draftStorage();
  const draft = createAssessment(documents, "file", storage);
  draft.apply([documents[0].comparison], "accepted");
  const original = draft.toJSON();
  const withAddedRating = { ...original, ratings: [
    original.ratings[0],
    { ...original.ratings[0], file_name: "forest.pdf" },
  ] };
  assert.deepEqual(draft.replaceFromJSON(withAddedRating, assert.fail), { count: 2, saved: true });

  const replacement = { ...original, ratings: [{ ...original.ratings[0], rating: "needs-correction" }] };
  let confirmations = 0;
  assert.equal(draft.replaceFromJSON(replacement, () => {
    confirmations += 1;
    return false;
  }), undefined);
  assert.equal(confirmations, 1);
  assert.deepEqual(createAssessment(documents, "file", storage).toJSON(), withAddedRating);

  assert.deepEqual(draft.replaceFromJSON(replacement, () => {
    confirmations += 1;
    return true;
  }), { count: 1, saved: true });
  assert.equal(confirmations, 2);
  assert.equal(draft.ratingFor(documents[1].comparison), undefined);
  assert.deepEqual(draft.toJSON(), replacement);

  const empty = { ...original, ratings: [] };
  assert.deepEqual(draft.replaceFromJSON(empty, () => {
    confirmations += 1;
    return true;
  }), { count: 0, saved: true });
  assert.equal(confirmations, 3);
  assert.deepEqual(createAssessment(documents, "file", storage).toJSON(), empty);
});

test("rejects an invalid upload before replacing any existing ratings", () => {
  const value = { kind: "leaf", value: "pond", prediction_path: ["habitat", 1], reference_path: ["habitat", 0] };
  const document = { file_name: "pond.pdf", comparison: { kind: "object", fields: {
    habitat: { kind: "array", items: [value] },
    taxa: { kind: "array", items: [], prediction_path: ["taxa"] },
  } } };
  const storage = draftStorage();
  const draft = createAssessment([document], "file", storage);
  draft.apply([value], "accepted");
  const original = draft.toJSON();
  const entry = original.ratings[0];
  const { prediction, reference } = entry.targets;
  const changed = { ...entry, rating: "needs-correction" };
  const withInvalid = (record) => ({ ...original, ratings: [changed, record] });
  const invalidFiles = [
    [{ ...original, version: 2 }, /version 1/],
    [{ ...original, inspection_sha256: "other-file" }, /different inspection/],
    [withInvalid({ ...entry, rating: "toString" }), /invalid document, rating, or target path/],
    [withInvalid({ ...entry, targets: {} }), /invalid .*target path/],
    [withInvalid({ ...entry, targets: { prediction: null } }), /invalid .*target path/],
    [withInvalid({ ...entry, targets: { prediction, reference, other: prediction } }), /invalid .*target path/],
    [withInvalid({ ...entry, targets: [
      { side: "prediction", path: prediction },
      { side: "reference", path: reference },
    ] }), /invalid .*target path/],
    [withInvalid({ ...entry, file_name: "unknown.pdf" }), /does not identify/],
    [withInvalid({ ...entry, targets: { prediction } }), /does not identify/],
    [withInvalid({ ...entry, targets: { prediction: ["taxa"] } }), /does not identify/],
    [withInvalid({ ...entry, targets: { reference, prediction } }), /repeats a value/],
  ];
  for (const [data, error] of invalidFiles) {
    assert.throws(() => draft.replaceFromJSON(data, assert.fail), error);
    assert.deepEqual(draft.toJSON(), original);
  }
  assert.deepEqual(createAssessment([document], "file", storage).toJSON(), original);

  const ambiguous = createAssessment([document, structuredClone(document)], "file", draftStorage());
  assert.throws(() => ambiguous.replaceFromJSON(original, assert.fail), /does not identify a single/);
});

test("ignores empty collections and restores only scalar ratings", () => {
  const taxa = { kind: "array", items: [], prediction_path: ["taxa"] };
  const habitat = { kind: "object", fields: {}, reference_path: ["habitat"] };
  const title = { kind: "leaf", value: "Pond survey", prediction_path: ["title"] };
  const comparison = { kind: "object", fields: { taxa, habitat, title } };
  const documents = [{ file_name: "paper.pdf", comparison }];
  const storage = draftStorage();
  createAssessment(documents, "file", storage).apply([title], "accepted");
  const assessment = createAssessment(documents, "file", storage);

  assert.equal(assessment.has(taxa), false);
  assert.equal(assessment.has(habitat), false);
  assert.equal(assessment.ratingFor(title), "accepted");
  assessment.apply([taxa, habitat], "needs-correction");
  assert.deepEqual(assessment.toJSON().ratings, [{
    file_name: "paper.pdf",
    rating: "accepted",
    targets: { prediction: ["title"] },
  }]);
});

test("keeps independent edits, clears and downloads in sync across open tabs", async () => {
  const bytes = await readFile(example);
  const storage = draftStorage();
  const fingerprint = await inspectionFingerprint(bytes);
  const open = () => {
    const { documents } = readInspection(JSON.parse(bytes));
    return {
      draft: createAssessment(documents, fingerprint, storage),
      pond: documents[0].comparison.fields.habitat.items[0],
      woodland: documents[1].comparison.fields.organism_trends.items[0].fields.Trend,
    };
  };
  const first = open();
  const second = open();
  assert.equal(first.draft.apply([first.pond], "accepted"), true);
  assert.equal(second.draft.apply([second.woodland], "needs-correction"), true);
  assert.equal(first.draft.ratingFor(first.woodland), "needs-correction");
  assert.equal(second.draft.ratingFor(second.pond), "accepted");
  assert.deepEqual(open().draft.toJSON().ratings.map((r) => r.rating), ["accepted", "needs-correction"]);
  assert.deepEqual(second.draft.toJSON(), first.draft.toJSON());

  first.draft.apply([first.pond], undefined);
  assert.equal(second.draft.ratingFor(second.pond), undefined);
  const remaining = open().draft.toJSON();
  assert.deepEqual(remaining.ratings.map((r) => r.file_name), ["woodland-monitoring.pdf"]);
  const empty = { ...remaining, ratings: [] };
  assert.equal(first.draft.replaceFromJSON(empty, () => false), undefined);
  assert.deepEqual(open().draft.toJSON(), remaining);
  assert.deepEqual(first.draft.replaceFromJSON(empty, () => true), { count: 0, saved: true });
  assert.deepEqual(second.draft.toJSON(), empty);
});

test("keeps ratings downloadable when local storage rejects the draft", () => {
  const node = { kind: "leaf", value: "oak", prediction_path: ["taxa", 0] };
  const assessment = createAssessment([{ file_name: "paper.pdf", comparison: node }], "file", {
    getItem: () => null,
    setItem: () => { throw new Error("quota exceeded"); },
  });
  assert.equal(assessment.apply([node], "needs-correction"), false);
  assert.deepEqual(assessment.toJSON().ratings, [{
    file_name: "paper.pdf",
    rating: "needs-correction",
    targets: { prediction: ["taxa", 0] },
  }]);
});
