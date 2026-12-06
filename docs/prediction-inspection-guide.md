# Prediction inspection

[Open the prediction inspector](prediction-inspection/index.html) and choose **Load example** to try it. To review your own run, export its predictions to inspection JSON and open that file in the viewer. The browser reads your file locally.

Choose a document to see its full source Markdown with evidence highlighted across all requests. Select a highlight to inspect the associated value. If several evidence items share the highlight, choose one in **Evidence at this highlight**. Open **Evidence without a source match** to review anchors without highlights.

Use **Record**, **Field**, or **Full** to compare the saved prediction and reference for the selected record, its top-level field, or the whole document. A solid green border means a value is present on both sides. A dashed amber border marks a value missing from the prediction, and a dotted magenta border marks a value missing from the reference. Values are ungraded when the reference is unavailable.

The viewer pairs matching list values regardless of order. Unambiguous compound records can also be paired by their identifying fields, such as a taxon name or a trend's organism group, habitat, and response variable. Values are compared within those records. A value that was dropped from the final prediction may still have an evidence highlight. Hover over a highlight or a detail, or focus it with the keyboard, for help. Press Escape to dismiss a tooltip. Clear **Show tooltips** in the header to turn off all tooltips.

## Export a prediction file

From a `kibad-llm` checkout with its Python dependencies installed, run:

```bash
uv run python -m kibad_llm.inspection predictions.jsonl.gz \
  --texts source-texts.jsonl.gz \
  --output inspection.json
```

Use the original `predict.py` output. Omit `--texts` if it already contains the source Markdown. Otherwise, supply a JSONL archive with one row per filename containing `file_name` and `text`, such as a matching split under `data/processed/faktencheck` in the results repository. Plain and gzip-compressed JSONL both work.

The exporter checks the SHA-256 of the exact source text against the prediction's `text_hash` for the same filename. When an archive is provided, it warns and skips documents without a match. If every document is skipped, it stops with an error. For future runs, set `store_text_in_predictions=true` to retain the exact Markdown together with its predictions.

To include Faktencheck Core references, add `--reference data/interim/faktencheck-db/faktencheck-db-converted_2025-11-05.jsonl --reference-format faktencheck` to use the original database export. For the Wald CSV, add `--reference PATH --reference-format organism-trends`. Faktencheck compares a value within its field. Organism Trends compares the enclosing relation using the full-compound evaluation rule, which ignores `Untergruppe_RoteListen`. A document absent from the positive-only Wald reference has an empty reference.

## How the viewer works

The Python exporter joins saved artifacts and uses the existing evidence matcher to find spans. It writes one JSON file containing the source text once per document, the final prediction, each request's extraction and evidence, and optional reference records. The viewer offsets request-relative evidence into the full document. Markdown is displayed as plain text so highlights line up with that source. The standalone viewer renders the exported data with browser-native HTML, CSS, and JavaScript. Another producer could serve the same inspection JSON format to the viewer.

## Inspection JSON format (v1)

In this pseudocode, `?` marks an optional key. `JSONValue` is any JSON value, including `null`, and `JSONObject` is a JSON object.

```typescript
Inspection = {
  version: 1
  skipped: string[]           // Filenames skipped because no matching source text was found
  documents: InspectionDocument[]
}

InspectionDocument = {
  file_name: string
  text: string                // Exact source Markdown
  requests: ExtractionRequest[]
  prediction: JSONObject | null // Final saved structured result for the document
  reference?: JSONObject      // Reference records for this document
}

ExtractionRequest = {
  start: integer              // Offset into the document text
  end: integer
  extraction: JSONValue       // Structured output with metadata wrappers removed
  evidence: Evidence[]
  reasoning?: string
}

Evidence = {
  path: (string | integer)[]  // Object keys and array indices into extraction
  anchor: string
  spans: [integer, integer][] // Pairs of offsets into the request text
  confidence?: number
  reference_match?: boolean
}
```

All offsets are zero-based, end-exclusive Unicode code points. A request's `start` and `end` locate its text in the document. Each evidence span is relative to that request text. An empty `spans` array means the anchor had no source match.

The prediction and reference use the same object shape for the chosen extraction format. For example, each Organism Trends object can have an `organism_trends` field whose value is an array. Every document has a `prediction` key containing the saved `structured` object, or `null` if no final result was saved. Confidence and saved reasoning are included when available. `reference_match: false` means the comparison ran and found no match. An omitted `reference_match` means no comparison was available for that item. An omitted `reference` means no reference was available for the document. An empty reference object can represent a document with no gold records in a positive-only dataset such as Wald.
