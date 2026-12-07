/** Draw the full extent of selected evidence over the clickable source segments. */

function lineRects(marks) {
  const rectangles = marks.flatMap((mark) => [...mark.getClientRects()])
    .sort((a, b) => a.top - b.top || a.left - b.left);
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

/** Outline each group of marks as one occurrence, with a border on each wrapped line. */
export function createSourceOutlines(source) {
  const layer = document.createElement("span");
  layer.className = "source-outlines";
  layer.setAttribute("aria-hidden", "true");
  let groups = [];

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
        outline.style.outlineOffset = `${Math.min(index, 2) * 2}px`;
        fragment.append(outline);
      }
    });
    layer.replaceChildren(fragment);
    if (!layer.isConnected) source.append(layer);
  }

  new ResizeObserver(draw).observe(source);
  return function showOutlines(occurrences) {
    groups = occurrences;
    draw();
  };
}
