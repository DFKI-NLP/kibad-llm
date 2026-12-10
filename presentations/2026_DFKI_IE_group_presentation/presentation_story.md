# KIBA-D and SCitECon · IE group presentation

**Arne Binder · 10 December 2026 · slides 15–27.** The speaker notes allow about 10½ minutes for KIBA-D and 7 minutes for SCitECon. With half a minute for the title slides and handoff, the segment takes about 18 minutes. [Final slide deck][deck]

**Audience.** Colleagues in other NLP groups know information extraction, retrieval and F1. The group overview has already introduced KIBA-D and TRAILS. These two sections show what the systems read, what they produce and how a researcher can judge an answer.

**Throughline.** Twice, the audience sees a highlighted passage and decides what it supports. In KIBA-D, red deer appear in a grazing experiment. Is that enough to index the paper under mammals? In SCitECon, a cited study reports that fewer children had elevated blood lead levels. Does that support a claim about children’s susceptibility to lead?

## KIBA-D · From a biodiversity paper to an expert judgment

| Slide | Time | Speaking cue |
| --- | --- | --- |
| 15 · KIBA-D | — | Introduce the work on updating Germany’s biodiversity assessment. |
| 16 · Information extraction for biodiversity assessment | 1 min 15 s | The crawler finds literature through Semantic Scholar. The assessment supplies two references for extraction. Experts tagged 2,762 of 4,757 literature database entries. A separate quantitative synthesis supplied the trend records. Two zero-shot prompts extract German labels and supporting quotes from English or German papers. |
| 17 · What do we extract from a paper? | 1 min 45 s | Use the small balsam study for both tasks. *Forest* and *vascular plants* illustrate whole-paper tags. The model’s trend record links *forest, plants, abundance, increase*. What increased was the share of surveyed plots containing the plant. The schema calls this abundance. Ground cover showed no significant increase. |
| 18 · How does the model read a paper? | 1 min | Both workflows start with Markdown and a task-specific JSON Schema. The chunked extractor makes one call per roughly 20,000 characters and takes the union of the extracted values. Codex inspects passages in the paper as needed and returns one answer. Both quote their evidence. |
| 19 · How reliably can we index a paper (NER)? | 1 min 30 s | On 100 development papers, micro-F1 pools matches across five fields. GPT-6.1 Sol scored 74.4% with Codex and 69.8% with chunking. Within the Codex run, broad habitat reached 88.1% F1 and detailed ecosystem terms reached 62.0%. The table also gives **estimated extraction cost per paper**. |
| 20 · How well do models recover complete trends (RE)? | 1 min 45 s | On 468 forest development papers, all four fields must match the same reference record. Qwen3-30B led at 29.6% micro-F1. GPT-6.1 Sol reached 24.1% with Codex and 20.5% with chunking. Chunking recovered four more reference trends and produced 256 more predictions counted as false positives. How many apparent errors reflect gaps in the reference? |
| 21 · How much does the reference change the score? | 1 min 45 s | Experts rechecked both development sets. Rescoring the same four open-weight models raised mean indexing F1 from 38.2% to 60.2% as the reference grew from 410 to 914 document labels. Forest trends went from 241 to 247 records and mean F1 rose from 16.0% to 17.0%. |
| 22 · Would you accept this prediction? | 1 min 30 s | Reveal the source passage for *Säugetiere* (mammals) and ask for a vote. The researchers stocked the enclosure with red deer and measured vegetation. After the vote, reveal that experts added mammals to the reference. On a new paper, a reviewer can make that same judgment from the quoted passage. |

**Handoff.** “Here we followed a prediction back to evidence within one paper. With a scientific citation, the evidence may be in a different paper.”

## SCitECon · From a citation to evidence in another paper

| Slide | Time | Speaking cue |
| --- | --- | --- |
| 23 · Scientific Citations and Evidence in Context | — | Introduce SCitECon in the context of TRAILS. |
| 24 · From a scientific claim to inspectable evidence | 1 min 30 s | The PhD asked how to find a corresponding statement in another paper and follow its links to supporting or challenging passages. Reveal the open-access example. The citation claims open-access papers get cited more often. The cited abstract supports that claim for two specific periods, 4–10 and 10–16 months after publication. SCitECon keeps both excerpts in context. Could training on such pairs help retrieve evidence for new claims? |
| 25 · Where the supporting evidence comes from | 2 min | Compare **distinct citation–evidence sentence pairs**. SciFact annotators marked evidence for rewritten claims. ClaimGen links those claims back to 274 original citation sentences, yielding **591** distinct sentence pairs. Reveal the CiteWorth extension, where MultiVerS with the HealthVer checkpoint selected evidence from cited abstracts, yielding **10,301**. The verifier retained 26% of citation–abstract candidates in medicine and 10% in physics, grouped by the citing paper. |
| 26 · How well does MultiVerS identify supporting sentences? | 1 min | Across 66 SciFact-derived citation–abstract pairs, HealthVer selected 69 sentences, the development reference marked 75 as SUPPORT, and 59 matched. That gives 85.5% precision, 78.7% recall and 81.9% F1. The checkpoint was fine-tuned on COVID-19 claims. Its CiteWorth labels across ten fields still need human review. |
| 27 · Is the highlighted passage enough to keep this pair? | 2 min 30 s | Give the audience time to read CiteWorth pair 42. The citation claims greater susceptibility to lead in children. The highlighted passage reports fewer US children with elevated blood lead levels after interventions. It supplies no child–adult comparison. Close by proposing a human review of evidence sufficiency on a sample and a retrieval experiment testing whether training with these pairs helps find useful passages for new claims. |

## Details for questions

- **Held-out KIBA-D results.** The best open-weight indexing result was 50.4% F1 for gpt-oss-20b on 500 test papers. Qwen3-30B reached 25.5% full-record F1 on 430 agricultural and open-land test papers. Those cohorts and references differ from the development comparisons on slides 19–20. [Indexing test][index-test] · [Trend test][trend-test]
- **Cost assumptions on slides 19–20.** The GPU estimates price mean extraction time across three runs. Using an 80 GB A100 SXM at $2.19/hour gives Qwen3-30B an estimated $0.345 per indexing paper and $0.037 per forest paper. Using an 80 GB H100 SXM at $4.39/hour gives gpt-oss-120b an estimated $0.320 per indexing paper. Its A100 estimate of $0.160 assumes equal throughput. The archive omits the allocated GPU model. API estimates use logged tokens and short-context rates. [Qwen indexing run][qwen-index] · [gpt-oss indexing run][oss-index] · [Forest run][forest-run] · [Rental rates used on 10 December][rates]
- **What counts as a sentence pair on slide 25.** Count each citing sentence paired with each selected abstract sentence once at their source locations. The 552 SciFact-derived SUPPORT records yield 591 distinct sentence pairs. Of 47,802 CiteWorth citation–abstract candidates, HealthVer retained 7,284 records with a SUPPORT prediction and at least one selected sentence. Those yield 10,301 distinct sentence pairs. SUPPORT applies to the selected sentences together. [SciFact records][scifact] · [HealthVer records][healthver]

The KIBA-D manuscript gives the reference-audit details in §3.2 and Figure 7. The SCitECon report gives the sentence-level evaluation behind slide 26. [KIBA-D manuscript][manuscript] · [SciFact-clean evaluation][evaluation]

[deck]: <IE Group Presentation Dec 2026.pptx>
[index-test]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/525_faktencheck_core_bestconfig_testset
[trend-test]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/586_organism_trends_bestconfig_testset_rerun
[qwen-index]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/397_faktencheck_core_v1_for_chunking/predict/multiruns/2026-04-02_15-50-22
[oss-index]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/440_gpt_oss_120b_faktencheck_core
[forest-run]: https://github.com/DFKI-NLP/kibad-llm-results/tree/main/logs/591_organism_trends_bestconfig_devset_rerun
[rates]: https://www.runpod.io/pricing
[scifact]: https://github.com/DFKI-NLP/scitecon/blob/0a8b7d40a9ade7772f2989107e4142521107133e/data/scitecon/scifact/default/pairs.jsonl
[healthver]: https://github.com/DFKI-NLP/scitecon/blob/0a8b7d40a9ade7772f2989107e4142521107133e/data/scitecon/citeworth/default/healthver/pairs.jsonl.gz
[manuscript]: <../../manuscript/Manuscript draft KIBA D.docx>
[evaluation]: https://github.com/DFKI-NLP/scitecon/blob/main/reports/scitecon_multivers/scifact_clean/README.md
