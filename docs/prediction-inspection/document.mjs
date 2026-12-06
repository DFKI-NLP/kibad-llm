/** Project request evidence onto the document and locate related saved records. */

import { isRecord, valueAtPath } from "./inspection.mjs";

export function documentEvidence(document) {
  return document.requests.flatMap((request) => request.evidence.map((item) => {
    const [field, index] = item.path;
    const fieldItem = typeof index === "number";
    const recordDepth = fieldItem ? 2 : 1;
    return {
      ...item,
      field,
      fieldItem,
      path: item.path.filter((part) => typeof part === "string"),
      record: valueAtPath(request.extraction, item.path.slice(0, recordDepth)),
      recordPath: item.path.slice(recordDepth),
      value: valueAtPath(request.extraction, item.path),
      spans: item.spans.map(([start, end]) => [request.start + start, request.start + end]),
    };
  }));
}

function recordKey(value) {
  if (Array.isArray(value)) return `[${value.map(recordKey).join(",")}]`;
  if (!isRecord(value)) return JSON.stringify(value);
  // Saved records can differ in key order or omit null-valued fields.
  return `{${Object.keys(value).sort()
    .filter((key) => value[key] !== null)
    .map((key) => `${JSON.stringify(key)}:${recordKey(value[key])}`).join(",")}}`;
}

function trendFields(record) {
  if (!isRecord(record)) return record;
  // Match the Wald full-compound evaluation rule.
  const { Untergruppe_RoteListen, ...fields } = record;
  return fields;
}

export function recordView(data, mode, evidence, reference = false) {
  if (mode === "full") return data;
  if (evidence?.field === undefined) return undefined;
  const field = valueAtPath(data, [evidence.field]);
  if (mode === "field") return field;
  if (field === undefined || evidence.record === undefined || evidence.value === undefined ||
      (reference && evidence.reference_match === false)) return undefined;

  let matches;
  if (reference && evidence.field === "organism_trends") {
    const key = recordKey(trendFields(evidence.record));
    matches = (record) => recordKey(trendFields(record)) === key;
  } else if (reference && evidence.reference_match === true) {
    // Core reference membership uses the selected leaf within the enclosing record.
    const key = recordKey(evidence.value);
    matches = (record) => recordKey(valueAtPath(record, evidence.recordPath)) === key;
  } else {
    const key = recordKey(evidence.record);
    matches = (record) => recordKey(record) === key;
  }

  const candidates = evidence.fieldItem && Array.isArray(field) ? field : [field];
  const records = candidates.filter(matches);
  if (records.length === 0) return undefined;
  return records.length === 1 ? records[0] : records;
}
