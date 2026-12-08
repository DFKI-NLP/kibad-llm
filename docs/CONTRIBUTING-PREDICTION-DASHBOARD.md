# Contributing to the Prediction dashboard

For export and review instructions, see the [Prediction dashboard guide](prediction-dashboard-docs.md).

## Inspection JSON format

The inspection JSON Schema defines the data contract between the exporter and the dashboard. Declare every field of the inspection export that the dashboard uses in the schema, including optional and nested fields. For open-ended data such as extraction records and backend usage counters, document the shape and how the dashboard reads it. [Inspection JSON Schema](prediction-dashboard/inspection.schema.json)

The version 1 format stores source Markdown, final predictions, optional reference records, and per-request evidence for each document.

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
  reference: JSONObject | null
  comparison: ComparisonNode | null
}

ExtractionRequest = {
  start: integer              // Start offset in the document text
  end: integer
  extraction: JSONValue       // Structured output with metadata wrappers removed
  evidence: Evidence[]
  reasoning?: string
  metadata?: RequestMetadata
}

Evidence = {
  path: Path                  // Location in this request's extraction
  anchor: string
  spans: [integer, integer][] // Pairs of offsets into the request text
  confidence?: number
  reference_match?: boolean
}

Path = (string | integer)[]    // Object keys and zero-based array indices

ComparisonNode = (
  | { kind: "object", fields: { [name: string]: ComparisonNode } }
  | { kind: "array", items: ComparisonNode[] }
  | { kind: "alternatives", prediction: ComparisonNode, reference: ComparisonNode }
  | ComparisonLeaf
) & {
  prediction_path?: Path      // Original path in the prediction
  reference_path?: Path       // Original path in the reference
}

ComparisonLeaf = {
  kind: "leaf"
  value: string | number | boolean | null
  status: "correct" | "missing-prediction" | "missing-reference" | "ungraded"
}
```

### Evidence offsets and paths

All offsets count Unicode code points from zero, and end offsets are exclusive. Request offsets are relative to the document text. Add the request’s `start` to both endpoints of an evidence span to get its offsets in the document. An empty `spans` array means the anchor had no source match.

`reference_match` records a request-level reference check for an evidence item. The exporter omits it when the check is unavailable. The viewer checks that request ranges fit within the document and evidence spans fit within their request.

### Prediction and reference

`prediction` holds the saved `structured` object, or `null` when no final prediction was saved. `reference` holds the reference records loaded for the document, or `null` when unavailable. An empty reference is represented as `{}`, and present prediction values are marked `missing-reference`. If reference data is unavailable, values are `ungraded`. When both sources are unavailable, the exporter writes `comparison: null`.

A scalar value or an empty list or object can carry `prediction_path`, `reference_path`, or both. Each path uses the original indices in its own source before list entries were aligned. The viewer checks each path against the value in that source.

### Saved request fields

`reasoning` stores the saved request reasoning when available. `metadata` preserves extra saved fields and allows additional keys. For multi-request rows, the exporter reads aligned `*_list` columns at the request’s index and removes the `_list` suffix from the field name.

The pseudocode below shows the forms used by **Request totals**. The schema also accepts other JSON values at these optional keys.

```typescript
RequestMetadata = {
  errors?: JSONValue[]         // Each nonblank string counts as an error
  error?: string | null        // Legacy single error report
  backend_metadata?: {
    usage?: {
      total_tokens?: number
      input_tokens?: number
      output_tokens?: number
      prompt_tokens?: number
      completion_tokens?: number
      [name: string]: JSONValue // Backend-specific counters
    }
    [name: string]: JSONValue
  } | null
  [name: string]: JSONValue
}
```

## Ratings JSON format

The browser downloads one record per rated scalar value across the loaded inspection. The SHA-256 digest identifies the original inspection file bytes. The `targets` object contains one or both of the keys `prediction` and `reference`. A match uses both keys. Each path is relative to the document’s corresponding source. Omitted values are unrated. A bulk action updates the records for the displayed scalar values it covers. Empty collections contribute zero ratings, and completeness is outside the scope of manual assessment.

```typescript
Ratings = {
  version: 1
  inspection_sha256: string
  ratings: {
    file_name: string
    targets: { prediction?: Path, reference?: Path }  // At least one key is required
    rating: "accepted" | "needs-correction"
  }[]
}
```

An upload must match the SHA-256 of the loaded inspection file. Each record must identify one rateable value by its document and complete set of targets, and each value may appear once. After validation, the uploaded ratings replace the draft for the whole inspection.

## Regenerate the dashboard validator

After editing `inspection.schema.json`, run these commands from the repository root with Node.js and npm installed.

```bash
npm install --no-save --no-package-lock @exodus/schemasafe@1.3.0
node scripts/build_inspection_validator.cjs
```

Commit the schema and the regenerated `docs/prediction-dashboard/validate-inspection-schema.mjs` together. The JavaScript tests check that the module records the current schema hash. Update the pseudocode when the file structure changes.
