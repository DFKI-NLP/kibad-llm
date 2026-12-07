/** Load an inspection export and coordinate document and evidence selection. */

import { createComparisonPanel } from "./comparison-panel.mjs";
import { evidenceButtons, renderEvidenceGroups } from "./details.mjs";
import { documentEvidence, evidenceForValue, groupEvidenceByQuote } from "./document.mjs";
import { readInspection } from "./inspection.mjs";
import { revealJumpTarget } from "./navigation.mjs";
import { renderReasoning } from "./reasoning.mjs";
import { renderRequestTotals } from "./request-totals.mjs";
import { renderSource } from "./source.mjs";
import { installTabs } from "./tabs.mjs";
import { installTooltips } from "./tooltips.mjs";
import { renderValueEvidence } from "./value-evidence.mjs";

const byId = (id) => document.getElementById(id);
const input = byId("inspection-file");
const loadStatus = byId("load-status");
const workspace = byId("workspace");
const inspectTab = byId("inspect-tab");
const documentSelect = byId("document-select");
const evidenceStatus = byId("evidence-status");
const source = byId("source");
const detailPane = byId("detail-pane");
const valueEvidence = byId("value-evidence");
const refreshTooltip = installTooltips(workspace, byId("show-tooltips"));
const activateTab = installTabs(document.querySelector('[role="tablist"]'), refreshTooltip);
const comparison = createComparisonPanel(byId("comparison-panel"), showValueEvidence);
let documents = [];
let selectedDocument;
let evidence = [];
let highlights = [];
let selectedHighlightItems;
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
  showSkipped([]);
  loadStatus.removeAttribute("data-error");
  loadStatus.textContent = `Loading ${label}…`;
  try {
    const data = readInspection(await read());
    if (sequence !== loadSequence) return;
    showSkipped(data.skipped);
    const count = data.documents.length;
    if (!count) {
      loadStatus.textContent = `${label} contains no reviewable documents.`;
      return;
    }
    documents = data.documents;
    loadStatus.textContent = `${label} · ${count} ${count === 1 ? "document" : "documents"}`;
    documentSelect.replaceChildren(...documents.map((entry, index) => {
      const suffix = entry.text_hash_mismatch === true ? " (text mismatch)" : "";
      return new Option(`${entry.file_name}${suffix}`, index);
    }));
    showDocument();
    inspectTab.disabled = false;
    activateTab(inspectTab);
  } catch (error) {
    if (sequence !== loadSequence) return;
    loadStatus.textContent = `Could not open ${label}. ${error.message}`;
    loadStatus.setAttribute("data-error", "");
  }
}

function showDocument() {
  selectedDocument = documents[Number(documentSelect.value)];
  renderRequestTotals(byId("request-totals"), selectedDocument.requests);
  renderReasoning(byId("request-reasoning"), selectedDocument.requests);
  const characters = Array.from(selectedDocument.text);
  evidence = documentEvidence(selectedDocument);
  const firstHighlight = evidence.findIndex((item) => item.spans.length);
  selectedEvidence = undefined;
  highlights = renderSource(source, characters, evidence, selectFromHighlight);
  const initialHighlight = highlights.find(({ items }) => items.includes(firstHighlight));
  selectedHighlightItems = initialHighlight?.items;
  source.scrollTop = 0;
  byId("source-hash-warning").hidden = selectedDocument.text_hash_mismatch !== true;
  byId("source-status").hidden = Boolean(characters.length);

  const unmatched = evidence.flatMap((item, index) => item.spans.length ? [] : [index]);
  const unmatchedSection = byId("unmatched-evidence");
  unmatchedSection.hidden = !unmatched.length;
  unmatchedSection.open = false;
  unmatchedSection.querySelector("summary").textContent =
    `Evidence without a source match (${unmatched.length})`;
  byId("unmatched-evidence-options").replaceChildren(...evidenceButtons(evidence, unmatched, (index) => {
    selectedHighlightItems = undefined;
    showLinkedEvidence([index]);
    selectEvidence(index);
  }));
  showLinkedEvidence(selectedHighlightItems ?? (evidence.length ? [0] : []));
  valueEvidence.hidden = true;
  comparison.render(selectedDocument);
  showEvidence();
}

/** Show the saved evidence for a selected predicted leaf. */
function showValueEvidence(path, value, focusList) {
  if (!path) {
    valueEvidence.hidden = true;
    return;
  }
  const matches = evidenceForValue(selectedDocument.prediction, path, evidence);
  renderValueEvidence(valueEvidence, { path, value, matches, evidence }, selectOccurrence);
  if (focusList) byId("value-evidence-heading").focus();
}

/** Select an occurrence and reveal its source segments when available. */
function selectOccurrence(index, span) {
  const segments = span
    ? highlights.filter(({ start, end }) => start >= span[0] && end <= span[1])
    : [];
  selectedHighlightItems = segments[0]?.items;
  selectedEvidence = index;
  showLinkedEvidence(selectedHighlightItems ?? [index]);
  showEvidence();
  if (segments.length) revealJumpTarget(segments.map(({ mark }) => mark));
}

/** Select an evidence entry and jump to its saved prediction when available. */
function selectEvidence(index) {
  selectedEvidence = index;
  showEvidence();
  if (!comparison.reveal(evidence[index].key)) {
    const messages = [evidenceStatus.textContent, "No matching value in the final prediction."];
    evidenceStatus.textContent = messages.filter(Boolean).join(" ");
  }
}

function showLinkedEvidence(items) {
  const groups = groupEvidenceByQuote(evidence, items);
  const section = byId("linked-evidence");
  section.hidden = !groups.size;
  byId("linked-evidence-heading").textContent = selectedHighlightItems
    ? `Evidence at this highlight (${groups.size})` : "Selected evidence";
  renderEvidenceGroups(byId("linked-evidence-options"), evidence, groups, selectEvidence);
}

function showEvidence() {
  const item = evidence[selectedEvidence];
  evidenceStatus.textContent = item?.spans.length === 0
    ? "This evidence anchor has no source match."
    : evidence.length ? "" : "No evidence anchors in this document.";
  for (const { mark, items } of highlights) {
    const active = item ? items.includes(selectedEvidence) : items === selectedHighlightItems;
    mark.setAttribute("aria-pressed", String(active));
  }
  for (const button of detailPane.querySelectorAll("button[data-evidence]")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.evidence) === selectedEvidence));
  }
  refreshTooltip();
}

function selectFromHighlight(items) {
  if (selectedHighlightItems !== items) {
    selectedEvidence = undefined;
    selectedHighlightItems = items;
    showLinkedEvidence(items);
    showEvidence();
  }
  byId("linked-evidence-heading").focus();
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
