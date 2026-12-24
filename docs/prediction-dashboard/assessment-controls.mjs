/** Render and update rating controls for the currently displayed comparison. */

import { ratingIcons } from "./assessment.mjs";
import { comparisonChildren } from "./comparison.mjs";

/**
 * Bind thumbs and rating summaries to the visible comparison tree.
 * @param {Object} view Comparison after applying the current filter.
 * @param {Object} assessment Ratings for the loaded file.
 * @param {Function} onSave Report whether browser storage saved the draft.
 * @returns {Object} Functions for inserting controls and refreshing their states.
 */
export function createAssessmentControls(view, assessment, onSave) {
  const scopes = new Map();

  /** Associate each visible node with the rateable branches it contains. */
  function buildScope(node) {
    const children = comparisonChildren(node).map(buildScope).filter(Boolean);
    if (!children.length && !assessment.has(node)) return undefined;
    const scope = { node, children };
    scopes.set(node, scope);
    return scope;
  }

  const root = buildScope(view);

  /** Yield the displayed values to change for this action. */
  function* values(scope) {
    if (!scope.children.length) yield scope.node;
    else for (const child of scope.children) yield* values(child);
  }

  /** Find a rating shared by every descendant in this view. */
  function summarize(scope) {
    if (!scope.children.length) {
      scope.rating = assessment.ratingFor(scope.node);
    } else {
      const ratings = scope.children.map(summarize);
      scope.rating = ratings.every((rating) => rating === ratings[0]) ? ratings[0] : undefined;
    }
    return scope.rating;
  }

  /** Let the highest uniform group show the rating while descendants remain editable. */
  function show(scope, summarized = false) {
    if (scope.controls) {
      scope.controls.toggleAttribute("data-summarized", summarized);
      for (const button of scope.controls.children) {
        button.setAttribute("aria-pressed", String(button.dataset.rating === scope.rating));
      }
    }
    const covered = summarized || (Boolean(scope.controls) && scope.rating !== undefined);
    for (const child of scope.children) show(child, covered);
  }

  /** Update controls in place so the current focus and scroll position stay available. */
  function refresh() {
    if (!root) return;
    summarize(root);
    show(root);
  }

  /** Add a pair of icon-only buttons next to a value or its opening bracket. */
  function append(container, node, name) {
    const scope = scopes.get(node);
    if (!scope) return;
    const controls = document.createElement("span");
    controls.className = "rating-controls";
    scope.controls = controls;
    const subject = scope.children.length ? `all displayed scalar values in ${name}` : name;
    for (const [rating, icon] of Object.entries(ratingIcons)) {
      const button = document.createElement("button");
      const action = rating === "accepted" ? `Accept ${subject}` : `Mark ${subject} as needing correction`;
      button.type = "button";
      button.dataset.rating = rating;
      button.dataset.tooltip = action;
      button.setAttribute("aria-label", action);
      button.textContent = icon;
      button.addEventListener("click", () => {
        const saved = assessment.apply(values(scope), scope.rating === rating ? undefined : rating);
        refresh();
        onSave(saved);
      });
      controls.append(button);
    }
    container.append(controls);
  }

  return { append, refresh };
}
