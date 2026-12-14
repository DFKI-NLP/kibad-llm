# Prediction dashboard

Review saved predictions alongside their source Markdown and any reference data. The dashboard processes inspection files in your browser. [Open the Prediction dashboard](prediction-dashboard/index.html)

- **Try the example.** Choose **Load example**, then select `pond-survey.pdf` to explore comparison statuses or `pond-margin-overlap.pdf` to see overlapping evidence.
- **Review your own predictions.** Prepare an `inspection.json` file, then open it with **Upload file**. [Export an inspection file](#export-an-inspection-file)

## Export an inspection file

From the `kibad-llm` checkout, run the exporter on the JSONL saved by `predict.py`. The prediction file and source archive can be plain or gzip-compressed JSONL.

```bash
uv run python -m kibad_llm.inspection predictions.jsonl.gz \
  --texts source-texts.jsonl.gz \
  --output inspection.json
```

- **Source Markdown.** Omit `--texts` if the predictions already contain the source Markdown. Otherwise, supply a JSONL archive with `file_name` and `text` fields. The exporter looks up missing source text by filename and lists predictions without usable source text as skipped.
- **Reference data.** Supply both `--reference PATH` and `--reference-format FORMAT` to enable comparisons. Use `faktencheck-core` to compare only Core fields from a Faktencheck JSONL file, or `organism-trends` for the Wald CSV.

The dashboard expects a version 1 inspection JSON. To update a file made with a preview version, regenerate it from the saved predictions and source text. [Inspection JSON format](CONTRIBUTING-PREDICTION-DASHBOARD.md#inspection-json-format)

## Review a document

Choose a file under **Document**. **Source Markdown** shows the full text with matched evidence highlighted. **(text mismatch)** beside the filename means the available Markdown differs from the text used to make the prediction, so some highlights may be incomplete.

### Trace evidence

1. Select a source highlight and expand a quote under **Evidence at this selection**. Choose an entry to jump to its saved value in **Prediction review** when available.
1. Select a predicted value to see its saved evidence, then choose an occurrence to jump back to the source.

Both evidence lists show confidence on a five-star scale. For example, ⭐⭐⭐☆☆ means 3 out of 5. Scores outside the 1–5 scale appear as numbers. A ✅ means the predicted value matches the reference, and a ❌ means the value is missing from the reference. Ungraded values have no comparison icon.

Quotes marked **No source match** also appear under **Evidence without a source match**.

Under **Field colors**, choose **Light** for light fills with dark text, **Dark** (the default) for dark fills with white text, or **None** for neutral source highlights and underlined prediction values. The **Source Markdown** legend lists fields with matched evidence in all three modes.

Overlapping quotes have a double underline, with stripes for four or more distinct quotes. Selecting evidence outlines the selected quotes in place of their underlines. With **Show tooltips** enabled, hover or focus a highlight to preview its linked fields and any overlap.

### Compare with a reference

In **Prediction review**, use the status buttons to filter values. The buttons and their values share the same border styles.

- **Correct** values appear in both the prediction and the reference and have solid borders.
- **Missing prediction** values appear only in the reference and have dashed borders.
- **Missing reference** values appear only in the prediction and have dotted borders.

With **Show tooltips** enabled, hover or focus a bordered value to see its status. When a document has no reference, its values are ungraded.

### Inspect saved request details

Open **Request totals** to see saved errors, token usage, and how many requests reported each total. Open **Saved reasoning** to see the reasoning saved with individual requests. These panels appear when the corresponding data is available.

## Assess predictions and references

Open the dashboard over HTTPS or localhost and turn on **Manual assessment**. In **Prediction review**, use 👍 to accept a value or 👎 to mark it as needing correction. The thumbs appear at the end of the line, after any comma. Judge each value against the source document and the extraction task. Select the same thumb again to clear the rating.

A value shared by the prediction and reference receives one rating for both. When the two values differ, the alternatives appear on separate lines in assessment mode.

The thumbs next to an opening bracket or brace rate the scalar values displayed inside it under the current comparison filter. When all displayed values in a collection share a rating, the dashboard shows it at the highest matching collection. Hover or focus a child's controls to edit its rating. Ratings cover existing values only, so empty lists and objects have zero rating targets.

### Save and restore ratings

The browser saves a local draft when browser storage is available. Tabs in the same browser that open the same inspection share ratings. Edits to different values are saved independently. For the same value, the last edit wins.

To keep a portable copy, choose **Download ratings** under **Manual assessment JSON**. The download includes ratings for every document in the inspection.

Keep the original inspection JSON alongside the ratings. To restore a download, open that exact file with **Upload file**, enable **Manual assessment**, then choose **Upload ratings**.

The dashboard validates the whole upload before replacing the draft for the entire inspection. Values omitted from the upload become unrated, including values outside the current view. The dashboard asks for confirmation if the upload would change or clear any current ratings.
