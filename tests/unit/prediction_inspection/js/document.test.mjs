/** Test evidence projected into the full document. */

import assert from "node:assert/strict";
import test from "node:test";

import { documentEvidence } from "../../../../docs/prediction-inspection/document.mjs";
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
  assert.deepEqual(evidence, {
    path: ["taxa", "german_name"],
    value: "moss",
    anchor: "mosses",
    spans: [],
    confidence: 4,
    reference_match: false,
  });
});
