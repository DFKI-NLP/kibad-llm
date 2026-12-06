/** Load an inspection export and coordinate document, request, and evidence selection. */

import { renderDetails } from "./details.mjs";
import { formatPath, readInspection } from "./inspection.mjs";
import { renderSource } from "./source.mjs";
import { installTooltips } from "./tooltips.mjs";

const byId = (id) => document.getElementById(id);
const input = byId("inspection-file");
const loadStatus = byId("load-status");
const workspace = byId("workspace");
const documentSelect = byId("document-select");
const requestSelect = byId("request-select");
const evidenceSelect = byId("evidence-select");
const evidenceStatus = byId("evidence-status");
const source = byId("source");
const refreshTooltip = installTooltips(byId("detail-pane"));
let documents = [];
let selectedDocument;
let request;
let sourceCharacters = [];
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
  sourceCharacters = Array.from(selectedDocument.text);
  byId("document-prediction").textContent = selectedDocument.prediction === null
    ? "No prediction was saved."
    : JSON.stringify(selectedDocument.prediction, null, 2);
  requestSelect.replaceChildren(...selectedDocument.requests.map((_, index) =>
    new Option(`Request ${index + 1}`, index)
  ));
  byId("request-navigation").hidden = selectedDocument.requests.length <= 1;
  showRequest();
}

function showRequest() {
  request = selectedDocument.requests[Number(requestSelect.value)];
  const characters = request ? sourceCharacters.slice(request.start, request.end) : sourceCharacters;
  const evidence = request?.evidence ?? [];

  selectedEvidence = evidence.length ? 0 : undefined;
  highlights = renderSource(source, characters, evidence, selectFromHighlight);
  source.scrollTop = 0;
  byId("source-status").hidden = Boolean(characters.length);

  byId("reasoning").open = false;
  byId("reasoning").hidden = !request?.reasoning;
  byId("reasoning-text").textContent = request?.reasoning ?? "";
  byId("evidence-navigation").hidden = !evidence.length;
  showEvidenceOptions();
  showEvidence();
}

function showEvidenceOptions(linkedItems = []) {
  const evidence = request?.evidence ?? [];
  const options = evidence.map((item, index) => {
    const excerpt = item.anchor.replace(/\s+/g, " ").trim().slice(0, 65);
    const suffix = item.spans.length ? "" : " (no source match)";
    return new Option(`${formatPath(item.path)} · ${excerpt}${suffix}`, index);
  });
  evidenceSelect.replaceChildren();
  if (linkedItems.length > 1) {
    const linked = document.createElement("optgroup");
    linked.label = "In this highlight";
    const other = document.createElement("optgroup");
    other.label = "Other evidence";
    const linkedSet = new Set(linkedItems);
    options.forEach((option, index) => (linkedSet.has(index) ? linked : other).append(option));
    evidenceSelect.append(linked);
    if (other.children.length) evidenceSelect.append(other);
  } else {
    evidenceSelect.append(...options);
  }
  if (selectedEvidence !== undefined) evidenceSelect.value = selectedEvidence;
}

function showEvidence() {
  const item = request?.evidence[selectedEvidence];
  if (item) {
    const count = item.spans.length;
    evidenceStatus.textContent = count
      ? `${count} source ${count === 1 ? "match" : "matches"}`
      : "This evidence anchor has no source match.";
  } else {
    evidenceStatus.textContent = request ? "No evidence anchors in this request." : "No extraction requests.";
  }
  for (const { mark, items } of highlights) {
    mark.setAttribute("aria-pressed", String(items.includes(selectedEvidence)));
  }
  renderDetails(byId("evidence-details"), selectedDocument, request, item);
  refreshTooltip();
}

function selectFromHighlight(items, fromKeyboard = false) {
  if (!items.includes(selectedEvidence)) selectedEvidence = items[0];
  showEvidenceOptions(items);
  showEvidence();
  if (fromKeyboard) {
    evidenceSelect.focus();
  } else if (window.matchMedia("(max-width: 50rem)").matches) {
    byId("detail-pane").scrollIntoView({ block: "nearest" });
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
requestSelect.addEventListener("change", showRequest);
evidenceSelect.addEventListener("change", () => {
  selectedEvidence = Number(evidenceSelect.value);
  showEvidence();
  highlights.find(({ items }) => items.includes(selectedEvidence))
    ?.mark.scrollIntoView({ block: "nearest" });
});
