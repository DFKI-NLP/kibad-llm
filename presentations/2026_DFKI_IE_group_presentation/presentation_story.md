# KIBA-D and SCitECon · IE group presentation

First sketch · 9 December 2026 · **18 minutes** (10½ KIBA-D, 7 SCitECon, ½ for the handoff and close). Use the two existing headers and replace the blank slides after them with about **five KIBA-D slides and three SCitECon slides**.

**Throughline.** KIBA-D turns source passages within a paper into structured biodiversity records that an expert can inspect. SCitECon links a claim in one paper to the passage that supports it in another. Let the audience see what a reviewer would look at in each project.

## What to borrow from the group deck

Leonhard already introduces biodiversity assessment and uses the Ring Ouzel on slide 4. His TRAILS overview also tees up citation verification on slide 7. A short reminder is enough for each. Aleksandra’s slides 24–30 give a useful benchmark for depth in the current draft. She shows a worked example, enough evaluation setup to read a chart, and an error analysis that explains the result. Jing’s slides 20–22 are a shorter research-plan segment. Aim for one worked example and one main finding per project. [December group deck][group]

## Sources checked and what changed

### KIBA-D

- **FEdA baseline.** Reuse the assessment workflow (PPTX 3–4), the highlighted source passage (8), and the task and result visuals (10–11, 15). In the held-out evaluations, the best open-weight model scored **50.4% F1** on document annotations (500 inputs), and Qwen3-30B scored **25.5% F1** on complete four-field trends (430 agricultural/open-land inputs). A separate 100-document audit found 410 original versus 914 corrected annotations, which helps explain why some apparent false positives merit a human look. Slide 13 gives annotation recall as 73% in the editable PPTX and 74% in the older animation PDF. Use the editable figure. [FEdA PPTX][feda] · [Animation PDF][feda-pdf] · [Core held-out run][525] · [Trends held-out rerun][586]
- **Best new result to explain.** On the same **468 forest development PDFs** and corrected references, whole-document Codex GPT-6.1 Sol scored **24.1%** full-compound micro-F1 (036), versus **20.5%** with chunked GPT-6.1 Sol via the Responses API (039). The chunked run matched four more reference compounds and produced 256 more unmatched predictions. The scorer uses an empty reference for 306 PDFs with no recorded compounds. Earlier Qwen3-30B averaged **29.6%** over three seeds on the same set with earlier Markdown and a different preset. Adapt the 039 chart to show the two GPT-6.1 workflows. The workflow, backend and some input text differ across the single runs. Keep the FEdA agricultural/open-land test separate. [Run 036][036] · [Run 039 and chart][039] · [Earlier forest runs][591]
- **What else exists in the results repo.** On **100 Core development PDFs**, corrected references and five fields scored independently, whole-document Codex reached **74.4%** micro-F1 (035) and the chunked Responses workflow **69.8%** (034). These are separate from the held-out Core score. The index also covers the 017 Codex baseline, chunking and confidence variants (023/026), the journal-article subgroup (015), evidence ordering (020), and four-PDF smoke runs (016/018). Use the reports for source figures and setup details. [Results index][results] · [Run 035][035] · [Run 034][034]
- **What shipped and what’s in review.** Merged work added evidence and confidence presets for Core and Organism Trends, fixed PDF conversion on older documents, and added ecosystem-service trend extraction with a closed vocabulary. The **Prediction dashboard** (open, awaiting review) links extracted fields to highlighted quotes and lets a reviewer accept or flag values. Its PR includes export instructions for real predictions. Use **036 with the corrected forest reference** for a screenshot that matches the evaluation setup. In the screenshot, a located quote shows where to look. A reviewer still needs to judge whether it supports the value. The Qwen4 ecosystem-service dev comparison is in an open PR with changes requested, and the Core schema adjustment is approved and still open with a draft evaluation. [KIBA-D GitHub][kibad] · [Presets #693][693] / [#674][674] · [PDF fix #661][661] · [Ecosystem services #592][592] / [#653][653] · [Dashboard #699][699] · [Qwen4 #697][697] · [Schema #667][667] / [evaluation][41]

### SCitECon

- **Keep the example from Osnabrück.** SAB slides 2 and 6 give the question and a real record. The open-access citation makes a broad claim about citation advantage, while the cited abstract specifies the time window. The record is still in the current SciFact-derived data at line 59. Explain the original data source in one sentence. Matching the shared ClaimGen/SciFact rewrites transferred annotated evidence back to real citation sentences, yielding **552 SUPPORT pairs** in the default set. The pair keeps the paragraph, abstract, spans and provenance. [SAB PPTX][sab] · [SAB PDF][sab-pdf] · [Record][pair] · [Data format][sc-data] · [SciFact-derived set][sc-sf]
- **Rebuild the scaling slide with the release numbers.** The current CiteWorth/S2ORC pipeline resolved **228,416 candidate citation–document pairs** and kept **47,802** with usable abstracts. From that pool, MultiVerS retained **1,455** model-labeled SUPPORT pairs with the SciFact checkpoint and **7,284** with HealthVer. Counts show how many passed each checkpoint’s selection, and manual quality evaluation is pending. The SAB main slide’s 56,574 is from a historical run. November updates already added HealthVer stats in backup and corrected the historical source links. Use the release docs for the new slide. Evidence selection uses abstracts. The release also stores body text where available. [CiteWorth documentation][sc-cw] · [Release #105][105] · [SAB updates #158][158] / [#180][180]
- **Show what can be evaluated now.** The merged local dashboard presents both contexts together, supports review with the original label visible or hidden, and exports judgments. Subject statistics and filtering are merged. Deterministic subject-based sampling is open with changes requested, and the manual review is still open. The next research question is how often the selected sentences actually support the original citation in context. Independently judged cross-paper retrieval is a subsequent evaluation. [SCitECon GitHub][sc] · [Dashboard guide][sc-dash] · [Dashboard #143][143] · [Subjects #153][153] / [#163][163] · [Sampling #176][176] · [Manual evaluation #111][111]

## Rough slide order

| Time | Slide | What to show |
| --- | --- | --- |
| 2 min | **K1 · Updating the Faktencheck** | One scale number (4,757 sources) and the assessment workflow. Mark where extraction and expert review fit. Adapt FEdA 3–4. |
| 2 min | **K2 · A trend and its source** | One highlighted passage and the four fields it motivates. Briefly explain PDF-to-text and schema-guided extraction. If reusing the Ring Ouzel, resolve the habitat label first. Leonhard’s slide 4 says “Open land” and FEdA 8 says “forest.” The highlighted dates, location and occupancy decline can carry the example meanwhile. |
| 2 min | **K3 · Document annotations and complete trends** | Put the two FEdA held-out figures side by side with their task and input counts. Tell the reference-audit story in one sentence. |
| 3 min | **K4 · More matched trends, more unmatched predictions** | Use the 036/039 forest comparison. Explain why adding candidates makes a reviewer’s job harder. Keep the newer Core comparison in backup, or mention it briefly as a second development result. |
| 1½ min | **K5 · Reviewing an extracted record** | One screenshot from the Prediction dashboard preview, ideally a 036 value linked to its quote. End with the reviewer’s decision. |
| 2 min | **S1 · A citation and its evidence** | Adapt SAB 6 with the open-access pair and the context that qualifies it. Give the 552-pair origin in one sentence. |
| 2½ min | **S2 · The CiteWorth release** | Show the candidate pool, the abstracts available, and the two silver SUPPORT sets. This replaces the old checkpoint and scaling sequence. |
| 2½ min | **S3 · Checking the selected evidence** | Show the review dashboard with one pair. Ask whether the cited sentences support the full citation claim in context. Then state what a manual pilot would establish before using the pairs for retrieval. |

**If time is tight,** fold K1 into the existing KIBA-D header. Keep K4 and S2 as the December updates. FEdA’s cost and direction breakdowns and the SAB MultiVerS tables can sit in backup. There is also a separate 91-pair SciTance comparison in the repo if checkpoint choice comes up. It supplies the cited abstracts and measures verification in that setting. [SciFact-clean report][sc-feas] · [SciTance report][scitance]

**Source access.** Inspected all three local decks and both companion PDFs. Checked both projects and the results repo via `gh`, including recent merges and open non-draft PRs. SCitECon’s other open non-draft PRs cover release docs, stats, and refactoring. PR status reflects the snapshot on 9 December. [KIBA-D PRs][kibad-prs] · [Results PRs][results-prs] · [SCitECon PRs][sc-prs]

[group]: </home/arbi01/projects/kibad-llm/presentations/2026_DFKI_IE_group_presentation/IE Group Presentation Dec 2026.pptx>
[feda]: </home/arbi01/projects/kibad-llm/presentations/2026_feda_status_conference/final/KIBA-D_FEdA2026_Keynote.pptx>
[feda-pdf]: </home/arbi01/projects/kibad-llm/presentations/2026_feda_status_conference/final/KIBA-D_FEdA2026_Keynote-slide-per-animation.pptx.pdf>
[sab]: </home/arbi01/projects/scitecon/presentations/2026-09 SAB Osnabrück/TRAILS_Mentoring_SAB_Sep_2026_Arne.pptx>
[sab-pdf]: </home/arbi01/projects/scitecon/presentations/2026-09 SAB Osnabrück/TRAILS_Mentoring_SAB_Sep_2026_Arne.pdf>
[kibad]: https://github.com/DFKI-NLP/kibad-llm
[kibad-prs]: https://github.com/DFKI-NLP/kibad-llm/pulls
[results]: https://github.com/DFKI-NLP/kibad-llm-results/blob/main/readme.md#experiments
[results-prs]: https://github.com/DFKI-NLP/kibad-llm-results/pulls
[034]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/034_gpt6_refreshed_dev100
[035]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/035_codex_confidence_dev100
[036]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/036_codex_organism_trends_dev
[039]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/039_gpt6_wald_chunked_dev
[525]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/525_faktencheck_core_bestconfig_testset
[586]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/586_organism_trends_bestconfig_testset_rerun
[591]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/591_organism_trends_bestconfig_devset_rerun
[41]: https://github.com/DFKI-NLP/kibad-llm-results/pull/41
[592]: https://github.com/DFKI-NLP/kibad-llm/pull/592
[653]: https://github.com/DFKI-NLP/kibad-llm/pull/653
[661]: https://github.com/DFKI-NLP/kibad-llm/pull/661
[667]: https://github.com/DFKI-NLP/kibad-llm/pull/667
[674]: https://github.com/DFKI-NLP/kibad-llm/pull/674
[693]: https://github.com/DFKI-NLP/kibad-llm/pull/693
[697]: https://github.com/DFKI-NLP/kibad-llm/pull/697
[699]: https://github.com/DFKI-NLP/kibad-llm/pull/699
[sc]: https://github.com/DFKI-NLP/scitecon
[sc-prs]: https://github.com/DFKI-NLP/scitecon/pulls
[sc-data]: https://github.com/DFKI-NLP/scitecon/blob/main/data/scitecon/README.md#dataset-structure
[sc-sf]: https://github.com/DFKI-NLP/scitecon/blob/main/data/scitecon/scifact/README.md#released-variants
[pair]: https://github.com/DFKI-NLP/scitecon/blob/main/data/scitecon/scifact/default/pairs.jsonl#L59
[sc-cw]: https://github.com/DFKI-NLP/scitecon/blob/main/data/scitecon/citeworth/README.md#statistics
[sc-dash]: https://github.com/DFKI-NLP/scitecon/blob/main/docs/dataset-dashboard.md
[sc-feas]: https://github.com/DFKI-NLP/scitecon/blob/main/reports/scitecon_multivers/scifact_clean/README.md
[scitance]: https://github.com/DFKI-NLP/scitecon/blob/main/reports/scitance_multivers/README.md
[105]: https://github.com/DFKI-NLP/scitecon/pull/105
[111]: https://github.com/DFKI-NLP/scitecon/issues/111
[143]: https://github.com/DFKI-NLP/scitecon/pull/143
[153]: https://github.com/DFKI-NLP/scitecon/pull/153
[158]: https://github.com/DFKI-NLP/scitecon/pull/158
[163]: https://github.com/DFKI-NLP/scitecon/pull/163
[176]: https://github.com/DFKI-NLP/scitecon/pull/176
[180]: https://github.com/DFKI-NLP/scitecon/pull/180
