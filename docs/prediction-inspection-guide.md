# Prediction inspection

[Open the prediction inspector](prediction-inspection/index.html) and choose **Load example** to try it. To review your own run, export its predictions to inspection JSON and open that file in the viewer. The browser reads your file locally.

Choose a document and, for chunked predictions, a request. The source pane shows the Markdown sent to that request with evidence highlighted by field. The **Prediction** section shows the document's final saved result independently of the selected request. Select a highlight or choose an evidence item to see its confidence, enclosing extraction record, and corresponding reference field when available. With multiple requests, the details can also show the corresponding field from the final prediction. The evidence list also includes anchors that could not be located in the source. Saved reasoning appears with the selected request. Hover over an item in **Extraction details** or focus it with the keyboard to read its tooltip. Press Escape to dismiss it.

## Export a prediction file

From a `kibad-llm` checkout with its Python dependencies installed, run:

```bash
uv run python -m kibad_llm.inspection predictions.jsonl.gz \
  --texts source-texts.jsonl.gz \
  --output inspection.json
```

Use the original `predict.py` output. Omit `--texts` if it already contains the source Markdown. Otherwise, supply a JSONL archive with one row per filename containing `file_name` and `text`, such as a matching split under `data/processed/faktencheck` in the results repository. Plain and gzip-compressed JSONL both work.

The exporter checks the SHA-256 of the exact source text against the prediction's `text_hash` for the same filename. When an archive is provided, it warns and skips documents without a match. If every document is skipped, it stops with an error. For future runs, set `store_text_in_predictions=true` to retain the exact Markdown together with its predictions.

To include references, add `--reference PATH --reference-format faktencheck` for the Faktencheck Core JSONL or `--reference PATH --reference-format organism-trends` for the Wald CSV. Faktencheck compares a value within its field. Organism Trends compares the enclosing relation using the full-compound evaluation rule, which ignores `Untergruppe_RoteListen`. A document absent from the positive-only Wald reference has an empty reference.

## How the viewer works

The Python exporter joins saved artifacts and uses the existing evidence matcher to find spans. It writes one JSON file containing the source text once per document, the final prediction, each request's extraction and evidence, and optional reference records. Markdown is displayed as plain text so highlights line up with that source. The standalone viewer renders the exported data with browser-native HTML, CSS, and JavaScript. Another producer could serve the same inspection JSON format to the viewer.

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
