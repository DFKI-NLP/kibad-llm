/** Test the colors shared by source highlights and their legend. */

import assert from "node:assert/strict";
import test from "node:test";

import {
  evidenceFieldKey, fieldBands, sourceFieldPalette,
} from "../../../../docs/prediction-dashboard/source-colors.mjs";

test("assigns distinct field colors consistently across documents and array indices", () => {
  const document = (evidence) => ({ requests: [{ evidence }] });
  const first = document([
    { path: ["taxa", 0, "name"], spans: [[0, 1]] },
    { path: ["unmatched"], spans: [] },
  ]);
  const second = document([
    { path: ["taxa", 4, "name"], spans: [[2, 3]] },
    { path: ["habitat", 1], spans: [[2, 4]] },
  ]);
  const palette = sourceFieldPalette([first, second]);
  assert.deepEqual(palette, sourceFieldPalette([second, first]));
  assert.equal(palette.size, 2);
  const taxon = palette.get(evidenceFieldKey(["taxa", 2, "name"]));
  assert.equal(taxon.label, "taxa.name");
  assert.notEqual(taxon.color, palette.get(evidenceFieldKey(["habitat"])).color);
});

test("paints up to three distinct field colors in horizontal bands", () => {
  const colors = ["#f8e6ab", "#cde6fa", "#e8d9f6"];
  assert.equal(fieldBands(colors.slice(0, 1)), colors[0]);
  assert.equal(fieldBands(colors.slice(0, 2)), "linear-gradient(to bottom, #f8e6ab 0% 50%, #cde6fa 50% 100%)");
  assert.match(fieldBands(colors), /#f8e6ab .*#cde6fa .*#e8d9f6 .*100%/);
  assert.equal(fieldBands([...colors, "#cbece1"]), undefined);
});
