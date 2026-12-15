/** Load an inspection export and coordinate document and evidence selection. */

import { createAssessment, inspectionFingerprint } from "./assessment.mjs";
import { createComparisonPanel } from "./comparison-panel.mjs";
import { evidenceButtons, renderEvidenceGroups } from "./details.mjs";
import { documentEvidence, evidenceForValue, groupEvidenceByQuote } from "./document.mjs";
import { readInspection } from "./inspection.mjs";
import { revealJumpTarget } from "./navigation.mjs";
import { renderReasoning } from "./reasoning.mjs";
import { renderRequestTotals } from "./request-totals.mjs";
import { matchedEvidenceColors, sourceFieldPalette } from "./source-colors.mjs";
import { createSourceOutlines } from "./source-outlines.mjs";
import { evidenceSpansAt, renderSource } from "./source.mjs";
import { installTooltips } from "./tooltips.mjs";
import { renderValueEvidence } from "./value-evidence.mjs";

/** Look up a fixed element in the dashboard shell. */
const byId = (id) => document.getElementById(id);
const input = byId("inspection-file");
const loadStatus = byId("load-status");
const workspace = byId("workspace");
const documentSelect = byId("document-select");
const fieldColorPicker = byId("field-colors");
const inspectionSummary = byId("inspection-summary");
const evidenceStatus = byId("evidence-status");
const source = byId("source");
const sourceLegend = byId("source-legend");
const detailPane = byId("detail-pane");
const valueEvidence = byId("value-evidence");
const assessmentSetting = byId("manual-assessment");
const assessmentStatus = byId("assessment-status");
const ratingsFileControls = byId("ratings-file-controls");
const ratingsInput = byId("ratings-file");
const downloadRatings = byId("download-ratings");
const refreshTooltip = installTooltips(workspace, byId("show-tooltips"));
const comparison = createComparisonPanel(byId("comparison-panel"), showValueEvidence, refreshTooltip, showDraftStatus);
const outlineSource = createSourceOutlines(source);
let documents = [];
let sourcePalette = new Map();
let evidence = [];
let highlights = [];
let selectedHighlight;
let selectedOccurrence;
let updateOccurrenceButtons;
let loadSequence = 0;
let ratingsLoadSequence = 0;
let assessment;
let ratingsFilename;

/** Report the result of saving a draft and any import summary. */
function showDraftStatus(saved, summary = "") {
  const saveError = saved ? "" : "The browser could not save this draft. Download ratings to keep a copy.";
  assessmentStatus.textContent = [summary, saveError].filter(Boolean).join(" ");
}

/** Show file-level assessment controls when manual assessment is enabled. */
function showAssessmentOptions() {
  ratingsFileControls.hidden = !assessmentSetting.checked || !assessment;
  assessmentStatus.hidden = !assessmentSetting.checked;
}

/**
 * Show the documents the exporter skipped because source text was unavailable.
 * @param {string[]} filenames Skipped document filenames.
 */
function showSkipped(filenames) {
  byId("skipped-summary").hidden = !filenames.length;
  byId("skipped-summary").open = false;
  byId("skipped-count").textContent =
    `Skipped documents without matching source text (${filenames.length})`;
  byId("skipped-files").replaceChildren(...filenames.map((filename) => {
    const item = document.createElement("li");
    item.textContent = filename;
    return item;
  }));
}

/** Apply the chosen colors to the shared field variables. */
function showFieldColors() {
  const mode = fieldColorPicker.querySelector("input:checked").value;
  workspace.dataset.fieldColors = mode;
  for (const { property, light, dark } of sourcePalette.values()) {
    workspace.style.setProperty(property, mode === "light" ? light : dark);
  }
}

/**
 * Open an inspection export and show validation or loading errors beside the file controls.
 * @param {string} label Uploaded filename or bundled example label.
 * @param {Function} read Asynchronous reader returning the file bytes.
 */
async function loadInspection(label, read) {
  const sequence = ++loadSequence;
  showSkipped([]);
  loadStatus.removeAttribute("data-error");
  loadStatus.textContent = `Loading ${label}…`;
  try {
    const bytes = await read();
    if (sequence !== loadSequence) return;
    const data = readInspection(JSON.parse(new TextDecoder().decode(bytes)));
    showSkipped(data.skipped);
    const count = data.documents.length;
    if (!count) {
      loadStatus.textContent = `${label} contains no reviewable documents.`;
      return;
    }
    const fingerprint = await inspectionFingerprint(bytes);
    if (sequence !== loadSequence) return;
    const palette = sourceFieldPalette(data.documents);
    for (const { property } of sourcePalette.values()) {
      workspace.style.removeProperty(property);
    }
    documents = data.documents;
    assessment = fingerprint && createAssessment(documents, fingerprint);
    ratingsFilename = `${label.replace(/\.json$/i, "")}-ratings.json`;
    assessmentStatus.textContent = assessment ? "" : "Open the dashboard over HTTPS or localhost to use manual assessment.";
    showAssessmentOptions();
    sourcePalette = palette;
    showFieldColors();
    documentSelect.replaceChildren(...documents.map((entry, index) => {
      const suffix = entry.text_hash_mismatch === true ? " (text mismatch)" : "";
      return new Option(`${entry.file_name}${suffix}`, index);
    }));
    showDocument();
    loadStatus.textContent = "";
    inspectionSummary.textContent = `(${label} · ${count} ${count === 1 ? "document" : "documents"})`;
    workspace.hidden = false;
    documentSelect.focus();
  } catch (error) {
    if (sequence !== loadSequence) return;
    loadStatus.textContent = `Could not open ${label}. ${error.message}`;
    loadStatus.setAttribute("data-error", "");
  }
}

/**
 * Import a replacement for the inspection that was active when the ratings file was opened.
 * @param {File} file Selected ratings JSON.
 */
async function loadRatings(file) {
  const draft = assessment;
  const inspectionSequence = loadSequence;
  const sequence = ++ratingsLoadSequence;
  const isCurrent = () =>
    assessment === draft && loadSequence === inspectionSequence && ratingsLoadSequence === sequence;
  assessmentStatus.textContent = "";

  try {
    const data = JSON.parse(await file.text());
    if (!isCurrent()) return;
    const result = draft.replaceFromJSON(data, () => window.confirm("Replace the current ratings for this inspection?"));
    if (!result) return;
    comparison.setAssessment(assessmentSetting.checked ? draft : undefined);
    showDraftStatus(result.saved, `Imported ${result.count} ${result.count === 1 ? "rating" : "ratings"}.`);
  } catch (error) {
    if (isCurrent()) assessmentStatus.textContent = `Could not upload ratings. ${error.message}`;
  }
}

/** Render the selected document and reset its evidence navigation. */
function showDocument() {
  const selectedDocument = documents[Number(documentSelect.value)];
  renderRequestTotals(byId("request-totals"), selectedDocument.requests);
  renderReasoning(byId("request-reasoning"), selectedDocument.requests);
  const characters = Array.from(selectedDocument.text);
  showValueEvidence();
  evidence = documentEvidence(selectedDocument);
  comparison.render(selectedDocument, matchedEvidenceColors(evidence, sourcePalette),
    assessmentSetting.checked ? assessment : undefined);
  const firstHighlight = evidence.findIndex((item) => item.spans.length);
  highlights = renderSource({
    container: source,
    legend: sourceLegend,
    characters,
    evidence,
    palette: sourcePalette,
    selectHighlight: selectFromHighlight,
  });
  source.scrollTop = 0;
  selectHighlight(highlights.find(({ items }) => items.includes(firstHighlight)));
  byId("source-hash-warning").hidden = selectedDocument.text_hash_mismatch !== true;
  byId("source-status").hidden = Boolean(characters.length);

  const unmatched = evidence.flatMap((item, index) => item.spans.length ? [] : [index]);
  const unmatchedSection = byId("unmatched-evidence");
  unmatchedSection.hidden = !unmatched.length;
  unmatchedSection.open = false;
  unmatchedSection.querySelector("summary").textContent =
    `Evidence without a source match (${unmatched.length})`;
  byId("unmatched-evidence-options").replaceChildren(...evidenceButtons(evidence, unmatched, (index) => {
    selectHighlight(undefined);
    showLinkedEvidence([index]);
    selectEvidence(index);
  }));
  showLinkedEvidence(selectedHighlight?.items ?? (evidence.length ? [0] : []));
  showEvidence();
}

/**
 * Show the saved evidence for a selected predicted leaf.
 * @param {Object | undefined} leaf The selected comparison leaf, if any.
 * @param {boolean} [focusList] Whether the evidence heading should receive focus.
 */
function showValueEvidence(leaf, focusList) {
  if (!leaf) {
    updateOccurrenceButtons = undefined;
    valueEvidence.hidden = true;
    return;
  }
  const occurrences = evidenceForValue(leaf, evidence);
  updateOccurrenceButtons = renderValueEvidence(valueEvidence, leaf, occurrences, selectOccurrence);
  updateOccurrenceButtons(selectedOccurrence);
  if (focusList) byId("value-evidence-heading").focus();
}

/**
 * Collect the highlight segments within a complete evidence occurrence.
 * @param {number[]} span Start and end offsets in document code points.
 * @returns {HTMLElement[]} Rendered marks covered by the occurrence.
 */
function marksInSpan([start, end]) {
  return highlights.filter((highlight) => highlight.start >= start && highlight.end <= end)
    .map(({ mark }) => mark);
}

/**
 * Set the selected source segment and outline every occurrence covering it.
 * @param {Object | undefined} highlight Source segment to select, if any.
 */
function selectHighlight(highlight) {
  selectedHighlight = highlight;
  selectedOccurrence = undefined;
  outlineSource(highlight ? evidenceSpansAt(highlight, evidence).map(marksInSpan) : []);
}

/**
 * Select an occurrence and reveal its full span when available.
 * @param {Object} occurrence Evidence index and optional span in document offsets.
 */
function selectOccurrence(occurrence) {
  selectedOccurrence = occurrence;
  const { index, span } = occurrence;
  const marks = span ? marksInSpan(span) : [];
  selectedHighlight = span ? highlights.find(({ start }) => start === span[0]) : undefined;
  outlineSource(marks.length ? [marks] : []);
  showLinkedEvidence(selectedHighlight?.items ?? [index]);
  showEvidence();
  if (marks.length) revealJumpTarget(marks);
}

/**
 * Select an evidence entry and jump to its saved prediction when available.
 * @param {number} index Evidence index in the open document.
 */
function selectEvidence(index) {
  const item = evidence[index];
  const span = selectedHighlight && item.spans.find(([start, end]) =>
    start <= selectedHighlight.start && end >= selectedHighlight.end
  );
  selectedOccurrence = { index, item, span };
  showEvidence();
  if (!comparison.reveal(item.predictionLeaf)) {
    const messages = [evidenceStatus.textContent, "No matching value in the final prediction."];
    evidenceStatus.textContent = messages.filter(Boolean).join(" ");
  }
}

/**
 * Show evidence for the selected source location, grouped by saved quote.
 * @param {number[]} items Evidence indices to display.
 */
function showLinkedEvidence(items) {
  const groups = groupEvidenceByQuote(evidence, items);
  const section = byId("linked-evidence");
  section.hidden = !groups.size;
  byId("linked-evidence-heading").textContent = selectedHighlight
    ? `Evidence at this selection (${groups.size})` : "Selected evidence";
  renderEvidenceGroups(byId("linked-evidence-options"), evidence, groups, selectEvidence);
}

/** Update the evidence status and pressed state of source and detail controls. */
function showEvidence() {
  const item = selectedOccurrence?.item;
  evidenceStatus.textContent = item?.spans.length === 0
    ? "This evidence anchor has no source match."
    : evidence.length ? "" : "No evidence anchors in this document.";
  for (const highlight of highlights) {
    highlight.mark.setAttribute("aria-pressed", String(highlight === selectedHighlight));
  }
  for (const button of detailPane.querySelectorAll("button[data-evidence]")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.evidence) === selectedOccurrence?.index));
  }
  updateOccurrenceButtons?.(selectedOccurrence);
  refreshTooltip();
}

/**
 * Handle source highlight activation and move focus to its linked evidence.
 * @param {Object} highlight Activated source segment with evidence indices.
 */
function selectFromHighlight(highlight) {
  if (selectedHighlight !== highlight || selectedOccurrence) {
    selectHighlight(highlight);
    showLinkedEvidence(highlight.items);
    showEvidence();
  }
  byId("linked-evidence-heading").focus();
}

byId("upload-file").addEventListener("click", () => input.click());

input.addEventListener("change", () => {
  const file = input.files[0];
  if (!file) return;
  input.value = "";
  loadInspection(file.name, () => file.arrayBuffer());
});

byId("load-example").addEventListener("click", () => {
  loadInspection("Example", async () => {
    const response = await fetch("./example.json");
    if (!response.ok) throw new Error(`The example returned HTTP ${response.status}.`);
    return response.arrayBuffer();
  });
});

documentSelect.addEventListener("change", showDocument);
fieldColorPicker.addEventListener("change", showFieldColors);

assessmentSetting.addEventListener("change", () => {
  showAssessmentOptions();
  comparison.setAssessment(assessmentSetting.checked ? assessment : undefined);
});

// A bulk edit in another tab can deliver many storage events in one frame.
let ratingsRefreshPending = false;
window.addEventListener("storage", () => {
  if (!assessmentSetting.checked || ratingsRefreshPending) return;
  ratingsRefreshPending = true;
  requestAnimationFrame(() => {
    ratingsRefreshPending = false;
    comparison.refreshRatings();
  });
});

byId("upload-ratings").addEventListener("click", () => ratingsInput.click());
ratingsInput.addEventListener("change", () => {
  const file = ratingsInput.files[0];
  if (!file || !assessment) return;
  ratingsInput.value = "";
  loadRatings(file);
});

downloadRatings.addEventListener("click", () => {
  const json = JSON.stringify(assessment.toJSON(), null, 2);
  const url = URL.createObjectURL(new Blob([`${json}\n`], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = ratingsFilename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
});
