# Prediction dashboard

[Open the Prediction dashboard](prediction-dashboard/index.html). Choose **Load example** to try it or **Upload file** to review your own export. The browser reads the file locally.

## Review a document

1. Choose a file under **Document**. **Source Markdown** shows the full text with matched evidence highlighted. **(text mismatch)** means the source differs from the text used to make the prediction, so some highlights may be incomplete.
1. Select a highlight and expand a quote to see its linked values. Select an entry to jump to its saved value in **Prediction review** when available. Select a prediction value to list its evidence and jump back to a source occurrence. **Evidence without a source match** lists unmatched quotes.
1. With a reference, use **Correct**, **Missing prediction**, and **Missing reference** to filter the comparison. The filter buttons and their values share solid, dashed, and dotted borders, respectively. Values are ungraded when the reference is unavailable.

Under **Field colors**, choose **Light** for light fills with dark text, **Dark** (the default) for dark fills with white text, or **None** for neutral source highlights and underlined prediction values. The **Source Markdown** legend lists every field with matched evidence in all three modes. Overlapping quotes in **Source Markdown** have a double underline, with stripes for four or more distinct quotes. When you select evidence, outlines replace the underlines across the selected quotes. Select `pond-margin-overlap.pdf` in the example to see the overlap.

With **Show tooltips** enabled, hover or focus a source highlight to preview its linked fields and any overlap. Comparison values with a border have a tooltip that names their status. Evidence entries show saved confidence, comparison status, and missing source matches directly in the list. **Request totals** and **Saved reasoning** show available usage, errors, and reasoning for the document.

## Assess predictions and references

Turn on **Manual assessment** next to **Show tooltips**. In **Prediction review**, use 👍 to accept a value or 👎 to mark it as needing correction. The thumbs appear at the end of the line, after any comma. Judge each value against the source document and the extraction task. Select the same thumb again to clear the rating. A value shared by the prediction and reference receives one rating for both. When the two values differ, the alternatives appear on separate lines in assessment mode.

The thumbs next to an opening bracket or brace rate the displayed scalar values inside it under the current comparison filter. Empty lists and objects have zero rating targets. A shared rating is shown at the highest object or list where all displayed rating targets share that rating. Hover or focus the controls for a child to edit it directly.

Manual assessment currently covers the values shown. Completeness, such as whether a collection should contain additional items or fields, is outside its scope.

Choose **Download ratings** under **Manual assessment JSON** to export ratings across all documents in the loaded inspection. Keep that inspection JSON with your ratings file. To restore the ratings, open the same inspection file and choose **Upload ratings**.

An upload replaces the draft for the entire inspection, including documents and values outside the current view. Values omitted from the upload become unrated. The dashboard asks for confirmation if the upload would change or clear any current ratings. It validates the whole file before applying a replacement and saves the result as the browser draft.

## Export a prediction file

From a `kibad-llm` checkout with its Python dependencies installed, run:

```bash
uv run python -m kibad_llm.inspection predictions.jsonl.gz \
  --texts source-texts.jsonl.gz \
  --output inspection.json
```

Use the saved `predict.py` output. Omit `--texts` if it already contains the source Markdown. Otherwise, supply a JSONL archive with `file_name` and `text` fields. Plain and gzip-compressed JSONL both work. When an archive is supplied, the exporter lists predictions without usable source text as skipped.

To compare with a reference, add `--reference PATH --reference-format faktencheck` for the Faktencheck Core JSONL or `--reference PATH --reference-format organism-trends` for the Wald CSV.

The viewer validates version 1 files against the [inspection JSON Schema](prediction-dashboard/inspection.schema.json). Re-export from the original predictions and source text to update a preview file. For the file structure and field meanings, see [Inspection JSON format](CONTRIBUTING-PREDICTION-DASHBOARD.md#inspection-json-format).
