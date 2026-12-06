# Prediction inspection

[Open the prediction inspector](prediction-inspection/index.html) and choose **Load example** to try it. To review your own run, export its predictions to inspection JSON and open that file in the viewer. The browser reads your file locally.

Choose a document and, for chunked predictions, a request. The source pane shows the Markdown sent to that request with evidence highlighted by field. Select a highlight or choose an evidence item to see its confidence, enclosing extraction record, and corresponding aggregate and reference fields when available. The evidence list also includes anchors that could not be located in the source. Saved reasoning appears with the selected request.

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

The Python exporter joins saved artifacts and uses the existing evidence matcher to find spans. It writes one JSON file containing the source text once per document, each request's extraction and evidence, and optional aggregate and reference records. Markdown is displayed as plain text so highlights line up with that source. Evidence spans use Unicode code point offsets into the request text. The standalone viewer renders the exported data with browser-native HTML, CSS, and JavaScript. Another producer could serve the same inspection JSON format to the viewer.
