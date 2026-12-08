/** Render the combined prediction and reference view. */

import { createAssessmentControls } from "./assessment-controls.mjs";
import { comparisonStatuses, filterComparison } from "./comparison.mjs";
import { evidenceValueKey } from "./document.mjs";
import { revealJumpTarget } from "./navigation.mjs";

/**
 * Render a leaf as a button when it belongs to the saved prediction.
 * @param {Object} node Leaf from the comparison tree.
 * @param {Function} linkPrediction Callback that registers the button and returns its evidence color.
 * @returns {HTMLElement} The value with its comparison status and evidence link when available.
 */
function renderLeaf(node, linkPrediction) {
  const predicted = node.prediction_path !== undefined && node.value !== null;
  const status = comparisonStatuses[node.status];
  const leaf = document.createElement(predicted ? "button" : "span");
  const type = node.value === null ? "null" : typeof node.value;
  leaf.classList.add(`json-${type}`);
  leaf.textContent = JSON.stringify(node.value);
  if (status) {
    leaf.classList.add("comparison-value");
    leaf.dataset.comparisonStatus = node.status;
    leaf.dataset.tooltip = `${status.label} · ${status.detail}`;
    if (predicted) {
      leaf.setAttribute("aria-description", leaf.dataset.tooltip);
    } else {
      const statusText = document.createElement("span");
      statusText.className = "comparison-status-text";
      statusText.textContent = ` · ${status.label}`;
      leaf.append(statusText);
    }
  }
  if (predicted) {
    leaf.type = "button";
    leaf.classList.add("predicted-value");
    leaf.setAttribute("aria-controls", "value-evidence");
    const color = linkPrediction(leaf, node);
    if (color) {
      leaf.classList.add("has-field-color");
      leaf.style.setProperty("--field-color", color);
    }
  }
  return leaf;
}

/**
 * Append a comparison subtree with JSON punctuation and indentation.
 * @param {DocumentFragment} container Destination for the rendered nodes.
 * @param {Object} node Subtree to render.
 * @param {Function} linkPrediction Callback used to link prediction buttons to evidence.
 * @param {Object | undefined} ratings Controls for the currently displayed tree.
 * @param {string} [name] Field or entry name for rating labels.
 * @param {number} [depth=0] Current indentation level.
 * @param {boolean} [endsWithComma=false] Whether another entry follows this value.
 */
function appendComparison(container, node, linkPrediction, ratings, name = "Prediction review", depth = 0, endsWithComma = false) {
  const comma = endsWithComma ? "," : "";
  if (node.kind === "leaf") {
    container.append(renderLeaf(node, linkPrediction), comma);
    ratings?.append(container, node, name);
    return;
  }
  if (node.kind === "alternatives") {
    appendComparison(container, node.prediction, linkPrediction, ratings, `${name} (prediction)`, depth);
    container.append(ratings ? `\n${"  ".repeat(depth)}| ` : " | ");
    appendComparison(container, node.reference, linkPrediction, ratings, `${name} (reference)`, depth, endsWithComma);
    return;
  }

  const object = node.kind === "object";
  const entries = Object.entries(object ? node.fields : node.items);
  container.append(object ? "{" : "[");
  ratings?.append(container, node, name);
  for (const [index, [key, child]] of entries.entries()) {
    container.append("\n", "  ".repeat(depth + 1));
    if (object) {
      const property = document.createElement("span");
      property.className = "json-key";
      property.textContent = JSON.stringify(key);
      container.append(property, ": ");
    }
    const childName = object ? key : `item ${index + 1} in ${name}`;
    appendComparison(container, child, linkPrediction, ratings, childName, depth + 1, index < entries.length - 1);
  }
  if (entries.length) container.append("\n", "  ".repeat(depth));
  container.append(object ? "}" : "]", comma);
}

/**
 * Connect the comparison filters, value selection, and evidence jumps.
 * @param {HTMLElement} panel Comparison panel with its filters and result container.
 * @param {Function} onSelectValue Show the selected leaf's evidence or clear the evidence list.
 * @param {Function} refreshTooltip Reposition or dismiss the active tooltip after values are replaced.
 * @param {Function} onSaveRating Report whether a rating change was saved locally.
 * @returns {Object} Functions for rendering, revealing, and checking the status of linked values.
 */
export function createComparisonPanel(panel, onSelectValue, refreshTooltip, onSaveRating) {
  const filters = panel.querySelector(".comparison-filters");
  const filterButtons = filters.querySelectorAll("button");
  const unavailable = panel.querySelector("#comparison-unavailable");
  const hint = panel.querySelector("#comparison-hint");
  const output = panel.querySelector("#comparison-result");
  const targets = new Map();
  const leavesByEvidenceKey = new Map();
  let evidenceColors;
  let prediction;
  let comparison;
  let selected;
  let assessment;
  let activeFilter;

  /**
   * Update the selected value and its evidence list.
   * @param {Object | undefined} target Registered value button and leaf, if selected.
   * @param {boolean} focusList Whether the evidence list should receive keyboard focus.
   */
  function selectValue(target, focusList) {
    selected?.button.removeAttribute("aria-current");
    selected = target;
    selected?.button.setAttribute("aria-current", "true");
    onSelectValue(target?.leaf, focusList);
  }

  /**
   * Reveal the first matching leaf, restoring the full comparison if a filter hides it.
   * @param {string | undefined} key Evidence key built from the field, value, and enclosing records.
   * @returns {boolean} Whether a prediction value was revealed.
   */
  function reveal(key) {
    const leaf = leavesByEvidenceKey.get(key);
    if (leaf && !targets.has(leaf)) showFilter("all");
    const target = targets.get(leaf);
    selectValue(target, false);
    if (!target) return false;
    revealJumpTarget([target.button]);
    return true;
  }

  /**
   * Rebuild the displayed comparison and its jump targets for a filter.
   * @param {string} status A comparison status or `all`.
   * @param {boolean} [resetScroll=true] Reset the comparison's scroll position.
   */
  function showFilter(status, resetScroll = true) {
    activeFilter = status;
    const top = resetScroll ? 0 : output.scrollTop;
    const left = resetScroll ? 0 : output.scrollLeft;
    for (const button of filterButtons) {
      button.setAttribute("aria-pressed", String(button.dataset.comparisonFilter === status));
    }
    targets.clear();
    if (status === "all") leavesByEvidenceKey.clear();
    const view = status === "all" || !comparison ? comparison : filterComparison(comparison, status);
    if (view) {
      const content = document.createDocumentFragment();
      const ratingControls = assessment && createAssessmentControls(view, assessment, onSaveRating);
      appendComparison(content, view, (button, leaf) => {
        const key = evidenceValueKey(prediction, leaf.prediction_path, leaf.value);
        if (status === "all" && key !== undefined && !leavesByEvidenceKey.has(key)) {
          leavesByEvidenceKey.set(key, leaf);
        }
        const target = { button, leaf };
        targets.set(leaf, target);
        if (leaf === selected?.leaf) {
          selected = target;
          button.setAttribute("aria-current", "true");
        }
        button.addEventListener("click", () => selectValue(target, true));
        return evidenceColors.get(key);
      }, ratingControls);
      output.replaceChildren(content);
      ratingControls?.refresh();
    } else {
      output.textContent = comparison ? "No values match this filter." : "No prediction was saved.";
    }
    hint.hidden = targets.size === 0;
    if (selected && !output.contains(selected.button)) selectValue(undefined, false);
    output.scrollTop = top;
    output.scrollLeft = left;
    refreshTooltip();
  }

  /**
   * Refresh the comparison and its jump targets for this document.
   * @param {Object} documentData Inspection document with the saved prediction and comparison.
   * @param {Map<string, string>} colorsByEvidenceKey Field color for each value linked to a source span.
   * @param {Object | undefined} ratings Active assessment, if enabled.
   */
  function render(documentData, colorsByEvidenceKey, ratings) {
    prediction = documentData.prediction;
    comparison = documentData.comparison;
    assessment = ratings;
    evidenceColors = colorsByEvidenceKey;
    selected = undefined;
    const hasReference = documentData.reference !== null;
    filters.hidden = !hasReference;
    unavailable.hidden = hasReference;
    showFilter("all");
  }

  /** Show or hide rating controls while retaining the current comparison filter. */
  function setAssessment(ratings) {
    assessment = ratings;
    showFilter(activeFilter, false);
  }

  for (const button of filterButtons) {
    button.addEventListener("click", () => {
      if (button.getAttribute("aria-pressed") !== "true") showFilter(button.dataset.comparisonFilter);
    });
  }

  /**
   * Look up the status of the same leaf that an evidence jump would reveal.
   * @param {string | undefined} key Evidence key for the value.
   * @returns {string | undefined} Leaf status if the value is linked to a saved prediction.
   */
  function statusForEvidence(key) {
    return leavesByEvidenceKey.get(key)?.status;
  }

  return { render, reveal, setAssessment, statusForEvidence };
}
