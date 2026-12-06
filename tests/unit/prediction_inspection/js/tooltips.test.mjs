/** Test tooltip placement around the extraction details controls. */

import assert from "node:assert/strict";
import test from "node:test";

import { tooltipPosition } from "../../../../docs/prediction-inspection/tooltips.mjs";

test("keeps a tooltip below its trigger and within the right edge", () => {
  const anchor = { left: 260, top: 20, bottom: 45 };
  const tooltip = { width: 200, height: 40 };
  assert.deepEqual(tooltipPosition(anchor, tooltip, { width: 320, height: 480 }), {
    left: 112,
    top: 45,
  });
});

test("places a tooltip above its trigger when it would run off the bottom", () => {
  const anchor = { left: 3, top: 425, bottom: 460 };
  const tooltip = { width: 200, height: 40 };
  assert.deepEqual(tooltipPosition(anchor, tooltip, { width: 320, height: 480 }), {
    left: 8,
    top: 385,
  });
});
