/** Render the evidence occurrences for a selected predicted value. */

import { formatPath } from "./inspection.mjs";

/** Show one link per source occurrence and label anchors that have no span. */
export function renderValueEvidence(panel, { path, value, matches }, onJump) {
  const heading = panel.querySelector("h3");
  const empty = panel.querySelector("p");
  const list = panel.querySelector("ol");
  heading.textContent = `Evidence for ${formatPath(path)} · ${JSON.stringify(value)}`;
  list.replaceChildren(...matches.map(({ index, anchor, span }) => {
    const item = document.createElement("li");
    if (span) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = anchor;
      button.setAttribute("aria-description", "Jump to this evidence occurrence in the source Markdown.");
      button.addEventListener("click", () => onJump(index, span));
      item.append(button);
    } else {
      item.textContent = `${anchor} · No source match`;
    }
    return item;
  }));
  empty.hidden = Boolean(matches.length);
  list.hidden = !matches.length;
  panel.hidden = false;
  heading.focus();
}
