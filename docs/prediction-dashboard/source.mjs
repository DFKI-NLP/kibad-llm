/** Split source text at evidence boundaries and render every clickable match. */

import { formatPath } from "./inspection.mjs";
import { evidenceFieldKey, fieldBands, MAX_FIELD_BANDS } from "./source-colors.mjs";

export function evidenceSegments(characters, evidence) {
  const events = new Map([[0, []], [characters.length, []]]);
  evidence.forEach((item, index) => {
    for (const [start, end] of item.spans) {
      if (!events.has(start)) events.set(start, []);
      if (!events.has(end)) events.set(end, []);
      const span = `${start}:${end}`;
      events.get(start).push([index, span, 1]);
      events.get(end).push([index, span, -1]);
    }
  });

  const boundaries = [...events.keys()].sort((a, b) => a - b);
  const active = new Map();
  const activeSpans = new Set();
  return boundaries.slice(0, -1).map((start, index) => {
    for (const [item, span, change] of events.get(start)) {
      const count = (active.get(item) ?? 0) + change;
      if (count === 0) active.delete(item);
      else active.set(item, count);
      if (change === 1) activeSpans.add(span);
      else activeSpans.delete(span);
    }
    const end = boundaries[index + 1];
    return {
      start,
      end,
      text: characters.slice(start, end).join(""),
      items: [...active.keys()].sort((a, b) => a - b),
      overlap: activeSpans.size > 1,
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

function createHighlight({ text, items, overlap }, evidence, fields, background) {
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
  if (overlap) description.unshift("Overlapping source spans.");
  mark.setAttribute("aria-description", description.join("\n"));
  if (background) mark.style.setProperty("--highlight", background);
  mark.toggleAttribute("data-many-fields", fields.length > MAX_FIELD_BANDS);
  mark.toggleAttribute("data-overlap", overlap);
  return mark;
}

function renderLegend(legend, fields, palette, manyFields, overlap) {
  const entries = [...fields].sort().map((key) => {
    const { label, color } = palette.get(key);
    const item = document.createElement("li");
    item.textContent = label;
    item.style.setProperty("--highlight", color);
    return item;
  });
  if (manyFields) {
    const item = document.createElement("li");
    item.textContent = `${MAX_FIELD_BANDS + 1}+ fields`;
    item.setAttribute("data-many-fields", "");
    entries.push(item);
  }
  if (overlap) {
    const item = document.createElement("li");
    item.textContent = "Overlapping spans";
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
  let manyFields = false;
  let overlappingSpans = false;
  for (const segment of evidenceSegments(characters, evidence)) {
    const { start, end, text, items, overlap } = segment;
    if (!items.length) {
      fragment.append(text);
    } else {
      const fields = [...new Set(items.map((index) => fieldsByItem[index]))].sort();
      for (const key of fields) seenFields.add(key);
      manyFields ||= fields.length > MAX_FIELD_BANDS;
      overlappingSpans ||= overlap;
      const background = fieldBands(fields.map((key) => palette.get(key).color));
      const mark = createHighlight(segment, evidence, fields, background);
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
  renderLegend(legend, seenFields, palette, manyFields, overlappingSpans);
  container.replaceChildren(fragment);
  return highlights;
}
