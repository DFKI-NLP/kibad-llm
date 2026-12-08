# Contributing to the Prediction dashboard

For export and review instructions, see the [Prediction dashboard guide](prediction-dashboard-docs.md).

## Inspection JSON format

The version 1 format stores source Markdown, final predictions, and per-request evidence for each document. The viewer validates the file structure against the [inspection JSON Schema](prediction-dashboard/inspection.schema.json).

### File structure

In the pseudocode, `?` marks an optional key. `JSONValue` is any JSON value, including `null`, and `JSONObject` is a JSON object.

```typescript
Inspection = {
  version: 1
  skipped: string[]           // Filenames skipped because source text was unavailable
  documents: InspectionDocument[]
}

InspectionDocument = {
  file_name: string
  text: string                // Source Markdown shown in the viewer
  text_hash_mismatch?: boolean // Stored as true when text differs from the saved hash
  requests: ExtractionRequest[]
  prediction: JSONObject | null
  has_reference: boolean      // Whether reference data was available, even if empty
  comparison: ComparisonNode | null
}

ExtractionRequest = {
  start: integer              // Start offset in the document text
  end: integer
  extraction: JSONValue       // Structured output with metadata wrappers removed
  evidence: Evidence[]
  reasoning?: string
  metadata?: JSONObject       // Extra saved fields for this request
}

Evidence = {
  path: Path                  // Location in this request's extraction
  anchor: string
  spans: [integer, integer][] // Pairs of offsets into the request text
  confidence?: number
  reference_match?: boolean
}

Path = (string | integer)[]    // Object keys and zero-based array indices

ComparisonNode =
  | { kind: "object", fields: { [name: string]: ComparisonNode } }
  | { kind: "array", items: ComparisonNode[] }
  | { kind: "alternatives", prediction: ComparisonNode, reference: ComparisonNode }
  | ComparisonLeaf

ComparisonLeaf = {
  kind: "leaf"
  value: string | number | boolean | null
  status: "correct" | "missing-prediction" | "missing-reference" | "ungraded"
  prediction_path?: Path
}
```

### Evidence offsets and paths

All offsets count Unicode code points from zero, and end offsets are exclusive. Request offsets are relative to the document text. Add the request’s `start` to both endpoints of an evidence span to get its offsets in the document. An empty `spans` array means the anchor had no source match.

`reference_match` records a request-level reference check for an evidence item. The exporter omits it when the check is unavailable. The viewer checks that request ranges fit within the document and evidence spans fit within their request.

### Prediction and reference

`prediction` holds the saved `structured` object, or `null` when no final prediction was saved. `has_reference: true` includes documents with an empty reference, in which case present prediction values are marked `missing-reference`. If reference data is unavailable, values are `ungraded`. When both the prediction and reference are unavailable, the exporter writes `comparison: null`.

A leaf’s optional `prediction_path` points into the saved prediction. It uses the original array indices after list entries are aligned for display. The viewer checks that the path resolves to the leaf’s value.

### Saved request fields

`reasoning` stores the saved request reasoning when available. `metadata` preserves extra saved fields such as `errors` and `backend_metadata`. For multi-request rows, the exporter reads aligned `*_list` columns at the request’s index and removes the `_list` suffix from the field name.

## Regenerate the dashboard validator

After editing `inspection.schema.json`, run these commands from the repository root with Node.js and npm installed.

```bash
npm install --no-save --no-package-lock @exodus/schemasafe@1.3.0
node scripts/build_inspection_validator.cjs
```

Commit the schema and the regenerated `docs/prediction-dashboard/validate-inspection-schema.mjs` together. The JavaScript tests check that the module records the current schema hash. Update the pseudocode when the file structure changes.
