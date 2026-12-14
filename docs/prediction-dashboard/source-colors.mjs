/** Assign evidence field colors once for the whole inspection file. */

import { formatPath } from "./inspection.mjs";

const lightColors = ["#58beba", "#7db8f2", "#b59ade", "#93d1a5", "#f1aa71", "#f7de6a", "#e48ba7", "#a9a9a2"];
// Keep white text readable over every field color, including generated colors.
const darkColors = ["#176462", "#315f9c", "#67418e", "#307041", "#984820", "#745c16", "#943c64", "#4f555e"];

/**
 * Identify an evidence field across occurrences in different array positions.
 * @param {Array<string | number>} path Path within an extraction.
 * @returns {string} Serialized list of the path's object keys.
 */
export function evidenceFieldKey(path) {
  return JSON.stringify(path.filter((part) => typeof part === "string"));
}

/**
 * Assign consistent field colors across the documents in one export.
 * @param {Object[]} documents Inspection documents with their request evidence.
 * @returns {Map<string, {label: string, color: string, property: string, light: string, dark: string}>}
 *   Labels, palette colors, and shared CSS variables for fields with source spans.
 */
export function sourceFieldPalette(documents) {
  const keys = new Set();
  for (const { requests } of documents) {
    for (const { evidence } of requests) {
      for (const { extraction_path: path, spans } of evidence) {
        if (spans.length) keys.add(evidenceFieldKey(path));
      }
    }
  }
  return new Map([...keys].sort().map((key, index) => {
    const hue = (index * 137.507764) % 360;
    const property = `--evidence-field-color-${index}`;
    return [key, {
      label: formatPath(JSON.parse(key)),
      color: `var(${property})`,
      property,
      light: lightColors[index] ?? `hsl(${hue} 56% 87%)`,
      dark: darkColors[index] ?? `hsl(${hue} 50% 30%)`,
    }];
  }));
}

/**
 * Look up field colors by prediction evidence key for anchors with a source match.
 * @param {Object[]} evidence Evidence with document offsets and prediction path keys.
 * @param {Map} palette Shared field labels and colors.
 * @returns {Map<string, string>} Colors keyed by the matching prediction value.
 */
export function matchedEvidenceColors(evidence, palette) {
  const colorsByKey = new Map();
  for (const { key, path, spans } of evidence) {
    if (key !== undefined && spans.length) {
      colorsByKey.set(key, palette.get(evidenceFieldKey(path)).color);
    }
  }
  return colorsByKey;
}

/**
 * Give each field an equally sized band in a consistent order.
 * @param {string[]} fieldColors Colors ordered by their field keys.
 * @returns {string | undefined} A solid fill or a gradient with one band per field.
 */
export function fieldBands(fieldColors) {
  if (fieldColors.length <= 1) return fieldColors[0];
  const stops = fieldColors.map((color, index) => {
    const start = index * 100 / fieldColors.length;
    const end = (index + 1) * 100 / fieldColors.length;
    return `${color} ${start}% ${end}%`;
  });
  return `linear-gradient(to bottom, ${stops.join(", ")})`;
}
