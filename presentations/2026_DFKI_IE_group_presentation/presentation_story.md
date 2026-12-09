# KIBA-D and SCitECon · IE group presentation

Revised sketch · 9 December 2026 · **18 minutes** (10½ KIBA-D, 7 SCitECon, ½ for the handoff and close). Use the two existing headers and add about **five KIBA-D slides and three SCitECon slides**.

**Audience.** Colleagues in other NLP groups who are new to both projects. Assume they know information extraction, retrieval and F1. Give each project a self-contained introduction. Show the input, the expected output and what counts as a good answer before discussing models or datasets.

**Throughline.** In KIBA-D, an expert checks whether a passage supports a structured biodiversity record. In SCitECon, a reviewer checks whether a passage in a cited paper supports a specific claim. In both examples, the highlighted text lets the audience make that judgment for themselves.

## Rough slide order

| Time | Slide | What to show |
| --- | --- | --- |
| 1½ min | **K1 · Why update the biodiversity assessment?** | Open with the job. Germany’s *Faktencheck Artenvielfalt* assessed biodiversity trends by synthesizing 4,757 sources. As new papers appear, someone has to read them and extract what changed, where and for which organisms. Adapt one visual from FEdA 3–4. |
| 2½ min | **K2 · What does one trend record look like?** | Show the Ring Ouzel passage and highlight the reported change in occupancy. Beside it, build up a four-field record with habitat, organism group, measured variable and direction. In one sentence, explain that an LLM reads text converted from each PDF and fills a schema with source quotes. See the habitat-label note below. |
| 2½ min | **K3 · Document tags and complete trends** | Use the example to explain why matching a complete trend is harder. A paper can mention several organisms and trends, and the fields must refer to the same finding. Show **50.4% F1** for document annotations and **25.5% F1** for complete trends, with each test set labeled. The scores come from two tasks on different test sets. |
| 2 min | **K4 · What an unmatched prediction tells us** | Use the reference audit to make one research point. Experts revisiting 100 documents expanded the reference from 410 to 914 annotations, so some apparent false positives need to be checked against the source. This gives the audience a reason for the review step. Use FEdA 13. |
| 2 min | **K5 · What expert review looks like now** | Show one real prediction with a highlighted quote in the dashboard preview. Talk through what a reviewer can verify or flag, then mention that the extraction now also covers ecosystem-service trends. Use run 036 with the corrected forest reference. |
| 2½ min | **S1 · Does the cited paper support that claim?** | Start with the open-access example from SAB 6. The citation points readers to a whole paper. Which passage should they read? Reveal the selected sentences in the cited abstract, where the time window qualifies the broader claim. Define a SCitECon record as the two excerpts, their contexts and a relation label. |
| 2 min | **S2 · How we assemble citation–evidence pairs** | Explain how a citation link identifies the paper and a verifier selects candidate evidence inside its abstract. Give the scale as **roughly 48,000 candidate pairs with usable abstracts** and **7,284 model-labeled support pairs** in the HealthVer version. Put the candidate-resolution funnel and the second checkpoint in backup. |
| 2½ min | **S3 · How we’ll tell if the pairs are useful** | Return to the same question from S1 using a review screenshot or the side-by-side excerpts. Can a reviewer confirm that the selected sentences support the claim as written? The dashboard is ready for manual review. A later retrieval evaluation would test whether the resulting pairs help find useful evidence across papers. |

**Handoff.** “We’ve just looked at how to check an extracted trend against the paper it came from. Now imagine the claim is in one paper and the evidence is in another.”

**Ring Ouzel slide.** Leonhard’s slide 4 labels the habitat “Open land” and FEdA slide 8 labels it “forest.” Check the source mapping before putting a habitat value on K2. The reported occupancy decline, dates and location are enough to illustrate the passage while that is open. [December group deck][group] · [FEdA PPTX][feda]
EDIT: Yes, we should also go with “Open land”.

**Depth and pacing.** Treat Leonhard’s project slides as orientation even if the group has just seen them. Aleksandra’s worked example and error analysis (slides 24–30) are a useful depth reference once the task is established. Jing’s shorter research-plan segment is a separate format. At 15 minutes, fold K1 into the KIBA-D header and trim the release mechanics and dashboard walkthrough. At 20 minutes, spend the extra time inspecting a prediction or citation together. [December group deck][group]

## Sources checked and material for backup

### KIBA-D

- **FEdA baseline.** Reuse the assessment workflow (PPTX 3–4), the highlighted source passage (8), and the task and result visuals (10–11, 15). In the held-out evaluations, the best open-weight model scored **50.4% F1** on document annotations (500 inputs), and Qwen3-30B scored **25.5% F1** on complete four-field trends (430 agricultural/open-land inputs). A separate 100-document audit found 410 original versus 914 corrected annotations, which helps explain why some apparent false positives merit a human look. Slide 13 gives annotation recall as 73% in the editable PPTX and 74% in the older animation PDF. Use the editable figure. [FEdA PPTX][feda] · [Animation PDF][feda-pdf] · [Core held-out run][525] · [Trends held-out rerun][586]
- **December experiment for questions about long documents.** On the same **468 forest development PDFs** and corrected references, whole-document Codex GPT-6.1 Sol scored **24.1%** full-compound micro-F1 (036), versus **20.5%** with chunked GPT-6.1 Sol via the Responses API (039). The chunked run matched four more reference compounds and produced 256 more unmatched predictions. The scorer uses an empty reference for 306 PDFs with no recorded compounds. Earlier Qwen3-30B averaged **29.6%** over three seeds on the same set with earlier Markdown and a different preset. The workflow, backend and some input text differ across the single runs. These are forest development results and the FEdA headline uses an agricultural/open-land test. [Run 036][036] · [Run 039 and chart][039] · [Earlier forest runs][591]
- **What else exists in the results repo.** On **100 Core development PDFs**, corrected references and five fields scored independently, whole-document Codex reached **74.4%** micro-F1 (035) and the chunked Responses workflow **69.8%** (034). These are separate from the held-out Core score. The index also covers the 017 Codex baseline, chunking and confidence variants (023/026), the journal-article subgroup (015), evidence ordering (020), and four-PDF smoke runs (016/018). Use the reports for source figures and setup details. [Results index][results] · [Run 035][035] · [Run 034][034]
- **What shipped and what’s in review.** Merged work added evidence and confidence presets for Core and Organism Trends, fixed PDF conversion on older documents, and added ecosystem-service trend extraction with a closed vocabulary. The **Prediction dashboard** (open, awaiting review) links extracted fields to highlighted quotes and lets a reviewer accept or flag values. Its PR includes export instructions for real predictions. Use **036 with the corrected forest reference** for a screenshot that matches the evaluation setup. In the screenshot, a located quote shows where to look. A reviewer still needs to judge whether it supports the value. The Qwen4 ecosystem-service dev comparison is in an open PR with changes requested, and the Core schema adjustment is approved and still open with a draft evaluation. [KIBA-D GitHub][kibad] · [Presets #693][693] / [#674][674] · [PDF fix #661][661] · [Ecosystem services #592][592] / [#653][653] · [Dashboard #699][699] · [Qwen4 #697][697] · [Schema #667][667] / [evaluation][41]

### SCitECon

- **Keep the example from Osnabrück.** SAB slides 2 and 6 give the question and a real record. The open-access citation makes a broad claim about citation advantage, while the cited abstract specifies the time window. The record is still in the current SciFact-derived data at line 59. Explain the original data source in one sentence. Matching the shared ClaimGen/SciFact rewrites transferred annotated evidence back to real citation sentences, yielding **552 SUPPORT pairs** in the default set. The pair keeps the paragraph, abstract, spans and provenance. [SAB PPTX][sab] · [SAB PDF][sab-pdf] · [Record][pair] · [Data format][sc-data] · [SciFact-derived set][sc-sf]
- **Rebuild the scaling slide with the release numbers.** The current CiteWorth/S2ORC pipeline resolved **228,416 candidate citation–document pairs** and kept **47,802** with usable abstracts. From that pool, MultiVerS retained **1,455** model-labeled SUPPORT pairs with the SciFact checkpoint and **7,284** with HealthVer. Counts show how many passed each checkpoint’s selection, and manual quality evaluation is pending. The SAB main slide’s 56,574 is from a historical run. November updates already added HealthVer stats in backup and corrected the historical source links. Use the release docs for the new slide. Evidence selection uses abstracts. The release also stores body text where available. [CiteWorth documentation][sc-cw] · [Release #105][105] · [SAB updates #158][158] / [#180][180]
- **Show what can be evaluated now.** The merged local dashboard presents both contexts together, supports review with the original label visible or hidden, and exports judgments. Subject statistics and filtering are merged. Deterministic subject-based sampling is open with changes requested, and the manual review is still open. The next research question is how often the selected sentences actually support the original citation in context. Independently judged cross-paper retrieval is a subsequent evaluation. [SCitECon GitHub][sc] · [Dashboard guide][sc-dash] · [Dashboard #143][143] · [Subjects #153][153] / [#163][163] · [Sampling #176][176] · [Manual evaluation #111][111]

- **Checkpoint comparisons for questions.** The SAB MultiVerS tables come from the SciFact-clean experiment. The repository also has a separate 91-pair SciTance comparison that supplies the cited abstracts and measures verification in that setting. [SciFact-clean report][sc-feas] · [SciTance report][scitance]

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
