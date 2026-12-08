/** Read the inspection JSON contract and look up values in the extraction tree. */

/**
 * Identify JSON objects in parsed data.
 * @param {*} value Parsed JSON value.
 * @returns {boolean} Whether the value is an object containing named fields.
 */
export function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

/**
 * Key for exact matches, ignoring object key order and null-valued fields.
 * @param {*} value Parsed JSON value.
 * @returns {string | undefined} Normalized key if the value exists.
 */
export function recordKey(value) {
  if (Array.isArray(value)) return `[${value.map(recordKey).join(",")}]`;
  if (!isRecord(value)) return JSON.stringify(value);
  return `{${Object.keys(value).sort()
    .filter((key) => value[key] !== null)
    .map((key) => `${JSON.stringify(key)}:${recordKey(value[key])}`).join(",")}}`;
}

/** Check that a half-open range has ordered integer offsets within its containing text. */
function rangeFits(start, end, length) {
  return Number.isInteger(start) && Number.isInteger(end) &&
    0 <= start && start <= end && end <= length;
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

/** Check that every path part is an object key or a nonnegative list index. */
function isPath(path) {
  return Array.isArray(path) &&
    path.every((part) => typeof part === "string" || (Number.isInteger(part) && part >= 0));
}

/** Check the evidence shape and ensure its spans fit within the request text. */
function isEvidence(evidence, length) {
  return isRecord(evidence) && isPath(evidence.path) &&
    typeof evidence.anchor === "string" &&
    Array.isArray(evidence.spans) &&
    evidence.spans.every((span) =>
      Array.isArray(span) && span.length === 2 &&
      span[0] < span[1] && rangeFits(span[0], span[1], length)
    );
}

const comparisonStatuses = new Set(["correct", "missing-prediction", "missing-reference", "ungraded"]);

/** Check the comparison shape and resolve any saved leaf paths against the prediction. */
function isComparison(node, prediction) {
  if (!isRecord(node)) return false;
  switch (node.kind) {
    case "object":
      return isRecord(node.fields) &&
        Object.values(node.fields).every((field) => isComparison(field, prediction));
    case "array":
      return Array.isArray(node.items) && node.items.every((item) => isComparison(item, prediction));
    case "alternatives":
      return isComparison(node.prediction, prediction) && isComparison(node.reference, prediction);
    case "leaf":
      return comparisonStatuses.has(node.status) &&
        (node.value === null || typeof node.value === "string" || typeof node.value === "boolean" ||
          Number.isFinite(node.value)) &&
        (!Object.hasOwn(node, "prediction_path") ||
          (isPath(node.prediction_path) && valueAtPath(prediction, node.prediction_path) === node.value));
    default:
      return false;
  }
}

/**
 * Check the parsed export before the viewer renders it.
 * @param {*} data Parsed inspection file.
 * @returns {Object} The validated export.
 * @throws {Error} If the file format, request ranges, or comparison are invalid.
 */
export function readInspection(data) {
  if (!isRecord(data) || data.version !== 2 || !Array.isArray(data.documents) ||
      !Array.isArray(data.skipped) || !data.skipped.every((name) => typeof name === "string")) {
    throw new Error("Expected a version 2 inspection JSON export. Re-export the saved predictions.");
  }

  for (const entry of data.documents) {
    if (!isRecord(entry) || typeof entry.file_name !== "string" ||
        typeof entry.text !== "string" || !Array.isArray(entry.requests)) {
      throw new Error("An inspection document is missing its filename, source text, or requests.");
    }
    if (!Object.hasOwn(entry, "prediction")) {
      throw new Error(`Missing prediction in ${entry.file_name}. Re-export the inspection JSON.`);
    }
    if (entry.prediction !== null && !isRecord(entry.prediction)) {
      throw new Error(`Prediction in ${entry.file_name} must be a JSON object or null.`);
    }
    if (typeof entry.has_reference !== "boolean") {
      throw new Error(`Invalid or missing has_reference in ${entry.file_name}. Re-export the saved predictions.`);
    }
    if (Object.hasOwn(entry, "text_hash_mismatch") && typeof entry.text_hash_mismatch !== "boolean") {
      throw new Error(`Invalid text hash mismatch flag in ${entry.file_name}.`);
    }
    const validComparison = entry.comparison === null
      ? entry.prediction === null && !entry.has_reference
      : isComparison(entry.comparison, entry.prediction);
    if (!validComparison) {
      throw new Error(`Invalid comparison in ${entry.file_name}. Re-export the saved predictions.`);
    }
    const length = codePointLength(entry.text);
    for (const request of entry.requests) {
      if (!isRecord(request) || !rangeFits(request.start, request.end, length) ||
          !Object.hasOwn(request, "extraction") || !Array.isArray(request.evidence) ||
          (Object.hasOwn(request, "metadata") && !isRecord(request.metadata)) ||
          !request.evidence.every((evidence) => isEvidence(evidence, request.end - request.start))) {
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
    if (!value || typeof value !== "object" || !Object.hasOwn(value, part)) {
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
