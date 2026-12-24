# Prediction dashboard

Review saved predictions alongside their source Markdown and any reference data. The dashboard processes inspection files in your browser. [Open the Prediction dashboard](prediction-dashboard/index.html)

- **Try the example.** Choose **Load example**, then select `pond-survey.pdf` to explore comparison statuses or `pond-margin-overlap.pdf` to see overlapping evidence.
- **Review your own predictions.** Prepare an `inspection.json` file, then open it with **Upload file**. [Export an inspection file](#export-an-inspection-file)
- **Check the method.** See [how evidence is matched](#how-evidence-is-matched) and [how predictions and references are compared](#how-predictions-and-references-are-compared).

## Export an inspection file

From the `kibad-llm` checkout, run the exporter on the JSONL saved by `predict.py`. The prediction file and source archive can be plain or gzip-compressed JSONL.

```bash
uv run python -m kibad_llm.inspection predictions.jsonl.gz \
  --texts source-texts.jsonl.gz \
  --output inspection.json
```

- **Source Markdown.** Embedded text takes precedence. If any row lacks text, supply `--texts` with `file_name` and `text` fields or the export stops. The exporter skips rows without matching text in the archive and writes no file if every row is skipped.
- **Reference data.** To compare values, supply `--reference PATH`, `--reference-format FORMAT` and `--prediction-schema SCHEMA` together. The format determines [how the exporter reads the reference](#matching-documents).
- **Keep the full reference.** By default, the file includes only [comparable reference fields](#selecting-comparable-fields). Add `--include-full-reference` to keep each document's complete record as loaded, including fields outside the comparison. Matching, grades and evidence links stay the same.
- **Prediction schema.** Use the [class name](/src/kibad_llm/schema/types.py) before `.model_json_schema` in the run's schema configuration. For a multi-pass run, choose the class covering all passes.
- **Record matching.** Optionally add `--record-identities JSON` to [choose which fields identify corresponding records](#customizing-record-matching) in a comparison.

Choose whether to include the full reference **before rating**. Ratings identify the inspection file by its SHA-256 digest. If adding fields changes the file, the dashboard cannot load the original ratings against it.

This example compares an Environment extraction with the full Faktencheck database export.

```bash
uv run python -m kibad_llm.inspection predictions.jsonl.gz \
  --texts source-texts.jsonl.gz \
  --reference data/interim/faktencheck-db/faktencheck-db-converted_2025-11-05.jsonl \
  --reference-format faktencheck \
  --prediction-schema EcosystemStudyFeaturesEnvironment \
  --output inspection.json
```

The exporter uses the schema in your current checkout. For Core runs before the addition of `ecosystem_type.description` (including 034 and 035), use `faktencheck-core-legacy`.

| Example prediction                                     | `--reference-format`       | `--prediction-schema`                                |
| ------------------------------------------------------ | -------------------------- | ---------------------------------------------------- |
| Current Core                                           | `faktencheck`              | `EcosystemStudyFeaturesCoreFields`                   |
| Full extraction or all seven subgroups combined        | `faktencheck`              | `EcosystemStudyFeaturesAll`                          |
| Organism Trends on the Wald dataset (runs 036 and 039) | `organism-trends`          | `EcosystemStudyOrganismTrendsV1`                     |
| Ecosystem Service Trends on the Wald dataset (run 653) | `ecosystem-service-trends` | `EcosystemStudyEcosystemServiceTrendsWithoutHabitat` |

For Ecosystem Service Trends, use the processed Wald CSV with `--reference data/interim/ecosystem_services/wald_devset_processed.csv`. The [alignment script](/src/kibad_llm/data_integration/align_ecosystem_service_csv.py) prepares this file from the raw export.

To reproduce a comparison, keep the export command, checkout revision and original inputs together. The [version 1 inspection file](CONTRIBUTING-PREDICTION-DASHBOARD.md#inspection-json-format) stores the results but omits the schema choice, dataset-wide coverage and matching options. Regenerate files made with preview versions.

## Review a document

Choose a file under **Document**. **Source Markdown** highlights matched quotes. If the filename shows **(text mismatch)**, check the [source text and request boundaries](#how-evidence-is-matched) before interpreting missing highlights.

### Trace evidence

1. Select a highlight and expand a quote under **Evidence at this location**. Choose an entry to jump to its linked prediction, if available.
1. Select a predicted value to see its evidence. Choose an occurrence to return to the source. Repeated matches appear in source order with your selection marked.

Both evidence lists show the [model's confidence](USAGE.md#prediction-confidence) in each request's extracted value. Integer scores from 1 to 5 appear as stars (⭐⭐⭐☆☆ means 3). Other scores appear as numbers. Scores stay separate across requests and do not affect matching or grading.

The icon reports the linked final value's comparison status. ✅ means **Correct** and ❌ means **Missing reference**. Ungraded and unlinked entries have no icon.

Under **Field colors**, choose **Dark** (default), **Light** or **None**. **None** uses neutral highlights and underlined predictions. The legend lists fields with matched evidence in every mode.

Overlapping quotes have a double underline, with stripes for four or more distinct quotes. Selection outlines the quotes. With **Show tooltips** enabled, hover or focus a highlight to preview its fields and overlap.

### Compare with a reference

**Prediction review** compares values within [matched fields and records](#how-predictions-and-references-are-compared). Check the source even for a match. The reference itself can be incomplete or wrong.

| Status                 | Meaning                                 | Border |
| ---------------------- | --------------------------------------- | ------ |
| **Correct**            | Both sides agree                        | Solid  |
| **Missing prediction** | Only the reference supplies this value  | Dashed |
| **Missing reference**  | Only the prediction supplies this value | Dotted |
| **Ungraded**           | No comparison applies                   | None   |

Hover or focus a value with **Show tooltips** enabled to see its status. **All** shows the full prediction and comparable reference values. Filters affect only **Prediction review**. Following evidence to a hidden value restores **All**.

Without a reference, all predictions are ungraded and filters stay hidden. The **Ungraded** filter appears when a document has both graded values and non-null ungraded predictions. It excludes `null`.

### Inspect saved request details

**Saved reasoning** shows the reasoning recorded for each model request. **Request totals** counts messages, so one request can contribute several errors. Totals include only requests that reported the relevant data. For tokens, the dashboard uses each request's reported total or sums the first complete pair (input and output, then prompt and completion).

## Assess predictions and references

Open the dashboard over HTTPS or localhost and turn on **Manual assessment**. Judge each value against the source and extraction task. Use 👍 to accept it or 👎 to mark it for correction. Select the same thumb again to clear the rating. Ratings leave the prediction, reference and comparison unchanged.

- A match receives one rating for both sides. [Alternatives](#interpreting-disagreements) appear on separate lines and can be rated independently.
- Thumbs beside an opening bracket or brace rate all values visible inside it under the current filter, including displayed `null` values. Empty lists and objects have no rating targets.
- When all displayed values in a collection have the same rating, it appears on the outermost such collection. Hover or focus an individual value's controls to edit it.

### Save and restore ratings

When browser storage is available, tabs in the same browser on the same dashboard site share a draft for the same inspection file. Edits to different values are independent. For the same value, the last edit wins.

Choose **Download ratings** to save ratings for all documents, especially if local saving fails. Keep the original inspection JSON. To restore ratings, open that exact file, enable **Manual assessment** and choose **Upload ratings**.

The dashboard validates the whole upload and asks before changing or clearing existing ratings. The upload replaces the entire draft, so omitted values become unrated even outside the current view.

## How evidence is matched

The exporter searches for each quote and separately links the extracted value to the final prediction. Check the passage yourself to decide whether it supports that value. Only nonblank quotes appear, so scores saved without quotes are absent.

### Finding the quote in the source

The exporter searches the request's text range or the whole document if no range was saved. It trims whitespace and one pair of common surrounding quotation marks. Matching is case-sensitive and literal, except that any run of whitespace can replace another. Each quote matches all non-overlapping occurrences, even inside words. Different quotes can overlap.

For example, `“pond margin”` matches across a line break. In `pond-survey.pdf`, one saved `pond margin` quote has two possible locations and one confidence score. Unmatched quotes remain under **Evidence without a source match**.

**Text mismatch** means the Markdown differs from the text used for prediction. Highlights can shift or disappear because the exporter reuses the saved ranges, clipping them at the end of the available text. Without a saved text hash, it cannot detect changes.

### Linking a quote to the final prediction

Each request is matched separately. The extracted value must be non-null and equal the final value in the same field. List entries may move, but the [whole record must match](#matching-values-and-records), including fields excluded from grading. [Record identifiers](#customizing-record-matching) apply only to reference comparisons.

| Identical entries in one request and the final prediction | How the quotes link                                       |
| --------------------------------------------------------- | --------------------------------------------------------- |
| Equal counts (e.g. 2 and 2)                               | Pair in occurrence order. Each copy keeps its own quotes. |
| One final copy (e.g. 3 and 1)                             | All quotes link to that copy.                             |
| Any other unequal counts (e.g. 3 and 2)                   | No links. The exporter cannot tell which copies survived. |

Quotes for discarded values or missing predictions remain available without a link.

## How predictions and references are compared

The exporter compares the final saved prediction with the reference for each document. An [evaluation experiment](USAGE.md#evaluation) may use different data, preprocessing or matching rules, so counting dashboard statuses can give different results from published metrics.

### Matching documents

Only prediction rows with source text enter the review. A row without a final prediction can still show **Missing prediction** for reference values. A document found only in the reference contributes no grades.

The exporter joins predictions and source text by exact filename. For the reference it removes the final extension, so `study.1.pdf` matches `study.1`. Repeated IDs in a JSONL file keep the last row.

| Reference                                                  | Document ID      | If the ID is absent                                                                                                                      |
| ---------------------------------------------------------- | ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| Faktencheck JSONL (`faktencheck`)                          | `zotitem_ptr_id` | Reference unavailable. All predictions remain **Ungraded**.                                                                              |
| Wald CSV (`organism-trends` or `ecosystem-service-trends`) | `Key`            | The file lists only documents with annotated trends. Assume no trends and mark predicted values in covered fields **Missing reference**. |

### Selecting comparable fields

Only fields requested by the prediction schema **and** covered by the reference dataset count for pairing and grading. Other prediction fields remain **Ungraded** and retain their evidence. For example, an Environment run can compare `climate` without reporting missing taxa, even when the file includes the full reference.

- **Prediction schema.** The exporter includes fields from every allowed record variant, even those absent from the predictions. Legacy Core covers `habitat`, `biodiversity_level`, `taxa` (scientific name, German name, species group) and `ecosystem_type` (category and term).
- **Faktencheck.** A field counts as covered if its full path occurs in any retained row, even with a `null` value. The corrected Core reference covers `taxa.species_group` but omits both names, so taxa pair by species group and predicted names remain ungraded.
- **Organism Trends.** Each CSV row contributes one record under `organism_trends`, grouped by `Key` in file order. Blank cells are omitted from records. The columns `Hauptgruppe_RoteListen`, `Untergruppe_RoteListen`, `Lebensraum`, `Antwortvariable` and `Trend` all count as covered even if entirely blank.
- **Ecosystem Service Trends.** Each CSV row contributes one relationship under `ecosystem_service_trends`, grouped by `Key` in file order. The [Wald reference](/configs/dataset/references/ecosystem_service_wald.yaml) covers `Themenkomplex`, `ÖSL`, `Biodiv_Facette`, `Einfluss` and `Arten`. Habitat is fixed. Comma-separated species names stay together in one list. A blank `Arten` cell gives an empty list. The dashboard compares species names even though the [F1 evaluation](/configs/experiment/evaluate/ecosystem_service.yaml) ignores them.

### Matching values and records

1. **Pair equal entries first.** Positions in the list can differ. The exporter pairs duplicates in order, once per occurrence. If the prediction lists `forest` twice and the reference once, the first is **Correct** and the second **Missing reference**.
1. **Try the identifiers below in order.** Each group must identify exactly one remaining record on each side. All its fields must match and be nonempty (`false` and `0` count as present). Each pair drops out before the next attempt.
1. **Compare fields within pairs.** Unpaired records stay separate, even if some values coincide. The dashboard keeps prediction order and appends unmatched reference entries.

| List                       | First try                                                                      | Then try                             |
| -------------------------- | ------------------------------------------------------------------------------ | ------------------------------------ |
| `ecosystem_type`           | `term`                                                                         | No further match                     |
| `taxa`                     | `scientific_name`                                                              | `german_name`                        |
| `organism_trends`          | `Hauptgruppe_RoteListen`, `Lebensraum`, `Antwortvariable` and `Trend` together | The same combination without `Trend` |
| `ecosystem_service_trends` | `ÖSL`, `Biodiv_Facette` and `Einfluss` together                                | `ÖSL` and `Biodiv_Facette` together  |
| Other lists                | Equal entries only                                                             | No further match                     |

Text must match exactly, including case and spaces. Booleans differ from numbers. Whole-record equality ignores field order and fields set to `null`, but preserves the order of lists inside the record.

For example, if two predicted taxa still share the same German name as one reference taxon after matching scientific names, all three stay separate. Even the shared name gets a missing status on each side.

### Interpreting disagreements

For a comparable field such as a trend or start year, two different non-null scalar values appear as alternatives, prediction first. Two trend records can pair by organism group, habitat and response variable alone. Those three fields are **Correct** even if the trend differs.

| Prediction       | Reference        | What you see and can rate                                                                          |
| ---------------- | ---------------- | -------------------------------------------------------------------------------------------------- |
| `decline`        | `increase`       | `decline` is **Missing reference** and `increase` is **Missing prediction**. Rate each separately. |
| `null` or absent | `1991`           | Only `1991`, marked **Missing prediction**.                                                        |
| `1991`           | `null` or absent | Only `1991`, marked **Missing reference**.                                                         |
| `null`           | `null`           | One ungraded `null` in **All**, with a single rating for both sides.                               |

An explicit `null` opposite an absent field also appears in **All**, with a rating for the side that supplied it. You cannot follow evidence from a `null` value.

### Example

Choose **Load example** and select `pond-survey.pdf`. This example assumes the dataset covers all fields shown, even where this document lacks a reference value.

- **Habitat.** The prediction lists only `pond margin`. The reference lists `open water` first. The dashboard marks `pond margin` **Correct** and `open water` **Missing prediction**.
- **Taxa.** The records pair by their German name, `Wasserkäfer`. Only the prediction includes `insects`, so it is **Missing reference**. If the entire dataset omitted `taxa.species_group`, it would be **Ungraded**.
- **Ecosystem type.** Follow the quote for `pond`. The word appears in the source but gets ❌ because the reference lacks that term.

### Customizing record matching

Use `--record-identities` to replace the identifiers for specific lists. Each inner array groups fields that must match together. Equal entries still pair first. Omitted lists keep their defaults.

For example, with `EcosystemStudyFeaturesAll` and the full Faktencheck export, add this option.

```bash
--record-identities '{"conservation_area":[["name"]],"ecosystem_service":[["category","term"],["term"]]}'
```

This pairs conservation areas by name to expose disagreements about `success`. For ecosystem services it tries category and term together, then term alone.

- Use `'{"taxa":[["scientific_name"]]}'` to remove the German name fallback.
- Use `'{"taxa":[]}'` to pair only taxa equal on all [comparable fields](#selecting-comparable-fields).

Each group must contain at least one field. Fields must be distinct within a group and covered by both schema and dataset. Defaults skip unavailable identifiers. An explicit rule using `taxa.scientific_name` with the corrected Core file fails. Overrides can change pairings and grades while leaving field coverage and evidence links unchanged.
