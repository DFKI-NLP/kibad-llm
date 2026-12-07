/** Render the evidence occurrences for a selected predicted value. */

import { createEvidenceEntry } from "./evidence-entry.mjs";
import { formatPath } from "./inspection.mjs";

/** Show one link per source occurrence and label anchors that have no span. */
export function renderValueEvidence(panel, { path, value, matches, evidence }, onJump) {
  const heading = panel.querySelector("h3");
  const empty = panel.querySelector("p");
  const list = panel.querySelector("ol");
  heading.textContent = `Evidence for ${formatPath(path)} · ${JSON.stringify(value)}`;
  list.replaceChildren(...matches.map(({ index, anchor, span }) => {
    const item = document.createElement("li");
    item.append(createEvidenceEntry(
      span ? anchor : `${anchor} · No source match`,
      evidence[index],
      span ? "Jump to this evidence occurrence in the source Markdown." : "This evidence anchor has no source match.",
      span ? () => onJump(index, span) : undefined,
    ));
    return item;
  }));
  empty.hidden = Boolean(matches.length);
  list.hidden = !matches.length;
  panel.hidden = false;
}
