/** Draw the full extent of selected evidence over the clickable source segments. */

/**
 * Merge adjacent rectangles on each wrapped line of the occurrence.
 * @param {HTMLElement[]} marks Highlight segments belonging to one occurrence.
 * @returns {Object[]} Combined viewport bounds for each line.
 */
function lineRects(marks) {
  const rectangles = marks.flatMap((mark) => {
    const { paddingBottom, borderBottomWidth } = getComputedStyle(mark);
    const underlineSpace = parseFloat(paddingBottom) + parseFloat(borderBottomWidth);
    // Measure the filled area so the outline has the same gap below as above.
    return [...mark.getClientRects()].map(({ top, bottom, left, right }) => ({
      top, bottom: bottom - underlineSpace, left, right,
    }));
  }).sort((a, b) => a.top - b.top || a.left - b.left);
  const lines = [];
  for (const { top, bottom, left, right } of rectangles) {
    if (left === right) continue;
    const last = lines.at(-1);
    if (last && last.top === top && left <= last.right + 1) {
      last.right = Math.max(last.right, right);
      last.bottom = Math.max(last.bottom, bottom);
    } else {
      lines.push({ top, bottom, left, right });
    }
  }
  return lines;
}

/**
 * Replace selected occurrences' underlines with an outline on each wrapped line.
 * @param {HTMLElement} source Scrollable source Markdown pane.
 * @returns {Function} Update the outlined groups of marks, or clear them with an empty list.
 */
export function createSourceOutlines(source) {
  const layer = document.createElement("span");
  layer.className = "source-outlines";
  layer.setAttribute("aria-hidden", "true");
  let groups = [];

  /** Position the outlines within the scrollable source using the marks' current bounds. */
  function draw() {
    if (!groups.length || !source.getClientRects().length) {
      layer.remove();
      return;
    }
    const sourceRect = source.getBoundingClientRect();
    const originX = sourceRect.left + source.clientLeft - source.scrollLeft;
    const originY = sourceRect.top + source.clientTop - source.scrollTop;
    const fragment = document.createDocumentFragment();
    groups.forEach((marks, index) => {
      for (const { top, bottom, left, right } of lineRects(marks)) {
        const outline = document.createElement("span");
        outline.className = "source-outline";
        outline.style.top = `${top - originY}px`;
        outline.style.left = `${left - originX}px`;
        outline.style.width = `${right - left}px`;
        outline.style.height = `${bottom - top}px`;
        outline.style.setProperty("--source-outline-offset", `${2 + Math.min(index, 2) * 2}px`);
        fragment.append(outline);
      }
    });
    layer.replaceChildren(fragment);
    if (!layer.isConnected) source.append(layer);
  }

  new ResizeObserver(draw).observe(source);
  /**
   * Replace the set of outlined evidence occurrences.
   * @param {HTMLElement[][]} occurrences Groups of marks, one per occurrence.
   */
  return function showOutlines(occurrences) {
    for (const mark of groups.flat()) mark.removeAttribute("data-outlined");
    groups = occurrences;
    for (const mark of groups.flat()) mark.setAttribute("data-outlined", "");
    draw();
  };
}
