/** Split source text at evidence boundaries and render every clickable match. */

import { formatPath } from "./inspection.mjs";

const HIGHLIGHT_COLORS = ["#dceede", "#f7e6bf", "#dee8f9", "#f6dfea", "#ebdff7", "#d9eff0"];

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
    return {
      start,
      end,
      text: characters.slice(start, end).join(""),
      items: [...active.keys()].sort((a, b) => a - b),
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

function highlightColor(path) {
  const field = path.filter((part) => typeof part === "string").join(".");
  let hash = 0;
  for (const character of field) hash = (hash * 31 + character.codePointAt(0)) >>> 0;
  return HIGHLIGHT_COLORS[hash % HIGHLIGHT_COLORS.length];
}

function createHighlight(text, items, evidence) {
  const mark = document.createElement("mark");
  mark.className = "evidence-highlight";
  mark.setAttribute("role", "button");
  mark.setAttribute("aria-pressed", "false");
  mark.tabIndex = 0;
  mark.textContent = text;
  mark.setAttribute("aria-description", items.map((index) => {
    const item = evidence[index];
    const label = formatPath(item.path);
    return item.confidence == null ? label : `${label} · Confidence ${item.confidence}`;
  }).join("\n"));
  mark.style.setProperty("--highlight", highlightColor(evidence[items[0]].path));
  mark.toggleAttribute("data-overlap", items.length > 1);
  return mark;
}

export function renderSource(container, characters, evidence, selectHighlight) {
  const fragment = document.createDocumentFragment();
  const highlights = [];
  for (const { start, end, text, items } of evidenceSegments(characters, evidence)) {
    if (!items.length) {
      fragment.append(text);
    } else {
      const mark = createHighlight(text, items, evidence);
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
  container.replaceChildren(fragment);
  return highlights;
}
