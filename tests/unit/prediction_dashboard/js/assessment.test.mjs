/** Test draft isolation and the rating records exported from a comparison. */

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { createAssessment, inspectionFingerprint } from "../../../../docs/prediction-dashboard/assessment.mjs";
import { filterComparison } from "../../../../docs/prediction-dashboard/comparison.mjs";
import { readInspection } from "../../../../docs/prediction-dashboard/inspection.mjs";

const example = new URL("../../../../docs/prediction-dashboard/example.json", import.meta.url);

test("exports a match once with both original paths and retains ratings across documents", async () => {
  const bytes = await readFile(example);
  const fingerprint = await inspectionFingerprint(bytes);
  assert.equal(fingerprint, createHash("sha256").update(bytes).digest("hex"));
  const { documents } = readInspection(JSON.parse(bytes));
  const [pond, woodland] = documents;
  const saved = new Map();
  const storage = {
    getItem: (key) => saved.get(key),
    setItem: (key, value) => saved.set(key, value),
    removeItem: (key) => saved.delete(key),
  };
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
  assert.equal(ratings.inspection_sha256, fingerprint);
  assert.deepEqual(ratings.ratings.slice(0, 2), [
    { file_name: "pond-survey.pdf", rating: "accepted", targets: [
      { side: "prediction", path: ["habitat", 0] },
      { side: "reference", path: ["habitat", 1] },
    ] },
    { file_name: "pond-survey.pdf", rating: "needs-correction", targets: [
      { side: "reference", path: ["habitat", 0] },
    ] },
  ]);
  assert.equal(ratings.ratings[2].file_name, "woodland-monitoring.pdf");
  assert.deepEqual(createAssessment(documents, "other-file", storage).toJSON().ratings, []);

  assessment.apply([referenceOnly], undefined);
  assert.equal(assessment.ratingFor(referenceOnly), undefined);
  assert.equal(assessment.toJSON().ratings.length, 2);
});

test("ignores empty collections and restores existing scalar ratings at the same paths", () => {
  const taxa = { kind: "array", items: [], prediction_path: ["taxa"] };
  const habitat = { kind: "object", fields: {}, reference_path: ["habitat"] };
  const title = { kind: "leaf", value: "Pond survey", prediction_path: ["title"] };
  const comparison = { kind: "object", fields: { taxa, habitat, title } };
  const assessment = createAssessment([{ file_name: "paper.pdf", comparison }], "file", {
    getItem: () => JSON.stringify([[0, "accepted"], [1, "needs-correction"], [2, "accepted"]]),
    setItem: () => {},
  });

  assert.equal(assessment.has(taxa), false);
  assert.equal(assessment.has(habitat), false);
  assert.equal(assessment.ratingFor(title), "accepted");
  assessment.apply([taxa, habitat], "needs-correction");
  assert.deepEqual(assessment.toJSON().ratings, [{
    file_name: "paper.pdf",
    rating: "accepted",
    targets: [{ side: "prediction", path: ["title"] }],
  }]);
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
    targets: [{ side: "prediction", path: ["taxa", 0] }],
  }]);
});
