/** Store, import, and export manual ratings for one inspection JSON file. */

import { comparisonChildren } from "./comparison.mjs";

export const ratingIcons = {
  accepted: "👍",
  "needs-correction": "👎",
};
const ratingsVersion = 1;

/** Match a rating by its document and complete set of source paths. */
function ratingTargetKey({ file_name: fileName, targets: { prediction, reference } }) {
  return JSON.stringify([fileName, prediction, reference]);
}

/** Check that an uploaded rating has a path for one or both known sides. */
function hasValidTargetPaths(targets) {
  if (targets === null || typeof targets !== "object" || Array.isArray(targets)) return false;
  const entries = Object.entries(targets);
  return entries.length > 0 && entries.every(([side, path]) =>
    (side === "prediction" || side === "reference") && Array.isArray(path));
}

/** Validate a rating label in a file or browser draft. */
function isRating(rating) {
  return typeof rating === "string" && Object.hasOwn(ratingIcons, rating);
}

/**
 * Fingerprint the original inspection file bytes.
 * @param {ArrayBuffer} bytes The uploaded file or bundled example.
 * @returns {Promise<string | undefined>} SHA-256, when available in this browser context.
 */
export async function inspectionFingerprint(bytes) {
  if (!globalThis.crypto?.subtle) return undefined;
  const hash = new Uint8Array(await globalThis.crypto.subtle.digest("SHA-256", bytes));
  return Array.from(hash, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/**
 * Load a browser draft and index the rateable values by their order in the full inspection.
 * @param {Object[]} documents Inspection documents in upload order.
 * @param {string} fingerprint SHA-256 of the uploaded file.
 * @param {Storage} [storage] Storage for the browser draft.
 * @returns {Object} Access to the ratings, import, and export.
 */
export function createAssessment(documents, fingerprint, storage) {
  const records = [];
  const ids = new WeakMap();
  const key = `kibad-prediction-assessment:${fingerprint}`;

  /** Index a scalar with both original paths when it appears on both sides. */
  function index(node, fileName) {
    const targets = {};
    if (node.prediction_path !== undefined) targets.prediction = node.prediction_path;
    if (node.reference_path !== undefined) targets.reference = node.reference_path;
    if (Object.keys(targets).length) {
      if (node.kind === "leaf") {
        ids.set(node, records.length);
        records.push({ file_name: fileName, targets });
      } else {
        // Retain the slot so existing drafts still identify the same scalar values.
        records.push(null);
      }
    }
    for (const child of comparisonChildren(node)) index(child, fileName);
  }

  for (const { file_name: fileName, comparison } of documents) {
    if (comparison) index(comparison, fileName);
  }

  let ratings = new Map();
  try {
    storage ??= globalThis.localStorage;
    const saved = JSON.parse(storage.getItem(key) ?? "[]");
    ratings = new Map(saved.filter(([id, rating]) =>
      Number.isInteger(id) && records[id] != null && isRating(rating)));
  } catch {
    // The in-memory draft also works when browser storage is unavailable or invalid.
  }

  /** Assign or clear the same rating for the selected nodes, then save the draft. */
  function apply(nodes, rating) {
    for (const node of nodes) {
      const id = ids.get(node);
      if (id === undefined) continue;
      if (rating === undefined) ratings.delete(id);
      else ratings.set(id, rating);
    }
    return saveDraft();
  }

  /** Persist the current draft and report whether it was saved. */
  function saveDraft() {
    try {
      if (ratings.size) storage.setItem(key, JSON.stringify([...ratings]));
      else storage.removeItem(key);
      return true;
    } catch {
      return false;
    }
  }

  /**
   * Validate a full uploaded draft before replacing the current ratings.
   * @param {Object} data Parsed ratings JSON.
   * @param {Function} confirmReplacement Ask before changing or clearing existing ratings.
   * @returns {{count: number, saved: boolean} | undefined} Import result, or undefined if cancelled.
   */
  function replaceFromJSON(data, confirmReplacement) {
    if (data?.version !== ratingsVersion || typeof data.inspection_sha256 !== "string" || !Array.isArray(data.ratings)) {
      throw new Error(`Expected a version ${ratingsVersion} ratings JSON file.`);
    }
    if (data.inspection_sha256 !== fingerprint) {
      throw new Error("These ratings belong to a different inspection JSON file.");
    }

    const targetIds = new Map();
    for (const [id, record] of records.entries()) {
      if (record === null) continue;
      const target = ratingTargetKey(record);
      targetIds.set(target, targetIds.has(target) ? null : id);
    }

    const replacement = new Map();
    for (const [index, record] of data.ratings.entries()) {
      const label = `Rating ${index + 1}`;
      if (typeof record?.file_name !== "string" || !isRating(record.rating) || !hasValidTargetPaths(record.targets)) {
        throw new Error(`${label} has an invalid document, rating, or target path.`);
      }
      const id = targetIds.get(ratingTargetKey(record));
      if (id == null) throw new Error(`${label} does not identify a single rateable value in this inspection.`);
      if (replacement.has(id)) throw new Error(`${label} repeats a value already rated in this file.`);
      replacement.set(id, record.rating);
    }

    const overwrites = [...ratings].some(([id, rating]) => replacement.get(id) !== rating);
    if (overwrites && !confirmReplacement()) return undefined;
    ratings = replacement;
    return { count: ratings.size, saved: saveDraft() };
  }

  /** Serialise every rated value in the input's order, regardless of the active view. */
  function toJSON() {
    return {
      version: ratingsVersion,
      inspection_sha256: fingerprint,
      ratings: Array.from(ratings.keys()).sort((left, right) => left - right)
        .map((id) => ({ ...records[id], rating: ratings.get(id) })),
    };
  }

  return {
    has: (node) => ids.has(node),
    ratingFor: (node) => ratings.get(ids.get(node)),
    apply,
    replaceFromJSON,
    toJSON,
  };
}
