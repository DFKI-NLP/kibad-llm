/** Test how the dashboard selects and positions tooltip previews. */

import assert from "node:assert/strict";
import test from "node:test";

import { installTooltips, tooltipPosition } from "../../../../docs/prediction-dashboard/tooltips.mjs";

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

test("opens only explicitly provided previews on hover or keyboard focus", (t) => {
  /** Model the workspace trigger and the attributes used to find it. */
  class Target {
    connected = true;

    constructor(tooltip) {
      this.dataset = { tooltip };
    }

    closest(selector) {
      if (selector === "[aria-description]") return this;
      return selector === "[data-tooltip]" && this.dataset.tooltip !== undefined ? this : null;
    }

    matches(selector) { return selector === ":focus-visible"; }

    getClientRects() { return this.connected ? [this.getBoundingClientRect()] : []; }

    getBoundingClientRect() { return { left: 10, top: 10, bottom: 30 }; }
  }

  const events = new Map();
  /** Record an event handler so the test can drive the matching event. */
  const addEventListener = (name, callback) => events.set(name, callback);
  const preview = new Target("habitat");
  const described = new Target();
  const popup = { style: {}, offsetWidth: 100, offsetHeight: 40, setAttribute() {} };
  const setting = { checked: true, addEventListener };
  const workspace = { addEventListener, contains: (target) => target instanceof Target };
  Object.assign(globalThis, {
    Element: Target,
    document: {
      createElement: () => popup,
      documentElement: { clientWidth: 320 },
      body: { append() {} },
      addEventListener,
    },
    window: { addEventListener, innerHeight: 480 },
  });
  t.after(() => {
    delete globalThis.Element;
    delete globalThis.document;
    delete globalThis.window;
  });

  const refresh = installTooltips(workspace, setting);
  events.get("pointermove")({ target: described, pointerType: "mouse" });
  assert.equal(popup.hidden, true);
  events.get("pointermove")({ target: preview, pointerType: "touch" });
  assert.equal(popup.hidden, true);
  events.get("pointermove")({ target: preview, pointerType: "mouse" });
  assert.equal(popup.hidden, false);
  assert.equal(popup.textContent, "habitat");
  events.get("pointerout")({ relatedTarget: popup });
  assert.equal(popup.hidden, false);
  events.get("keydown")({ key: "Escape" });
  assert.equal(popup.hidden, true);
  events.get("focusin")({ target: preview });
  assert.equal(popup.hidden, false);
  preview.connected = false;
  refresh();
  assert.equal(popup.hidden, true);
  preview.connected = true;
  events.get("focusin")({ target: preview });
  assert.equal(popup.hidden, false);
  setting.checked = false;
  events.get("change")();
  events.get("focusin")({ target: preview });
  assert.equal(popup.hidden, true);
});
