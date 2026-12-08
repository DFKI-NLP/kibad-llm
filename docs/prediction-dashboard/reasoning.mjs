/** Render the reasoning text saved with a document's extraction requests. */

/**
 * Show only nonblank reasoning, labeled by the original request when needed.
 * @param {HTMLDetailsElement} panel Saved reasoning disclosure.
 * @param {Object[]} requests Saved requests in their original order.
 */
export function renderReasoning(panel, requests) {
  const content = panel.querySelector("#request-reasoning-content");
  const fragment = document.createDocumentFragment();
  requests.forEach(({ reasoning }, index) => {
    if (typeof reasoning !== "string" || !reasoning.trim()) return;

    const text = document.createElement("pre");
    text.tabIndex = 0;
    text.textContent = reasoning;
    let label = "request-reasoning-heading";
    if (requests.length > 1) {
      const heading = document.createElement("h2");
      heading.id = `request-reasoning-${index}`;
      heading.textContent = `Request ${index + 1}`;
      label = heading.id;
      fragment.append(heading);
    }
    text.setAttribute("aria-labelledby", label);
    fragment.append(text);
  });
  panel.hidden = !fragment.childElementCount;
  panel.open = false;
  content.replaceChildren(fragment);
}
