# Contributing to the Prediction dashboard

The Python exporter in `src/kibad_llm/inspection/` combines saved predictions, source Markdown, and optional references into an inspection file. The browser entry point in `docs/prediction-dashboard/viewer.mjs` loads that file, connects evidence with the comparison, and manages manual assessment.

For export and review instructions, see the [Prediction dashboard guide](prediction-dashboard-docs.md).

## Inspection JSON format

The exporter and viewer use the version 1 inspection format. The viewer validates the file against the schema and checks that request ranges and comparison paths agree with the document data. [Inspection JSON Schema](prediction-dashboard/inspection.schema.json)

In the pseudocode, `?` marks an optional key. `JSONValue` is any JSON value, including `null`, and `JSONObject` is a JSON object.

### Documents

```typescript
Inspection = {
  version: 1
  skipped: string[]
  documents: InspectionDocument[]
}

InspectionDocument = {
  file_name: string
  text: string
  text_hash_mismatch?: boolean
  requests: ExtractionRequest[]
  prediction: JSONObject | null
  reference: JSONObject | null
  comparison: ComparisonNode | null
}
```

`skipped` lists filenames without usable source text. For each included document, `text` holds the source Markdown shown in the viewer. The exporter sets `text_hash_mismatch` to `true` when the hash of that text differs from the hash saved with the prediction.

### Requests and evidence

```typescript
ExtractionRequest = {
  start: integer              // Offsets into the document text
  end: integer
  extraction: JSONValue
  evidence: Evidence[]
  reasoning?: string
  metadata?: RequestMetadata
}

Evidence = {
  extraction_path: Path       // Location in this request's extraction
  prediction_path: Path | null // Location in the document prediction, if linked
  anchor: string
  spans: [integer, integer][] // Offsets into the request text
  confidence?: number
}

Path = (string | integer)[]   // Object keys and zero-based array indices
```

`extraction` holds the request's structured output with metadata wrappers removed. Each non-null `prediction_path` on an evidence item must identify exactly one non-null prediction leaf in the document's comparison. Several evidence items can link to the same leaf. The viewer uses the same lookup for upload validation, navigation in both directions, field colors and comparison status.

The exporter matches whole list entries by content, preserving occurrence order for duplicates. When aggregation collapses several entries into one, all their quotes link to that entry. A missing prediction, a discarded entry or an ambiguous match leaves `prediction_path` set to `null`. The quote remains available in the source.

All offsets count Unicode code points from zero, and end offsets are exclusive. Add the request's `start` to both endpoints of an evidence span to get its offsets in the document. An empty `spans` array means the anchor had no source match. The viewer checks that request ranges fit within the document and evidence spans fit within their request.

#### Saved reasoning and request totals

`reasoning` stores the saved request reasoning when available. `metadata` preserves extra saved fields and allows additional keys. For multi-request rows, the exporter reads aligned `*_list` columns at the request's index and removes the `_list` suffix from the field name.

The pseudocode shows the forms used by **Request totals**. The schema also accepts other JSON values at these optional keys.

```typescript
RequestMetadata = {
  errors?: JSONValue[]
  error?: string | null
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

- **Errors.** An `errors` array counts as a report, including an empty array. Each nonblank string in it counts as an error. If `errors` is missing or has another type, the viewer uses a string or `null` in the legacy `error` field as a report. A nonblank legacy string counts as one error. A request without either form contributes no report.
- **Usage.** The viewer sums finite numbers by path in the `backend_metadata.usage` object, including in nested objects and arrays. The token total for a request uses the first available of `total_tokens`, the sum of `input_tokens` and `output_tokens`, and the sum of `prompt_tokens` and `completion_tokens`. Each option requires finite numbers for all of its counters. Missing or non-object usage contributes no counters.

### Prediction, reference, and comparison

For the matching rules and a worked example, see [How predictions and references are compared](prediction-dashboard-docs.md#how-predictions-and-references-are-compared).

`prediction` holds the complete saved `structured` object, or `null` when no final prediction was saved. `reference` holds the document's reference records restricted to the [comparable fields](prediction-dashboard-docs.md#selecting-comparable-fields). List alignment uses those same fields on both sides. The exporter keeps the original prediction indices and marks non-null predictions outside the comparison `ungraded`, so their evidence and ratings remain available.

An empty reference is `{}` and marks non-null predictions in covered fields as `missing-reference`. An unavailable reference is `null` and leaves all predicted values `ungraded`. When both sources are unavailable, the exporter writes `comparison: null`.

```typescript
ComparisonNode = (
  | { kind: "object", fields: { [name: string]: ComparisonNode } }
  | { kind: "array", items: ComparisonNode[] }
  | { kind: "alternatives", prediction: ComparisonNode, reference: ComparisonNode }
  | ComparisonLeaf
) & {
  prediction_path?: Path
  reference_path?: Path
}

ComparisonLeaf = {
  kind: "leaf"
  value: string | number | boolean | null
  status: "correct" | "missing-prediction" | "missing-reference" | "ungraded"
}
```

A scalar value or an empty list or object can carry `prediction_path`, `reference_path`, or both. Each path uses the original indices in its own source before list entries were aligned. The viewer checks each path against the value in that source.

## Ratings JSON format

The browser downloads one record per rated scalar value across the loaded inspection. The SHA-256 digest identifies the original inspection file bytes.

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

`targets` holds one path per side on which the value appears. A match uses both paths. Each path is relative to the document's original prediction or reference, as stored in the comparison tree. A bulk rating writes one record for each displayed scalar value it covers.

An upload must match the SHA-256 of the loaded inspection file. Each record must identify one rateable value by its document and complete set of targets, and each value may appear once. After validation, the uploaded ratings replace the draft for the whole inspection.

## Regenerate the dashboard validator

When changing the inspection format, update the schema and this reference. Declare every field the viewer reads, including optional and nested fields. Document the expected shape and handling of open-ended fields such as extraction records and usage counters.

After editing `inspection.schema.json`, run these commands from the repository root with Node.js and npm installed.

```bash
npm install --no-save --no-package-lock @exodus/schemasafe@1.3.0
node scripts/build_inspection_validator.cjs
```

Commit the schema and the regenerated `docs/prediction-dashboard/validate-inspection-schema.mjs` together. The JavaScript tests check that the module records the current schema hash.

## Run the dashboard tests

From the repository root, run the Python exporter tests and the JavaScript viewer tests.

```bash
uv run --group cicd pytest tests/unit/inspection
node --test tests/unit/prediction_dashboard/js/*.test.mjs
```
