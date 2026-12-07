/** Assign evidence field colors once for the whole inspection file. */

import { formatPath } from "./inspection.mjs";

const colors = ["#58beba", "#7db8f2", "#b59ade", "#93d1a5", "#f1aa71", "#f7de6a", "#e48ba7", "#a9a9a2"];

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

/** Look up field colors by prediction evidence key for anchors with a source match. */
export function matchedEvidenceColors(evidence, palette) {
  const colorsByKey = new Map();
  for (const { key, path, spans } of evidence) {
    if (key !== undefined && spans.length) {
      colorsByKey.set(key, palette.get(evidenceFieldKey(path)).color);
    }
  }
  return colorsByKey;
}

/** Give each field an equally sized band in a consistent order. */
export function fieldBands(fieldColors) {
  if (fieldColors.length <= 1) return fieldColors[0];
  const stops = fieldColors.map((color, index) => {
    const start = index * 100 / fieldColors.length;
    const end = (index + 1) * 100 / fieldColors.length;
    return `${color} ${start}% ${end}%`;
  });
  return `linear-gradient(to bottom, ${stops.join(", ")})`;
}
