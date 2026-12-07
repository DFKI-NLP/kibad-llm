/** Split source text at evidence boundaries and render every clickable match. */

import { groupEvidenceByQuote } from "./document.mjs";
import { formatPath } from "./inspection.mjs";
import { evidenceFieldKey, fieldBands } from "./source-colors.mjs";

const STRIPED_QUOTE_COUNT = 4;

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

/** Find the distinct full spans covering this part of the source. */
export function evidenceSpansAt({ start, end, items }, evidence) {
  const spans = new Map();
  for (const index of items) {
    for (const span of evidence[index].spans) {
      if (span[0] <= start && span[1] >= end) spans.set(span.join(":"), span);
    }
  }
  return [...spans.values()].sort(([aStart, aEnd], [bStart, bEnd]) => (aEnd - aStart) - (bEnd - bStart));
}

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

function renderLegend(legend, fields, palette, { striped, overlap }) {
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
  if (overlap) {
    const item = document.createElement("li");
    item.textContent = "Overlapping quotes";
    item.setAttribute("data-overlap", "");
    entries.push(item);
  }
  legend.replaceChildren(...entries);
  legend.hidden = !entries.length;
}

export function renderSource({ container, legend, characters, evidence, palette, selectHighlight }) {
  const fragment = document.createDocumentFragment();
  const highlights = [];
  const fieldsByItem = evidence.map(({ path }) => evidenceFieldKey(path));
  const seenFields = new Set();
  let hasStripedHighlight = false;
  let hasOverlap = false;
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
      hasOverlap ||= overlap;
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
  renderLegend(legend, seenFields, palette, { striped: hasStripedHighlight, overlap: hasOverlap });
  container.replaceChildren(fragment);
  return highlights;
}
