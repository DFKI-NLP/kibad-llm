# Prediction dashboard

[Open the Prediction dashboard](prediction-dashboard/index.html) and choose **Open inspection JSON** or **Load example** at the top. See [Export a prediction file](#export-a-prediction-file) how to do create the inspection JSON. The browser reads your file locally and displays reviewable documents below the loading controls. The loaded filename and document count appear beside **Document**. If the exporter skipped any documents, their filenames are listed below the loading controls.

Choose a document to see its full source Markdown with evidence highlighted across all requests. Select highlighted text to outline every full evidence span at that position, including overlaps. **Evidence at this highlight** counts the distinct quotes at that position. Each quote's list starts collapsed. Select a quote to show its fields and values. Choosing a different highlight clears the entry selection. Select an entry to mark it in green and jump to the matching saved value. Open **Evidence without a source match** to review anchors without highlights.

The legend above the source text shows the field colors. A field uses the same color across all documents in the open inspection file. A double underline below the highlight marks text covered by two or more distinct evidence quotes. Highlights show one color band per field. At four distinct quotes or more, every combination uses the same blue-gray stripes. To try it, choose **Load example**, select `pond-margin-overlap.pdf`, and click **pond** to see four quotes across three fields.

In **Prediction review**, a predicted value with evidence matched in the source uses its field color as a background. Clear **Show field colors** beside the document selector to remove those backgrounds and use neutral source highlights. Underlines and stripes indicate quote overlap, and value borders indicate comparison status.

Evidence entries show the request's saved confidence as one to five stars. A green check means the linked value is marked **Correct** in **Prediction review**, and a red cross means it is marked **Missing reference**. Ungraded values and evidence without a matching final prediction have no check or cross.

When **Source Markdown** and **Extraction details** are side by side, they share a height and the source text scrolls within its pane.

Open **Request totals** at the bottom of the dashboard to see recorded errors and backend usage. The header shows the error count and total tokens when available. It uses each request's reported token total or the sum of its input and output tokens. If only some requests provide enough information, the header shows how many contributed. The usage table lists all numeric counters separately, including nested counters, with their reporting counts.

Open **Saved reasoning** below both panes to read the reasoning text or summaries stored with the document. For documents with multiple requests, each block shows its original request number.

**Prediction review** shows the saved prediction for the whole document and compares it with the reference when available. Text colors highlight JSON syntax, and long lines scroll horizontally. A solid green border means a value is present on both sides. A dashed amber border marks a value missing from the prediction, and a dotted magenta border marks a value missing from the reference. A neutral gap separates a value's field color from its status border. Values are ungraded when the reference is unavailable.

Choose **Correct**, **Missing prediction**, or **Missing reference** to show just those values and the fields and records that contain them. Select **All** to restore the full comparison. Each document starts on **All**. If an evidence entry jumps to a prediction hidden by the current filter, the view switches to **All** to reveal it.

Select an underlined prediction value to see its evidence below the comparison. The list includes matches from all requests in source order. Selecting an occurrence marks it in green, jumps to its Markdown span, and outlines that whole occurrence. Jump destinations briefly appear as white text on a dark background in either direction. Anchors that the exporter could not locate appear at the end with **No source match**.

A value that was dropped from the final prediction may still have an evidence highlight. Hover over a highlight or a detail, or focus it with the keyboard, for help. Press Escape to dismiss a tooltip. Clear **Show tooltips** beside **Show field colors** to turn off all tooltips.

## Export a prediction file

From a `kibad-llm` checkout with its Python dependencies installed, run:

```bash
uv run python -m kibad_llm.inspection predictions.jsonl.gz \
  --texts source-texts.jsonl.gz \
  --output inspection.json
```

Use the original `predict.py` output. Omit `--texts` if it already contains the source Markdown. Otherwise, supply a JSONL archive with one row per filename containing `file_name` and `text`, such as a matching split under `data/processed/faktencheck` in the results repository. Plain and gzip-compressed JSONL both work.

The exporter prefers embedded text and looks up external source text by filename. If the SHA-256 of the chosen text differs from the saved `text_hash`, the document selector shows **(text mismatch)** beside its filename and **Source Markdown** shows **(text hash mismatch)**. Evidence still uses the saved request boundaries, clipped to fit a shorter source, so highlights can be incomplete when the source has changed. With an archive, the exporter skips documents whose filenames have no usable source text. For future runs, set `store_text_in_predictions=true` to save the Markdown with its predictions.

To include Faktencheck Core references, add `--reference data/interim/faktencheck-db/faktencheck-db-converted_2025-11-05.jsonl --reference-format faktencheck` to use the original database export. For the Wald CSV, add `--reference PATH --reference-format organism-trends`.

## How the viewer works

The Python exporter joins the saved artifacts, finds evidence spans, and builds the comparison tree. It writes one JSON file with the source text, the original prediction, the comparison, and each request's extraction and evidence. The tree includes the reference values shown in the review. The viewer renders and filters the supplied tree and offsets request-relative evidence into the full document. Markdown is displayed as plain text so highlights line up with that source. Another producer could serve the same inspection JSON format to the viewer.

### Prediction and reference matching

The exporter removes the extension from the prediction's `file_name` and looks up the resulting ID in `zotitem_ptr_id` for Faktencheck JSONL or `Key` for the Wald CSV. It writes `has_reference: true` when a reference is available for that document, including when it contains no annotated values. In the positive-only Wald dataset, a document with no matching row counts as having an empty reference, so any predicted values for it are marked **Missing reference**.

The exporter aligns object fields by name and compares leaf values exactly. A `null` leaf counts as absent. The viewer uses a solid green border for **Correct**, a dashed brown border for **Missing prediction**, and a dotted pink border for **Missing reference**. Conflicting values or shapes appear together under the same field with their respective borders.

List entries with equal content pair one-to-one regardless of position. This match ignores object key order and null-valued object fields. For compound records that remain, the exporter tries these identifiers in order.

- `ecosystem_type` uses `term`.
- `taxa` uses `scientific_name`, then `german_name`.
- `organism_trends` uses `Hauptgruppe_RoteListen`, `Lebensraum`, `Antwortvariable`, and `Trend` together, then tries the first three fields.

An identifier must be nonempty and unique on both sides among the remaining entries. Ambiguous records stay separate.

The exported `reference_match` records a request-level reference check. Faktencheck checks for the value within its field. Organism Trends checks the full relation with `Untergruppe_RoteListen` excluded. The viewer's evidence icons use the status of the linked value in the document comparison.

The evidence list for a predicted value matches the field and value in each request's extraction. For a compound record, the enclosing record must also match, ignoring object key order and null-valued fields. Request and prediction lists can have different item orders.

## Inspection JSON format (v2)

The viewer opens the v2 format below. Run the exporter again on the saved predictions to regenerate an older inspection file, including early v2 previews. In this pseudocode, `?` marks an optional key. `JSONValue` is any JSON value, including `null`, and `JSONObject` is a JSON object.

```typescript
Inspection = {
  version: 2
  skipped: string[]           // Filenames skipped because no matching source text was found
  documents: InspectionDocument[]
}

InspectionDocument = {
  file_name: string
  text: string                // Source Markdown shown in the viewer
  text_hash_mismatch?: boolean // Stored as true when text differs from the saved hash
  requests: ExtractionRequest[]
  prediction: JSONObject | null // Final saved structured result for the document
  has_reference: boolean      // Whether reference data was available, even if empty
  comparison: ComparisonNode | null
}

ComparisonNode =
  | { kind: "object", fields: { [name: string]: ComparisonNode } }
  | { kind: "array", items: ComparisonNode[] }
  | { kind: "alternatives", prediction: ComparisonNode, reference: ComparisonNode }
  | ComparisonLeaf

ComparisonLeaf = {
  kind: "leaf"
  value: string | number | boolean | null
  status: "correct" | "missing-prediction" | "missing-reference" | "ungraded"
  prediction_path?: Path       // Original location in the saved prediction
}

ExtractionRequest = {
  start: integer              // Offset into the document text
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

Path = (string | integer)[]    // Object keys and array indices
```

The exporter writes `comparison: null` when both the prediction and reference are unavailable. A leaf is ungraded when the document has no reference or both sides lack a value at that leaf. When present, `prediction_path` points into the original saved prediction and preserves its array index after alignment and filtering.

All offsets are zero-based, end-exclusive Unicode code points. A request's `start` and `end` locate its text in the document. Each evidence span is relative to that request text. An empty `spans` array means the anchor had no source match.

The exporter preserves extra request fields in `metadata`, including `errors`, `backend_metadata`, and any additional fields saved by the extractor. For multi-request rows, it reads each aligned `*_list` column at the request's index and drops the suffix from its key. `metadata` is omitted when a request has no extra fields.

Every document has a `prediction` key containing the saved `structured` object, or `null` if no final result was saved. Its fields follow the extraction format. For example, an Organism Trends prediction can have an `organism_trends` field whose value is an array. Confidence and saved reasoning are included when available. `reference_match: false` means the request-level check ran and found no match. An omitted `reference_match` means no reference check was available for that item.
