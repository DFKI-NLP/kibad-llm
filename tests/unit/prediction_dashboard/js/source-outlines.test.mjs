/** Test selection outline geometry and which source segments keep their underlines. */

import assert from "node:assert/strict";
import test from "node:test";

import { createSourceOutlines } from "../../../../docs/prediction-dashboard/source-outlines.mjs";

/** Create a mark with one or more measured inline fragments. */
function mark(rects, borderBottomWidth = "1px") {
  const attributes = new Set();
  return {
    attributes,
    borderBottomWidth,
    getClientRects: () => rects,
    setAttribute: (name) => attributes.add(name),
    removeAttribute: (name) => attributes.delete(name),
  };
}

test("outlines joined highlights and restores underlines when selection changes", (t) => {
  const elements = [];
  globalThis.document = {
    createElement() {
      const element = {
        isConnected: true,
        style: { setProperty(name, value) { this[name] = value; } },
        setAttribute() {},
        replaceChildren(fragment) { this.children = fragment.children; },
        remove() { this.children = []; },
      };
      elements.push(element);
      return element;
    },
    createDocumentFragment: () => ({
      children: [],
      append(child) { this.children.push(child); },
    }),
  };
  globalThis.ResizeObserver = class { observe() {} };
  globalThis.getComputedStyle = ({ borderBottomWidth }) => ({ paddingBottom: "3px", borderBottomWidth });
  t.after(() => {
    delete globalThis.document;
    delete globalThis.ResizeObserver;
    delete globalThis.getComputedStyle;
  });

  const select = createSourceOutlines({
    clientLeft: 0, clientTop: 0, scrollLeft: 0, scrollTop: 0,
    getClientRects: () => [{}],
    getBoundingClientRect: () => ({ left: 0, top: 0 }),
  });
  const [layer] = elements;

  const first = mark([{ top: 0, bottom: 20, left: 0, right: 30 }]);
  const shared = mark([
    { top: 0, bottom: 22, left: 30, right: 50 },
    { top: 32, bottom: 54, left: 0, right: 10 },
  ], "3px");
  const other = mark([{ top: 32, bottom: 52, left: 10, right: 40 }]);
  const outlined = () => [first, shared, other].map(({ attributes }) => attributes.has("data-outlined"));

  select([[shared], [first, shared]]);
  assert.deepEqual(outlined(), [true, true, false]);
  assert.deepEqual(layer.children.map(({ style }) => [style.top, style.left, style.width, style.height,
    style["--source-outline-offset"]]), [
    ["0px", "30px", "20px", "16px", "2px"],
    ["32px", "0px", "10px", "16px", "2px"],
    ["0px", "0px", "50px", "16px", "4px"],
    ["32px", "0px", "10px", "16px", "4px"],
  ]);

  select([[other]]);
  assert.deepEqual(outlined(), [false, false, true]);
  select([]);
  assert.deepEqual(outlined(), [false, false, false]);
  assert.deepEqual(layer.children, []);
});
