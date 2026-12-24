# Contributing to the Prediction dashboard

The Python exporter in `src/kibad_llm/inspection/` combines saved predictions, source Markdown, and optional references into an inspection file. The browser entry point in `docs/prediction-dashboard/viewer.mjs` loads that file, connects evidence with the comparison, and manages manual assessment.

The [Prediction dashboard guide](prediction-dashboard-docs.md) explains the review workflow, [evidence matching](prediction-dashboard-docs.md#how-evidence-is-matched) and [reference comparisons](prediction-dashboard-docs.md#how-predictions-and-references-are-compared).

## From a saved prediction to a request

The exporter indexes JSONL rows by `file_name`. Each row requires `structured_with_metadata` or `structured_with_metadata_list`. This single-request row is expanded for readability.

```json
{
  "file_name": "pond.pdf",
  "text": "pond\n margin",
  "structured": {"habitat": ["pond margin"]},
  "structured_with_metadata": {
    "habitat": [{"content": "pond margin", "evidence_anchor": "“pond margin”", "confidence": 5}]
  }
}
```

`structured` supplies the final prediction. Unwrapping `structured_with_metadata` gives the same value here. The request covers `[0, 12)`. Its evidence retains the original anchor and confidence, with `spans: [[0, 12]]` and both paths set to `["habitat", 0]`.

- **Multiple requests.** When present, `structured_with_metadata_list` sets the request count. The exporter reads aligned `*_list` columns by index, removes the suffix and rejects mismatched lengths. Supply both offset lists or neither.
- **Extraction.** In each request, the exporter replaces any object containing `content` and at least one other key with its content. Each nonblank `evidence_anchor` on a wrapper yields an evidence item.
- **Other fields.** `character_start` and `character_end` become `start` and `end` (defaulting to the full text). `reasoning_content` becomes `reasoning`. Extra request fields go into `metadata`.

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

`skipped` lists filenames without usable archive text. When the SHA-256 digest of the UTF-8 source differs from the prediction's `text_hash`, the exporter sets `text_hash_mismatch` to `true` and clips offsets beyond the text. Otherwise such offsets fail validation.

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

Every `extraction_path` must resolve in the unwrapped `extraction`, even when `prediction_path` is `null`. A linked path must identify a unique non-null prediction leaf with the same value, path length and field names. Only array indices may change. Several quotes can link to one leaf. The viewer uses that leaf for navigation, field colors and status.

All offsets count Unicode code points from zero, and end offsets are exclusive. Add the request's `start` to both endpoints of an evidence span to get its offsets in the document. An empty `spans` array means the anchor had no source match. The viewer checks that request ranges fit within the document and evidence spans fit within their request.

#### Saved reasoning and request totals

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

`prediction` preserves the full `structured` object, or `null` if absent. By default, `reference` contains only [comparable fields](prediction-dashboard-docs.md#selecting-comparable-fields). Passing `include_full_reference=True` to `prepare_inspection` (`--include-full-reference` on the CLI) stores the record returned by `References.for_document` before field selection. For example, a Wald record still contains only the trend columns loaded from the CSV.

`compare` takes the original prediction and reference and returns the selected reference and the comparison tree. Both export modes use the same tree. The exporter reads field names from concrete `BaseEcosystemStudyFeatures` subclasses in `kibad_llm.schema.types`, including dynamically created models. The only historical override is `faktencheck-core-legacy`.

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

A scalar value or an empty list or object can carry `prediction_path`, `reference_path`, or both. Each path uses the original indices in its own source before list entries were aligned. The viewer checks each path against the value in that source. An empty comparison object may point to a nonempty reference object when none of its fields are comparable.

## Ratings JSON format

The browser downloads one record per rated scalar, including [displayed nulls](prediction-dashboard-docs.md#interpreting-disagreements). The SHA-256 digest identifies the original inspection file bytes.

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
