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
- **Reference data.** To compare values, supply `--reference PATH`, `--reference-format FORMAT` and `--prediction-schema SCHEMA` together. The format determines [how the exporter reads the reference](#matching-documents).
- **Prediction schema.** Use the exact class name from [`kibad_llm.schema.types`](/src/kibad_llm/schema/types.py) for the final document prediction. For example, if the run's `_target_` is `kibad_llm.schema.types.EcosystemStudyFeaturesEnvironment.model_json_schema`, pass `EcosystemStudyFeaturesEnvironment`. For a multi-pass run, choose the class covering all passes.
- **Record matching.** Optionally add `--record-identities JSON` to [choose which fields identify corresponding records](#customizing-record-matching) in a comparison.

This example compares an Environment extraction with the full Faktencheck database export.

```bash
uv run python -m kibad_llm.inspection predictions.jsonl.gz \
  --texts source-texts.jsonl.gz \
  --reference data/interim/faktencheck-db/faktencheck-db-converted_2025-11-05.jsonl \
  --reference-format faktencheck \
  --prediction-schema EcosystemStudyFeaturesEnvironment \
  --output inspection.json
```

The exporter uses the class definition in your current checkout. For Core runs before the addition of `ecosystem_type.description` (including 034 and 035), use `faktencheck-core-legacy` to preserve the original fields.

| Example prediction                                     | `--reference-format` | `--prediction-schema`              |
| ------------------------------------------------------ | -------------------- | ---------------------------------- |
| Current Core                                           | `faktencheck`        | `EcosystemStudyFeaturesCoreFields` |
| Full extraction or all seven subgroups combined        | `faktencheck`        | `EcosystemStudyFeaturesAll`        |
| Organism Trends on the Wald dataset (runs 036 and 039) | `organism-trends`    | `EcosystemStudyOrganismTrendsV1`   |

The dashboard expects a version 1 inspection JSON. To update a file made with a preview version, regenerate it from the saved predictions and source text. [Inspection JSON format](CONTRIBUTING-PREDICTION-DASHBOARD.md#inspection-json-format)

## Review a document

Choose a file under **Document**. **Source Markdown** shows the full text with matched evidence highlighted. **(text mismatch)** beside the filename means the available Markdown differs from the text used to make the prediction, so some highlights may be incomplete.

### Trace evidence

1. Select a source highlight and expand a quote under **Evidence at this selection**. Choose an entry to jump to its saved value in **Prediction review** when available.
1. Select a predicted value to see its saved evidence, then choose an occurrence to jump back to the source. If a quote appears more than once, the dashboard lists each occurrence in source order and marks the one you selected.

Both evidence lists show confidence on a five-star scale. For example, ⭐⭐⭐☆☆ means 3 out of 5. Scores outside the 1–5 scale appear as numbers. A ✅ means the predicted value matches the reference, and a ❌ means the value is missing from the reference. Ungraded values have no comparison icon.

Quotes marked **No source match** also appear under **Evidence without a source match**.

Under **Field colors**, choose **Light** for light fills with dark text, **Dark** (the default) for dark fills with white text, or **None** for neutral source highlights and underlined prediction values. The **Source Markdown** legend lists fields with matched evidence in all three modes.

Overlapping quotes have a double underline, with stripes for four or more distinct quotes. Selecting evidence outlines the selected quotes in place of their underlines. With **Show tooltips** enabled, hover or focus a highlight to preview its linked fields and any overlap.

### Compare with a reference

Each status tells you whether a value occurs in the final prediction, the reference or both. A value can be marked **Missing reference** even when its quote appears in the source. See [How predictions and references are compared](#how-predictions-and-references-are-compared) for the matching rules and an example.

In **Prediction review**, **All** shows the full prediction and the comparable reference values. The other buttons show only values with the selected status.

- **Correct** values appear in both the prediction and the reference and have solid borders.
- **Missing prediction** values appear only in the reference and have dashed borders.
- **Missing reference** values appear only in the prediction and have dotted borders.
- **Ungraded** predictions have no comparison border. This filter appears when a document contains both graded values and non-null ungraded predictions. You can still follow their evidence and rate them manually.

With **Show tooltips** enabled, hover or focus a value to see its status. When a document has no reference, all its predictions are ungraded and the filters stay hidden.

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

## How predictions and references are compared

**Prediction review** combines the final prediction and the reference for each document into one view. The exporter pairs corresponding records and compares their fields individually. **Correct** means the two sides agree. Since the reference itself can be incomplete or incorrect, check the source when assessing either side.

An [evaluation experiment](USAGE.md#evaluation) may use different reference data, fields, preprocessing or matching rules. Counting dashboard statuses can therefore give different results from the reported metrics.

### Matching documents

The exporter removes the final extension from the prediction's filename and looks up the resulting ID in the reference. For example, `study.1.pdf` matches `study.1`.

| Reference format  | ID field         | When the ID is absent                                                                                                                                          |
| ----------------- | ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `faktencheck`     | `zotitem_ptr_id` | The reference is unavailable. Predicted values remain ungraded.                                                                                                |
| `organism-trends` | `Key`            | The Wald CSV lists only documents with annotated trends. The exporter treats the reference as empty and marks non-null predicted values **Missing reference**. |

### Selecting comparable fields

The exporter compares fields requested by the prediction schema and annotated by the reference dataset. It omits unrelated reference fields. For example, an Environment run can match `climate` in the full Faktencheck export without reporting missing taxa.

For Faktencheck, a key appearing anywhere in the JSONL file counts as annotated, even if its value is `null`. This applies to nested keys too. The corrected Core file contains `taxa.species_group` but omits both taxon names. The exporter pairs records by the covered fields and leaves predicted names ungraded. A missing value for a covered field in an individual document still counts as a disagreement. For Organism Trends, the five selected CSV columns determine coverage even if a column is entirely blank.

### Matching values and records

Within each list, the exporter first pairs equal entries regardless of their positions. It ignores field order and fields set to `null` when matching whole records. It pairs duplicates in order, once per occurrence. If the prediction lists `forest` twice and the reference lists it once, the first occurrence is **Correct** and the second is **Missing reference**.

For unpaired records, the exporter tries the identifying fields below in order by default. At each step, all required values must be present and nonempty. Their combination must identify exactly one remaining record on each side.

| List              | First try                                                                      | Then try                             |
| ----------------- | ------------------------------------------------------------------------------ | ------------------------------------ |
| `ecosystem_type`  | `term`                                                                         | No further match                     |
| `taxa`            | `scientific_name`                                                              | `german_name`                        |
| `organism_trends` | `Hauptgruppe_RoteListen`, `Lebensraum`, `Antwortvariable` and `Trend` together | The same combination without `Trend` |

Records that remain ambiguous appear separately. The dashboard keeps the prediction order and appends unmatched reference entries.

### Customizing record matching

Use `--record-identities` with a JSON object to replace the rules for specific lists. Each inner array groups fields that must match together. The exporter tries the groups in order after pairing equal entries. Lists you omit keep their defaults.

For example, add this option to a comparison of `EcosystemStudyFeaturesAll` with the full Faktencheck export.

```bash
--record-identities '{"conservation_area":[["name"]],"ecosystem_service":[["category","term"],["term"]]}'
```

This pairs conservation areas by name, so you can see disagreements about `success` side by side. For ecosystem services, it tries category and term together, then term alone for the remaining records.

- Use `'{"taxa":[["scientific_name"]]}'` to remove the German name fallback.
- Use `'{"taxa":[]}'` to pair only taxa that agree on all [comparable fields](#selecting-comparable-fields).

Every field you specify must appear in both the prediction schema and the reference dataset. For example, the corrected Core file omits `taxa.scientific_name`, so the exporter rejects an explicit rule using that field. The default rules skip unavailable fields automatically. Changing the rules leaves the fields being graded and the links from evidence to predictions unchanged.

### Interpreting disagreements

When a field has different values on the two sides, the dashboard shows both alternatives, prediction first.

For example, suppose two paired records agree on the organism group, habitat and response variable, but the prediction says `decline` and the reference says `increase`. The three shared values are **Correct**. The trend appears as `"decline" | "increase"`, with `decline` marked **Missing reference** and `increase` marked **Missing prediction**.

### Example

Choose **Load example** and select `pond-survey.pdf`.

- **Habitat.** The prediction lists `pond margin`. The reference lists `open water` followed by `pond margin`. The dashboard marks `pond margin` **Correct** despite its different position and `open water` **Missing prediction**.
- **Taxa.** The records match by their German name, `Wasserkäfer`. Only the prediction includes the species group `insects`, so that value is marked **Missing reference**.
- **Ecosystem type.** Select `pond` and follow its quote. The word appears in the source. The quote shows ❌ because the reference has no corresponding ecosystem term.
