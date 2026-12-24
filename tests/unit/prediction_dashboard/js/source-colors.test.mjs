/** Test the colors shared by source highlights and their legend. */

import assert from "node:assert/strict";
import test from "node:test";

import { documentEvidence } from "../../../../docs/prediction-dashboard/document.mjs";
import {
  evidenceFieldKey, fieldBands, matchedEvidenceColors, sourceFieldPalette,
} from "../../../../docs/prediction-dashboard/source-colors.mjs";

test("assigns distinct field colors consistently across documents and array indices", () => {
  /** Wrap test evidence in a single saved request. */
  const document = (evidence) => ({ requests: [{ evidence }] });
  const first = document([
    { extraction_path: ["taxa", 0, "name"], spans: [[0, 1]] },
    { extraction_path: ["unmatched"], spans: [] },
  ]);
  const second = document([
    { extraction_path: ["taxa", 4, "name"], spans: [[2, 3]] },
    { extraction_path: ["habitat", 1], spans: [[2, 4]] },
  ]);
  const palette = sourceFieldPalette([first, second]);
  assert.deepEqual(palette, sourceFieldPalette([second, first]));
  assert.equal(palette.size, 2);
  const taxon = palette.get(evidenceFieldKey(["taxa", 2, "name"]));
  assert.equal(taxon.label, "taxa.name");
  assert.notEqual(taxon.color, palette.get(evidenceFieldKey(["habitat"])).color);
});

test("keeps the light and dark palettes aligned, including generated colors", () => {
  const evidence = Array.from({ length: 9 }, (_, index) => ({
    extraction_path: [`field${index}`], spans: [[0, 1]],
  }));
  const palette = sourceFieldPalette([{ requests: [{ evidence }] }]);
  const first = palette.get(evidenceFieldKey(["field0"]));
  assert.equal(first.light, "#58beba");
  assert.equal(first.dark, "#176462");
  assert.equal(first.color, `var(${first.property})`);
  const generated = palette.get(evidenceFieldKey(["field8"]));
  assert.match(generated.light, /^hsl\([\d.]+ 56% 87%\)$/);
  assert.equal(generated.dark, generated.light.replace("56% 87%", "50% 30%"));
});

test("shares field colors with predicted values that have matched source evidence", () => {
  const woodland = { kind: "leaf", value: "woodland", prediction_path: ["habitat", 0], status: "ungraded" };
  const pond = { kind: "leaf", value: "pond", prediction_path: ["habitat", 1], status: "ungraded" };
  const comparison = { kind: "object", fields: { habitat: { kind: "array", items: [woodland, pond] } } };
  const document = { comparison, requests: [{
    start: 0,
    extraction: { habitat: ["pond", "woodland"], location: "pond" },
    evidence: [
      { extraction_path: ["habitat", 0], prediction_path: ["habitat", 1], spans: [[0, 4]] },
      { extraction_path: ["habitat", 1], prediction_path: ["habitat", 0], spans: [] },
      { extraction_path: ["location"], prediction_path: null, spans: [[0, 4]] },
    ],
  }] };
  const palette = sourceFieldPalette([document]);
  const colors = matchedEvidenceColors(documentEvidence(document), palette);
  assert.equal(colors.size, 1);
  assert.equal(colors.get(pond), palette.get(evidenceFieldKey(["habitat"])).color);
});

test("paints each field color in its own horizontal band", () => {
  const colors = ["#f8e6ab", "#cde6fa", "#e8d9f6", "#cbece1"];
  assert.equal(fieldBands(colors.slice(0, 1)), colors[0]);
  assert.equal(fieldBands(colors.slice(0, 2)), "linear-gradient(to bottom, #f8e6ab 0% 50%, #cde6fa 50% 100%)");
  assert.match(fieldBands(colors), /#f8e6ab .*#cde6fa .*#e8d9f6 .*#cbece1 .*100%/);
});
