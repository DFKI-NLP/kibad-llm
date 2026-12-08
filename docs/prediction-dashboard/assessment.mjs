/** Store and export manual ratings for one inspection JSON file. */

import { comparisonChildren } from "./comparison.mjs";

export const ratingIcons = {
  accepted: "👍",
  "needs-correction": "👎",
};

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
 * @returns {Object} Access to the ratings and the export.
 */
export function createAssessment(documents, fingerprint, storage) {
  const records = [];
  const ids = new WeakMap();
  const key = `kibad-prediction-assessment:${fingerprint}`;

  /** Index a scalar with both original paths when it appears on both sides. */
  function index(node, fileName) {
    const targets = [];
    if (node.prediction_path !== undefined) targets.push({ side: "prediction", path: node.prediction_path });
    if (node.reference_path !== undefined) targets.push({ side: "reference", path: node.reference_path });
    if (targets.length) {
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
      Number.isInteger(id) && records[id] != null &&
      typeof rating === "string" && Object.hasOwn(ratingIcons, rating)));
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
    try {
      if (ratings.size) storage.setItem(key, JSON.stringify([...ratings]));
      else storage.removeItem(key);
      return true;
    } catch {
      return false;
    }
  }

  /** Serialise every rated value in the input's order, regardless of the active view. */
  function toJSON() {
    return {
      version: 1,
      inspection_sha256: fingerprint,
      ratings: Array.from(ratings.keys()).sort((left, right) => left - right)
        .map((id) => ({ ...records[id], rating: ratings.get(id) })),
    };
  }

  return {
    has: (node) => ids.has(node),
    ratingFor: (node) => ratings.get(ids.get(node)),
    apply,
    toJSON,
  };
}
