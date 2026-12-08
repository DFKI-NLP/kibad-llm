/** Split source text at evidence boundaries and render every clickable match. */

import { groupEvidenceByQuote } from "./document.mjs";
import { formatPath } from "./inspection.mjs";
import { evidenceFieldKey, fieldBands } from "./source-colors.mjs";

const STRIPED_QUOTE_COUNT = 4;

/**
 * Split the source wherever an evidence occurrence starts or ends.
 * @param {string[]} characters Source Markdown split into Unicode code points.
 * @param {Object[]} evidence Evidence with document-relative spans.
 * @returns {Object[]} Adjacent source segments with covering evidence indices and quote counts.
 */
export function evidenceSegments(characters, evidence) {
  const events = new Map([[0, []], [characters.length, []]]);
  evidence.forEach((item, index) => {
    for (const [start, end] of item.spans) {
      if (!events.has(start)) events.set(start, []);
      if (!events.has(end)) events.set(end, []);
      events.get(start).push([index, 1]);
      events.get(end).push([index, -1]);
    }
  });

  const boundaries = [...events.keys()].sort((a, b) => a - b);
  const active = new Map();
  return boundaries.slice(0, -1).map((start, index) => {
    for (const [item, change] of events.get(start)) {
      const count = (active.get(item) ?? 0) + change;
      if (count === 0) active.delete(item);
      else active.set(item, count);
    }
    const end = boundaries[index + 1];
    const items = [...active.keys()].sort((a, b) => a - b);
    return {
      start,
      end,
      text: characters.slice(start, end).join(""),
      items,
      quoteCount: groupEvidenceByQuote(evidence, items).size,
    };
  });
}

/**
 * Find the distinct full spans covering a highlighted segment.
 * @param {Object} segment Source offsets and covering evidence indices.
 * @param {Object[]} evidence Evidence with document-relative spans.
 * @returns {number[][]} Covering spans ordered from shortest to longest.
 */
export function evidenceSpansAt({ start, end, items }, evidence) {
  const spans = new Map();
  for (const index of items) {
    for (const span of evidence[index].spans) {
      if (span[0] <= start && span[1] >= end) spans.set(span.join(":"), span);
    }
  }
  return [...spans.values()].sort(([aStart, aEnd], [bStart, bEnd]) => (aEnd - aStart) - (bEnd - bStart));
}

/**
 * Create a focusable source highlight with a description of its linked fields.
 * @param {Object} segment Visible segment text and evidence indices.
 * @param {Object[]} evidence Evidence for the whole document.
 * @param {Object} style Fill and overlap indicators for this segment.
 * @returns {HTMLElement} The unmounted highlight.
 */
function createHighlight({ text, items }, evidence, { overlap, striped, background }) {
  const mark = document.createElement("mark");
  mark.className = "evidence-highlight";
  mark.setAttribute("role", "button");
  mark.setAttribute("aria-pressed", "false");
  mark.tabIndex = 0;
  mark.textContent = text;
  const description = items.map((index) => {
    const item = evidence[index];
    const label = formatPath(item.path);
    return item.confidence == null ? label : `${label} · Confidence ${item.confidence}`;
  });
  if (overlap) description.unshift("Overlapping evidence quotes.");
  mark.setAttribute("aria-description", description.join("\n"));
  if (background) mark.style.setProperty("--highlight", background);
  mark.toggleAttribute("data-many-quotes", striped);
  mark.toggleAttribute("data-overlap", overlap);
  return mark;
}

/**
 * Show the field colors and the stripe label when the source uses it.
 * @param {HTMLElement} legend Destination list.
 * @param {Set<string>} fields Keys for fields represented in this source.
 * @param {Map} palette Shared field labels and colors.
 * @param {boolean} striped Whether any segment uses the overlap stripe fill.
 */
function renderLegend(legend, fields, palette, striped) {
  const entries = [...fields].sort().map((key) => {
    const { label, color } = palette.get(key);
    const item = document.createElement("li");
    item.className = "field-color";
    item.textContent = label;
    item.style.setProperty("--highlight", color);
    return item;
  });
  if (striped) {
    const item = document.createElement("li");
    item.textContent = `${STRIPED_QUOTE_COUNT}+ evidence quotes`;
    item.setAttribute("data-many-quotes", "");
    entries.push(item);
  }
  legend.replaceChildren(...entries);
  legend.hidden = !entries.length;
}

/**
 * Render source text and its focusable evidence highlights.
 * @param {Object} options Source and legend elements, code points, evidence, palette, and selection handler.
 * @returns {Object[]} Highlight elements with document offsets and evidence indices.
 */
export function renderSource({ container, legend, characters, evidence, palette, selectHighlight }) {
  const fragment = document.createDocumentFragment();
  const highlights = [];
  const fieldsByItem = evidence.map(({ path }) => evidenceFieldKey(path));
  const seenFields = new Set();
  let hasStripedHighlight = false;
  for (const segment of evidenceSegments(characters, evidence)) {
    const { start, end, text, items, quoteCount } = segment;
    if (!items.length) {
      fragment.append(text);
    } else {
      const fields = [...new Set(items.map((index) => fieldsByItem[index]))].sort();
      for (const key of fields) seenFields.add(key);
      const striped = quoteCount >= STRIPED_QUOTE_COUNT;
      const overlap = quoteCount > 1;
      hasStripedHighlight ||= striped;
      const background = striped ? undefined : fieldBands(fields.map((key) => palette.get(key).color));
      const mark = createHighlight(segment, evidence, { overlap, striped, background });
      const highlight = { mark, items, start, end };
      mark.addEventListener("click", () => selectHighlight(highlight));
      mark.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          selectHighlight(highlight);
        }
      });
      highlights.push(highlight);
      fragment.append(mark);
    }
  }
  renderLegend(legend, seenFields, palette, hasStripedHighlight);
  container.replaceChildren(fragment);
  return highlights;
}
