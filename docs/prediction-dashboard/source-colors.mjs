/** Assign evidence field colors once for the whole inspection file. */

import { formatPath } from "./inspection.mjs";

const colors = ["#f8e6ab", "#cde6fa", "#e8d9f6", "#cbece1", "#f7d3ca", "#e5edb8", "#f4d2e6", "#cbd6f0"];
export const MAX_FIELD_BANDS = 3;

export function evidenceFieldKey(path) {
  return JSON.stringify(path.filter((part) => typeof part === "string"));
}

export function sourceFieldPalette(documents) {
  const keys = new Set();
  for (const { requests } of documents) {
    for (const { evidence } of requests) {
      for (const { path, spans } of evidence) {
        if (spans.length) keys.add(evidenceFieldKey(path));
      }
    }
  }
  return new Map([...keys].sort().map((key, index) => [key, {
    label: formatPath(JSON.parse(key)),
    color: colors[index] ?? `hsl(${(index * 137.507764) % 360} 56% 87%)`,
  }]));
}

/** Give each field an equally sized band in a consistent order. */
export function fieldBands(fieldColors) {
  if (fieldColors.length <= 1) return fieldColors[0];
  if (fieldColors.length > MAX_FIELD_BANDS) return undefined;
  const stops = fieldColors.map((color, index) => {
    const start = index * 100 / fieldColors.length;
    const end = (index + 1) * 100 / fieldColors.length;
    return `${color} ${start}% ${end}%`;
  });
  return `linear-gradient(to bottom, ${stops.join(", ")})`;
}
