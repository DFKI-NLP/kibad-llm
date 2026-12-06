/** Load an inspection export and coordinate document and evidence selection. */

import { createComparisonRenderer } from "./comparison-panel.mjs";
import { renderEvidenceMetadata } from "./details.mjs";
import { documentEvidence, evidenceForValue } from "./document.mjs";
import { formatPath, readInspection } from "./inspection.mjs";
import { renderSource, revealHighlights } from "./source.mjs";
import { installTooltips } from "./tooltips.mjs";
import { renderValueEvidence } from "./value-evidence.mjs";

const byId = (id) => document.getElementById(id);
const input = byId("inspection-file");
const loadStatus = byId("load-status");
const workspace = byId("workspace");
const documentSelect = byId("document-select");
const evidenceAnchor = byId("evidence-anchor");
const evidenceStatus = byId("evidence-status");
const source = byId("source");
const detailPane = byId("detail-pane");
const valueEvidence = byId("value-evidence");
const refreshTooltip = installTooltips(workspace, byId("show-tooltips"));
const renderComparison = createComparisonRenderer(byId("comparison-panel"), showValueEvidence);
let documents = [];
let selectedDocument;
let evidence = [];
let highlights = [];
let selectedEvidence;
let loadSequence = 0;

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

async function loadInspection(label, read) {
  const sequence = ++loadSequence;
  workspace.hidden = true;
  refreshTooltip();
  showSkipped([]);
  loadStatus.removeAttribute("data-error");
  loadStatus.textContent = `Loading ${label}…`;
  try {
    const data = readInspection(await read());
    if (sequence !== loadSequence) return;
    documents = data.documents;
    showSkipped(data.skipped);
    loadStatus.textContent = documents.length
      ? `${label} · ${documents.length} ${documents.length === 1 ? "document" : "documents"}`
      : `${label} contains no reviewable documents.`;
    documentSelect.replaceChildren(...documents.map((entry, index) =>
      new Option(entry.file_name, index)
    ));
    if (documents.length) {
      showDocument();
      workspace.hidden = false;
    }
  } catch (error) {
    if (sequence !== loadSequence) return;
    loadStatus.textContent = `Could not open ${label}. ${error.message}`;
    loadStatus.setAttribute("data-error", "");
  }
}

function showDocument() {
  selectedDocument = documents[Number(documentSelect.value)];
  const characters = Array.from(selectedDocument.text);
  evidence = documentEvidence(selectedDocument);
  const firstHighlight = evidence.findIndex((item) => item.spans.length);
  selectedEvidence = firstHighlight < 0 ? 0 : firstHighlight;
  highlights = renderSource(source, characters, evidence, selectFromHighlight);
  source.scrollTop = 0;
  byId("source-status").hidden = Boolean(characters.length);

  const unmatched = evidence.flatMap((item, index) => item.spans.length ? [] : [index]);
  const unmatchedSection = byId("unmatched-evidence");
  unmatchedSection.hidden = !unmatched.length;
  unmatchedSection.open = false;
  unmatchedSection.querySelector("summary").textContent =
    `Evidence without a source match (${unmatched.length})`;
  showEvidenceChoices(byId("unmatched-evidence-options"), unmatched, (index) => showLinkedEvidence([index]));
  const initialHighlight = highlights.find(({ items }) => items.includes(selectedEvidence));
  showLinkedEvidence(initialHighlight?.items ?? (evidence.length ? [selectedEvidence] : []));
  valueEvidence.hidden = true;
  renderComparison(selectedDocument);
  showEvidence();
}

/** Show the saved evidence for a selected predicted leaf. */
function showValueEvidence(path, value) {
  const matches = evidenceForValue(selectedDocument.prediction, path, evidence);
  renderValueEvidence(valueEvidence, { path, value, matches }, jumpToEvidence);
}

/** Select an evidence item and reveal exactly the segments of the chosen occurrence. */
function jumpToEvidence(index, [start, end]) {
  const segments = highlights.filter((segment) => segment.start >= start && segment.end <= end);
  if (!segments.length) return;
  selectedEvidence = index;
  showLinkedEvidence(segments[0].items);
  showEvidence();
  revealHighlights(segments);
}

function showEvidenceChoices(container, indices, beforeSelect) {
  container.replaceChildren(...indices.map((index) => {
    const item = evidence[index];
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.evidence = index;
    button.textContent = `${formatPath(item.path)} · ${item.value ?? item.anchor}`;
    button.setAttribute("aria-description", "Show details for this evidence item.");
    button.addEventListener("click", () => {
      selectedEvidence = index;
      beforeSelect?.(index);
      showEvidence();
    });
    return button;
  }));
}

function showLinkedEvidence(items) {
  byId("linked-evidence").hidden = !items.length;
  byId("linked-evidence-heading").textContent = evidence[items[0]]?.spans.length
    ? "Evidence at this highlight" : "Selected evidence";
  showEvidenceChoices(byId("linked-evidence-options"), items);
}

function showEvidence() {
  const item = evidence[selectedEvidence];
  evidenceAnchor.hidden = !item;
  evidenceAnchor.textContent = item?.anchor ?? "";
  const count = item?.spans.length;
  evidenceStatus.textContent = count
    ? `${count} source ${count === 1 ? "match" : "matches"}`
    : item ? "This evidence anchor has no source match." : "No evidence anchors in this document.";
  for (const { mark, items } of highlights) {
    mark.setAttribute("aria-pressed", String(items.includes(selectedEvidence)));
  }
  for (const button of detailPane.querySelectorAll("button[data-evidence]")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.evidence) === selectedEvidence));
  }
  renderEvidenceMetadata(byId("evidence-metadata"), item, selectedDocument.reference !== undefined);
  refreshTooltip();
}

function selectFromHighlight(items, fromKeyboard = false) {
  if (!items.includes(selectedEvidence)) selectedEvidence = items[0];
  showLinkedEvidence(items);
  showEvidence();
  if (fromKeyboard) {
    (byId("linked-evidence-options").querySelector('[aria-pressed="true"]') ?? evidenceStatus).focus();
  } else if (window.matchMedia("(max-width: 50rem)").matches) {
    detailPane.scrollIntoView({ block: "nearest" });
  }
}

input.addEventListener("change", () => {
  const file = input.files[0];
  if (!file) return;
  input.value = "";
  loadInspection(file.name, async () => JSON.parse(await file.text()));
});

byId("load-example").addEventListener("click", () => {
  loadInspection("Example", async () => {
    const response = await fetch("./example.json");
    if (!response.ok) throw new Error(`The example returned HTTP ${response.status}.`);
    return response.json();
  });
});

documentSelect.addEventListener("change", showDocument);
