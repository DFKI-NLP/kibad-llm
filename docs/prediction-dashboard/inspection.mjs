/** Read the inspection JSON contract and look up values in the extraction tree. */

import { comparisonChildren, createPredictionLookup } from "./comparison.mjs";
import validateInspectionSchema, { inspectionVersion } from "./validate-inspection-schema.mjs";

/**
 * Identify JSON objects in parsed data.
 * @param {*} value Parsed JSON value.
 * @returns {boolean} Whether the value is an object containing named fields.
 */
export function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

/**
 * Measure the source with the same offsets as the Python exporter.
 * @param {string} text Full source Markdown.
 * @returns {number} Length in Unicode code points.
 */
function codePointLength(text) {
  // An astral character occupies two UTF-16 code units and one code point.
  const surrogatePairs = text.match(/[\uD800-\uDBFF][\uDC00-\uDFFF]/g);
  return text.length - (surrogatePairs?.length ?? 0);
}

/**
 * Check that a path resolves to the value shown by a comparison node.
 * @param {Object} node Comparison value with an original path.
 * @param {*} value Value resolved at that path.
 * @param {"prediction" | "reference"} source Side of the comparison being checked.
 * @returns {boolean} Whether the source is consistent with the displayed value.
 */
function matchesValue(node, value, source) {
  if (node.kind === "leaf") return node.value === value;
  if (node.kind === "object") {
    // A full reference can retain fields even when none of them are comparable.
    return !Object.keys(node.fields).length && isRecord(value) &&
      (source === "reference" || !Object.keys(value).length);
  }
  return node.kind === "array" && !node.items.length && Array.isArray(value) && !value.length;
}

/**
 * Check that the comparison can display and resolve values from both sources.
 * @param {Object} node Schema-validated comparison subtree.
 * @param {Object} entry Inspection document with the original prediction and reference.
 * @returns {boolean} Whether all leaf values are displayable and linked paths resolve to their values.
 */
function comparisonMatchesSources(node, entry) {
  for (const [source, path] of [["prediction", node.prediction_path], ["reference", node.reference_path]]) {
    if (path === undefined) continue;
    if (entry[source] === null || !matchesValue(node, valueAtPath(entry[source], path), source)) return false;
  }
  return (typeof node.value !== "number" || Number.isFinite(node.value)) &&
    comparisonChildren(node).every((child) => comparisonMatchesSources(child, entry));
}

/** Check that linked evidence resolves to the same scalar field in the validated comparison. */
function validEvidencePaths({ extraction_path: path, prediction_path: target }, extraction, predictionAt) {
  const value = valueAtPath(extraction, path);
  if (value === undefined) return false;
  if (target === null) return true;
  return predictionAt(target)?.value === value &&
    path.length === target.length && path.every((part, i) =>
      typeof part === "number" ? typeof target[i] === "number" : part === target[i]);
}

/**
 * Check the parsed export before the viewer renders it.
 * @param {*} data Parsed inspection file.
 * @returns {Object} The validated export.
 * @throws {Error} If the file format, request ranges, or comparison are invalid.
 */
export function readInspection(data) {
  if (data?.version !== inspectionVersion) {
    throw new Error(`Expected a version ${inspectionVersion} inspection JSON export. Re-export the saved predictions.`);
  }
  if (!validateInspectionSchema(data)) {
    const [{ instanceLocation }] = validateInspectionSchema.errors;
    throw new Error(`Invalid inspection JSON at ${instanceLocation}. Re-export the saved predictions.`);
  }

  for (const entry of data.documents) {
    if (entry.comparison !== null && !comparisonMatchesSources(entry.comparison, entry)) {
      throw new Error(`Invalid comparison in ${entry.file_name}. Re-export the saved predictions.`);
    }
    const predictionAt = createPredictionLookup(entry.comparison, entry.file_name);
    const length = codePointLength(entry.text);
    for (const request of entry.requests) {
      const requestLength = request.end - request.start;
      if (request.evidence.some((item) => !validEvidencePaths(item, request.extraction, predictionAt))) {
        throw new Error(`Invalid evidence path in ${entry.file_name}.`);
      }
      if (requestLength < 0 || request.end > length ||
          request.evidence.some(({ spans }) => spans.some(([start, end]) => start >= end || end > requestLength))) {
        throw new Error(`Invalid extraction request in ${entry.file_name}.`);
      }
    }
  }
  return data;
}

/**
 * Resolve a path using the saved value's own fields and indices.
 * @param {*} value Root of the extraction or prediction.
 * @param {Array<string | number>} path Object keys and array indices.
 * @returns {*} Value at the path, or undefined if a path part is missing.
 */
export function valueAtPath(value, path) {
  for (const part of path) {
    if (!value || typeof value !== "object" || Array.isArray(value) !== (typeof part === "number") || !Object.hasOwn(value, part)) {
      return undefined;
    }
    value = value[part];
  }
  return value;
}

/**
 * Format a path for the evidence and request usage labels.
 * @param {Array<string | number>} path Object keys and array indices.
 * @returns {string} Dotted object keys with bracketed indices, or a label for the root.
 */
export function formatPath(path) {
  return path.map((part, index) => {
    if (typeof part === "number") return `[${part}]`;
    return index === 0 ? part : `.${part}`;
  }).join("") || "Extraction";
}
