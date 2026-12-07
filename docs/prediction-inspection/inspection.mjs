/** Read the inspection JSON contract and look up values in the extraction tree. */

export function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

/** Key for exact matches, ignoring object key order and null-valued fields. */
export function recordKey(value) {
  if (Array.isArray(value)) return `[${value.map(recordKey).join(",")}]`;
  if (!isRecord(value)) return JSON.stringify(value);
  return `{${Object.keys(value).sort()
    .filter((key) => value[key] !== null)
    .map((key) => `${JSON.stringify(key)}:${recordKey(value[key])}`).join(",")}}`;
}

function rangeFits(start, end, length) {
  return Number.isInteger(start) && Number.isInteger(end) &&
    0 <= start && start <= end && end <= length;
}

function codePointLength(text) {
  // An astral character occupies two UTF-16 code units and one code point.
  const surrogatePairs = text.match(/[\uD800-\uDBFF][\uDC00-\uDFFF]/g);
  return text.length - (surrogatePairs?.length ?? 0);
}

function isPath(path) {
  return Array.isArray(path) &&
    path.every((part) => typeof part === "string" || (Number.isInteger(part) && part >= 0));
}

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

function isComparison(node, prediction) {
  if (!isRecord(node)) return false;
  switch (node.kind) {
    case "object":
      return Array.isArray(node.fields) && node.fields.every((field) =>
        Array.isArray(field) && field.length === 2 && typeof field[0] === "string" &&
        isComparison(field[1], prediction));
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
    if (Object.hasOwn(entry, "reference") && !isRecord(entry.reference)) {
      throw new Error(`Reference in ${entry.file_name} must be a JSON object when provided.`);
    }
    if (Object.hasOwn(entry, "text_hash_mismatch") && typeof entry.text_hash_mismatch !== "boolean") {
      throw new Error(`Invalid text hash mismatch flag in ${entry.file_name}.`);
    }
    const validComparison = entry.comparison === null
      ? entry.prediction === null && entry.reference === undefined
      : isComparison(entry.comparison, entry.prediction);
    if (!validComparison) {
      throw new Error(`Invalid comparison in ${entry.file_name}.`);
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

export function valueAtPath(value, path) {
  for (const part of path) {
    if (!value || typeof value !== "object" || !Object.hasOwn(value, part)) {
      return undefined;
    }
    value = value[part];
  }
  return value;
}

export function formatPath(path) {
  return path.map((part, index) => {
    if (typeof part === "number") return `[${part}]`;
    return index === 0 ? part : `.${part}`;
  }).join("") || "Extraction";
}
